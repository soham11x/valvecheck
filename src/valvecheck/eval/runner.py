"""Cached, throttled, multi-VLM evaluation runner with blind-baseline support."""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from valvecheck.eval.cache import ResponseCache
from valvecheck.eval.grader import DeterministicGrader
from valvecheck.eval.providers import VLMProvider, create_provider
from valvecheck.schemas import (
    DatasetManifest,
    EvalResult,
    PairRole,
    TaskRecord,
)

SYSTEM_PROMPT = (
    "You are solving a synthetic P&ID visual reasoning task. Follow the directed-flow "
    "conventions without inferring physical behavior beyond the legend. Rely strictly on "
    "the visual diagram and its embedded legend. Respond ONLY with a valid JSON object "
    "matching the requested schema. Do not include markdown fences or commentary outside the JSON."
)


def _format_user_prompt(task: TaskRecord, prompt_mode: str) -> str:
    schema_str = json.dumps(task.expected_schema)
    if prompt_mode == "text_only":
        return (
            f"Note: No image is provided (text-only blind baseline).\n"
            f"Question: {task.question}\n"
            f"Required JSON schema: {schema_str}"
        )
    return (
        f"Question: {task.question}\n"
        f"Required JSON schema: {schema_str}"
    )


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_retryable_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "503", "rate limit", "resource exhausted", "temporarily unavailable"))


