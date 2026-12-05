"""Cached, throttled, multi-VLM evaluation runner with blind-baseline support."""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Sequence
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
        on_retry: Callable[[int, int, float, Exception], None] | None = None,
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
                if attempt >= max_retries:
                    raise
                if on_retry is not None:
                    on_retry(attempt + 1, max_retries, delay, exc)
                self._sleep(delay)
                delay *= 2.0
        raise RuntimeError("Unreachable backoff exit")

    def run(
        self,
        manifest_path: Path | Sequence[Path],
        output_jsonl: Path,
        models: list[dict[str, str]],
        include_blind_baseline: bool = True,
        blind_baseline_count: int | None = None,
        dry_run: bool = False,
        max_calls: int | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
        retry: bool = True,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> list[EvalResult]:
        manifest_paths = (
            [Path(manifest_path)]
            if isinstance(manifest_path, (str, Path))
            else [Path(p) for p in manifest_path]
        )
        task_entries: list[tuple[TaskRecord, str]] = []
        for mp in manifest_paths:
            manifest_data = json.loads(mp.read_text(encoding="utf-8"))
            manifest = DatasetManifest.model_validate(manifest_data)
            for t in manifest.tasks:
                task_entries.append((t, str(manifest.schema_version)))
        tasks = [t for t, _ in task_entries]
        schema_by_task_idx = [sv for _, sv in task_entries]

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
            modes = ["multimodal", "text_only"] if include_blind_baseline else ["multimodal"]

            for mode in modes:
                selected_indices = (
                    range(min(len(tasks), blind_baseline_count))
                    if (mode == "text_only" and blind_baseline_count is not None)
                    else range(len(tasks))
                )
                for tidx in selected_indices:
                    task = tasks[tidx]
                    schema_ver = schema_by_task_idx[tidx]
                    img_path: Path | None = None
                    img_hash = "text_only"
                    if mode == "multimodal":
                        chosen = task.image_path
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
                        schema_version=schema_ver,
                    )
                    plan.append((model_cfg, mode, task, img_path, user_prompt, cache_key))

        uncached_count = sum(1 for *_, ck in plan if self.cache.get(ck) is None)
        cached_count = len(plan) - uncached_count
        multimodal_count = sum(1 for _, m, *_ in plan if m == "multimodal")
        text_only_count = sum(1 for _, m, *_ in plan if m == "text_only")

        if dry_run:
            self.last_dry_run_summary = {
                "total_planned": len(plan),
                "cached": cached_count,
                "uncached_api_calls": uncached_count,
                "multimodal": multimodal_count,
                "text_only": text_only_count,
            }
            return []

        if progress_callback is not None:
            progress_callback(
                {
                    "stage": "plan_ready",
                    "total_planned": len(plan),
                    "multimodal": multimodal_count,
                    "text_only": text_only_count,
                    "cached": cached_count,
                    "uncached": uncached_count,
                    "models": [m["model_id"] for m in models],
                }
            )

        providers: dict[tuple[str, str], VLMProvider] = {}
        results_with_tasks: list[tuple[EvalResult, TaskRecord]] = []
        live_calls = 0
        skipped_count = 0
        last_call_ts: float | None = None
        max_retries = 4 if retry else 0

        total_plan = len(plan)
        for idx, (model_cfg, mode, task, img_path, user_prompt, cache_key) in enumerate(
            plan, start=1
        ):
            provider_name = model_cfg["provider"]
            model_id = model_cfg["model_id"]

            if progress_callback is not None:
                progress_callback(
                    {
                        "stage": "item_start",
                        "idx": idx,
                        "total": total_plan,
                        "model_id": model_id,
                        "mode": mode,
                        "task_id": task.task_id,
                    }
                )

            cached = self.cache.get(cache_key)
            if cached is not None:
                payload = cached
                source = "cached"
                if progress_callback is None:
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

                def _on_retry(attempt_num: int, total_retries: int, wait_s: float, exc: Exception) -> None:
                    err_str = f"{type(exc).__name__}: {exc}"
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "stage": "item_retry",
                                "idx": idx,
                                "total": total_plan,
                                "model_id": model_id,
                                "mode": mode,
                                "task_id": task.task_id,
                                "attempt": attempt_num,
                                "max_retries": total_retries,
                                "delay": wait_s,
                                "error": err_str,
                            }
                        )
                    else:
                        print(
                            f"[{idx}/{total_plan}] RETRY {attempt_num}/{total_retries} in {wait_s:.0f}s "
                            f"for {model_id} ({mode}) {task.task_id} — {err_str}",
                            flush=True,
                        )

                try:
                    payload = self._call_with_backoff(
                        providers[pkey],
                        user_prompt=user_prompt,
                        image_path=img_path,
                        temperature=temperature,
                        max_output_tokens=max_output_tokens,
                        max_retries=max_retries,
                        on_retry=_on_retry,
                    )
                except Exception as exc:
                    skipped_count += 1
                    err_str = f"{type(exc).__name__}: {exc}"
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "stage": "item_skipped",
                                "idx": idx,
                                "total": total_plan,
                                "model_id": model_id,
                                "mode": mode,
                                "task_id": task.task_id,
                                "error": err_str,
                            }
                        )
                    else:
                        print(
                            f"[{idx}/{total_plan}] SKIPPED {model_id} ({mode}) {task.task_id} — {err_str}",
                            flush=True,
                        )
                    continue

                last_call_ts = time.monotonic()
                live_calls += 1
                self.cache.set(cache_key, payload)
                source = "live"
                if progress_callback is None:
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

            if progress_callback is not None:
                progress_callback(
                    {
                        "stage": "item_done",
                        "idx": idx,
                        "total": total_plan,
                        "model_id": model_id,
                        "mode": mode,
                        "task_id": task.task_id,
                        "source": source,
                        "latency_ms": int(payload.get("latency_ms", 0)),
                        "parse_success": parse_success,
                        "primary_score": primary_score,
                    }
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
        if progress_callback is not None:
            progress_callback(
                {
                    "stage": "pairing_start",
                    "total_results": len(results_with_tasks),
                }
            )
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

        if progress_callback is not None:
            progress_callback(
                {
                    "stage": "writing_output",
                    "output_jsonl": str(output_jsonl),
                    "total_written": len(final_results),
                    "skipped": skipped_count,
                }
            )
        output_jsonl = Path(output_jsonl)
        output_jsonl.parent.mkdir(parents=True, exist_ok=True)
        lines = [r.model_dump_json() for r in final_results]
        output_jsonl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        self.last_run_summary = {
            "total_planned": total_plan,
            "completed": len(final_results),
            "skipped": skipped_count,
            "live_calls": live_calls,
        }
        return final_results