class EvalRunner:
    def __init__(
        self,
        cache: ResponseCache,
        grader: DeterministicGrader | None = None,
        rpm: int = 10,
        provider_factory: Callable[[str, str], VLMProvider] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.cache = cache
        self.grader = grader or DeterministicGrader()
        self.rpm = rpm
        self._provider_factory = provider_factory or create_provider
        self._sleep = sleep_fn or time.sleep

    def _call_with_backoff(
        self,
        provider: VLMProvider,
        user_prompt: str,
        image_path: Path | None,
        temperature: float,
        max_output_tokens: int,
        max_retries: int = 4,
    ) -> dict[str, Any]:
        delay = 2.0
        for attempt in range(max_retries + 1):
            try:
                return provider.generate(
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    image_path=image_path,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                )
            except Exception as exc:
                if attempt >= max_retries or not _is_retryable_error(exc):
                    raise
                self._sleep(delay)
                delay *= 2.0
        raise RuntimeError("Unreachable backoff exit")

    def run(
        self,
        manifest_path: Path,
        output_jsonl: Path,
        models: list[dict[str, str]],
        include_blind_baseline: bool = False,
        blind_baseline_count: int = 32,
        dry_run: bool = False,
        max_calls: int | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
    ) -> list[EvalResult]:
        manifest_data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        manifest = DatasetManifest.model_validate(manifest_data)
        tasks = manifest.tasks

        model_params_str = json.dumps(
            {"temperature": temperature, "max_output_tokens": max_output_tokens},
            sort_keys=True,
        )
        min_interval = (60.0 / self.rpm) if self.rpm and self.rpm > 0 else 0.0

        # Build deterministic evaluation plan
        plan: list[tuple[dict[str, str], str, TaskRecord, Path | None, str, str]] = []
        image_hash_cache: dict[str, str] = {}

        for model_cfg in models:
            provider_name = model_cfg["provider"]
            model_id = model_cfg["model_id"]
            modes = ["multimodal"]
            if include_blind_baseline:
                modes.append("text_only")

            for mode in modes:
                selected_tasks = (
                    tasks[:blind_baseline_count] if mode == "text_only" else tasks
                )
                for task in selected_tasks:
                    img_path: Path | None = None
                    img_hash = "text_only"
                    if mode == "multimodal":
                        chosen = task.ref_image_path or task.image_path
                        img_path = Path(chosen)
                        if chosen not in image_hash_cache:
                            image_hash_cache[chosen] = _file_sha256(img_path)
                        img_hash = image_hash_cache[chosen]

                    user_prompt = _format_user_prompt(task, mode)
                    cache_key = self.cache.make_key(
                        model_id=model_id,
                        task_id=task.task_id,
                        prompt_mode=mode,
                        prompt_text=user_prompt,
                        image_hash=img_hash,
                        provider=provider_name,
                        model_parameters=model_params_str,
                        schema_version=str(manifest.schema_version),
                    )
                    plan.append((model_cfg, mode, task, img_path, user_prompt, cache_key))

        if dry_run:
            uncached = sum(1 for *_, ck in plan if self.cache.get(ck) is None)
            self.last_dry_run_summary = {
                "total_planned": len(plan),
                "cached": len(plan) - uncached,
                "uncached_api_calls": uncached,
            }
            return []

        providers: dict[tuple[str, str], VLMProvider] = {}
        results_with_tasks: list[tuple[EvalResult, TaskRecord]] = []
        live_calls = 0
        last_call_ts: float | None = None

        total_plan = len(plan)
        for idx, (model_cfg, mode, task, img_path, user_prompt, cache_key) in enumerate(
            plan, start=1
        ):
            provider_name = model_cfg["provider"]
            model_id = model_cfg["model_id"]

            cached = self.cache.get(cache_key)
            if cached is not None:
                payload = cached
                print(
                    f"[{idx}/{total_plan}] {model_id} ({mode}) {task.task_id} -> CACHED",
                    flush=True,
                )
            else:
                if max_calls is not None and live_calls >= max_calls:
                    continue
                pkey = (provider_name, model_id)
                if pkey not in providers:
                    providers[pkey] = self._provider_factory(provider_name, model_id)

                if min_interval > 0 and last_call_ts is not None:
                    elapsed = time.monotonic() - last_call_ts
                    if elapsed < min_interval:
                        self._sleep(min_interval - elapsed)

                payload = self._call_with_backoff(
                    providers[pkey],
                    user_prompt=user_prompt,
                    image_path=img_path,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                )
                last_call_ts = time.monotonic()
                live_calls += 1
                self.cache.set(cache_key, payload)
                print(
                    f"[{idx}/{total_plan}] {model_id} ({mode}) {task.task_id} -> "
                    f"LIVE ({payload.get('latency_ms', 0)} ms)",
                    flush=True,
                )

            raw_response = str(payload.get("raw_response", ""))
            parsed_json, parse_success = self.grader.parse_json(raw_response)
            primary_score, secondary_score = self.grader.score_prediction(
                task, parsed_json if parse_success else None
            )

            ts_raw = payload.get("timestamp_utc")
            ts = (
                datetime.fromisoformat(ts_raw)
                if isinstance(ts_raw, str)
                else datetime.now(timezone.utc)
            )
            res = EvalResult(
                task_id=task.task_id,
                pair_id=task.pair_id,
                pair_role=task.pair_role,
                edit_type=task.edit_type,
                difficulty_tier=task.difficulty_tier,
                task_type=task.task_type,
                model_id=model_id,
                prompt_mode=mode,
                raw_response=raw_response,
                parsed_json=parsed_json,
                parse_success=parse_success,
                primary_score=primary_score,
                secondary_score=secondary_score,
                error_category=None,
                latency_ms=int(payload.get("latency_ms", 0)),
                input_tokens=payload.get("input_tokens"),
                output_tokens=payload.get("output_tokens"),
                timestamp_utc=ts,
            )
            results_with_tasks.append((res, task))

        # Index paired results for counterfactual blindness classification
        pair_index: dict[tuple[str, str, str, PairRole], EvalResult] = {}
        for res, task in results_with_tasks:
            if task.pair_id is not None and task.pair_role in (PairRole.BASE, PairRole.EDIT):
                pair_index[(res.model_id, res.prompt_mode, task.pair_id, task.pair_role)] = res

        final_results: list[EvalResult] = []
        for res, task in results_with_tasks:
            paired_res: EvalResult | None = None
            if task.pair_id is not None and task.pair_role in (PairRole.BASE, PairRole.EDIT):
                other_role = (
                    PairRole.EDIT if task.pair_role == PairRole.BASE else PairRole.BASE
                )
                paired_res = pair_index.get(
                    (res.model_id, res.prompt_mode, task.pair_id, other_role)
                )
            res.error_category = self.grader.classify_error(res, task, paired_result=paired_res)
            final_results.append(res)

        output_jsonl = Path(output_jsonl)
        output_jsonl.parent.mkdir(parents=True, exist_ok=True)
        lines = [r.model_dump_json() for r in final_results]
        output_jsonl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return final_results
