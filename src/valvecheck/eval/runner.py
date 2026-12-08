"""Cached, throttled, multi-VLM evaluation runner with blind-baseline support."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.parse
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


_STATUS_RE = re.compile(
    r"(?:error\s*code[:\s]+|status(?:_code)?[:\s=]+|['\"]code['\"]:\s*|http[/\s]+|ClientError:\s*|^\s*)(400|401|402|403|404|405|408|422|429|500|502|503|504|529)\b",
    re.IGNORECASE,
)


def _iter_exc_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        chain.append(cur)
        cur = cur.__cause__ or cur.__context__
    return chain


def _extract_http_status(exc: BaseException) -> int | None:
    for item in _iter_exc_chain(exc):
        for attr in ("status_code", "code"):
            val = getattr(item, attr, None)
            if isinstance(val, int) and 100 <= val <= 599:
                return val
        resp = getattr(item, "response", None)
        if resp is not None:
            sc = getattr(resp, "status_code", None)
            if isinstance(sc, int) and 100 <= sc <= 599:
                return sc
    msg = " ".join(str(item) for item in _iter_exc_chain(exc))
    m = _STATUS_RE.search(msg)
    if m:
        return int(m.group(1))
    return None


class EvaluationAbortedError(RuntimeError):
    """Structured fatal error raised when evaluation must stop immediately."""

    def __init__(
        self,
        *,
        code: str,
        title: str,
        message: str,
        user_action: str,
        provider: str,
        model_id: str,
        task_id: str | None = None,
        http_status: int | None = None,
        retryable: bool = False,
        attempts: int = 1,
        raw_error: str = "",
    ) -> None:
        self.code = code
        self.title = title
        self.detail = message
        self.user_action = user_action
        self.provider = provider
        self.model_id = model_id
        self.task_id = task_id
        self.http_status = http_status
        self.retryable = retryable
        self.attempts = attempts
        self.raw_error = raw_error or message
        super().__init__(f"{title}: {message} {user_action}".strip())

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "title": self.title,
            "message": self.detail,
            "user_action": self.user_action,
            "provider": self.provider,
            "model_id": self.model_id,
            "task_id": self.task_id,
            "http_status": self.http_status,
            "retryable": self.retryable,
            "attempts": self.attempts,
            "raw_error": self.raw_error,
        }


def classify_provider_error(
    exc: BaseException,
    *,
    provider: str = "",
    model_id: str = "",
    base_url: str | None = None,
) -> dict[str, Any]:
    """Classify a provider exception into a structured, actionable error dict."""
    chain = _iter_exc_chain(exc)
    cls_names = {type(item).__name__ for item in chain}
    combined_raw = " | ".join(f"{type(item).__name__}: {item}" for item in chain if str(item))
    if not combined_raw:
        combined_raw = type(exc).__name__
    msg = combined_raw.lower()
    status = _extract_http_status(exc)

    # 1. Authentication / API key / Permission errors -> FATAL (0 retries)
    auth_tokens = (
        "api_key_invalid",
        "api key not valid",
        "invalid api key",
        "invalid_api_key",
        "incorrect api key",
        "invalid x-api-key",
        "authentication failed",
        "authenticationerror",
        "unauthorized",
        "permission denied",
        "permission_denied",
        "forbidden",
        "no auth credentials",
        "invalid auth",
        "invalid token",
        "user not found",
        "missing api key",
        "is not set",
    )
    if (
        status in (401, 403)
        or bool(cls_names & {"AuthenticationError", "PermissionDeniedError", "EnvironmentError"})
        or any(tok in msg for tok in auth_tokens)
    ):
        return {
            "code": "AUTH_ERROR",
            "http_status": status,
            "retryable": False,
            "title": "Invalid API Key or Unauthorized",
            "message": f"Provider '{provider}' rejected credentials for '{model_id}'"
            + (f" (HTTP {status})" if status else "")
            + ".",
            "user_action": "Open Evaluate → Edit Model, verify your API key and account permissions, then restart the evaluation.",
            "raw_error": combined_raw,
        }

    # 2. Billing / Hard Quota Exhausted -> FATAL (0 retries)
    billing_tokens = (
        "insufficient_quota",
        "insufficient credits",
        "more credits",
        "payment required",
        "billing hard limit",
        "account is not active",
        "exceeded your current quota",
        "credit balance is too low",
    )
    if status == 402 or any(tok in msg for tok in billing_tokens):
        return {
            "code": "BILLING_OR_QUOTA_ERROR",
            "http_status": status,
            "retryable": False,
            "title": "Insufficient Credits or Quota Exhausted",
            "message": f"Provider '{provider}' blocked requests for '{model_id}' due to billing or hard quota limits"
            + (f" (HTTP {status})" if status else "")
            + ".",
            "user_action": "Check your provider billing/credits or switch models, then restart the evaluation.",
            "raw_error": combined_raw,
        }

    # 3. Wrong or Deprecated Model -> FATAL (0 retries)
    model_tokens = (
        "model_not_found",
        "not found for api version",
        "not supported for generatecontent",
        "is not a valid model",
        "invalid model",
        "unknown model",
        "no endpoints found",
        "model does not exist",
        "does not exist or you do not have access",
        "has been deprecated",
        "is deprecated",
        "decommissioned",
        "model has been retired",
        "no longer available",
        "no longer supported",
    )
    if any(tok in msg for tok in model_tokens) or (
        (status == 404 or "NotFoundError" in cls_names)
        and any(tok in msg for tok in ("model", "models/", "generatecontent", "endpoint"))
    ):
        return {
            "code": "MODEL_NOT_FOUND",
            "http_status": status,
            "retryable": False,
            "title": "Model Not Found or Deprecated",
            "message": f"Model '{model_id}' is unavailable, misspelled, or deprecated on provider '{provider}'"
            + (f" (HTTP {status})" if status else "")
            + ".",
            "user_action": "Open Evaluate → Edit Model, enter a valid active Model ID for this provider, and restart the evaluation.",
            "raw_error": combined_raw,
        }

    # 4. Wrong Base URL / Unreachable Endpoint -> FATAL (0 retries)
    url_tokens = (
        "connection error",
        "connection refused",
        "failed to establish a new connection",
        "getaddrinfo",
        "name or service not known",
        "nodename nor servname",
        "unsupported protocol",
        "invalid url",
        "no host supplied",
        "certificate verify failed",
        "cannot post",
        "<!doctype",
        "<html",
        "expecting value: line 1 column 1",
        "method not allowed",
    )
    if (
        status in (404, 405)
        or bool(cls_names & {"APIConnectionError", "ConnectError", "ConnectionError", "InvalidURL", "UnsupportedProtocol", "NotFoundError"})
        or any(tok in msg for tok in url_tokens)
    ):
        url_hint = f" ({base_url})" if base_url else ""
        return {
            "code": "BASE_URL_ERROR",
            "http_status": status,
            "retryable": False,
            "title": "Invalid Base URL or Server Unreachable",
            "message": f"Could not reach a valid API endpoint for '{provider}'{url_hint}"
            + (f" (HTTP {status})" if status else "")
            + ".",
            "user_action": "Verify the Base URL (and ensure a local server is running if using Local), then restart the evaluation.",
            "raw_error": combined_raw,
        }

    # 5. Deterministic Bad Request / Unsupported Vision / Invalid Parameters -> FATAL (0 retries)
    if status in (400, 422) or "BadRequestError" in cls_names or "UnprocessableEntityError" in cls_names:
        vision_unsupported = any(
            tok in msg for tok in ("image", "vision", "multimodal", "media type")
        )
        return {
            "code": "BAD_REQUEST_ERROR",
            "http_status": status,
            "retryable": False,
            "title": "Model Does Not Support Image Input" if vision_unsupported else "Invalid Request Rejected by Provider",
            "message": f"Provider '{provider}' rejected the request for '{model_id}'"
            + (f" (HTTP {status})" if status else "")
            + ".",
            "user_action": (
                "Choose a vision-capable (multimodal) model and restart the evaluation."
                if vision_unsupported
                else "Check your Model ID, Max Tokens, Temperature, and provider settings, then restart the evaluation."
            ),
            "raw_error": combined_raw,
        }

    # 6. Transient / Retryable Errors (429 rate limit, 5xx, timeouts, network blips)
    return {
        "code": "PROVIDER_ERROR",
        "http_status": status,
        "retryable": True,
        "title": f"Provider Error (HTTP {status})" if status else "Provider Request Failed",
        "message": f"Request failed on '{model_id}' ({provider})"
        + (f" with HTTP {status}" if status else "")
        + ".",
        "user_action": "Wait a moment or lower RPM Limit, then restart the evaluation (already completed tasks are cached).",
        "raw_error": combined_raw,
    }


def _is_retryable_error(exc: Exception) -> bool:
    return bool(classify_provider_error(exc)["retryable"])


def _validate_base_url(base_url: str | None, *, provider: str, model_id: str) -> None:
    if not base_url:
        return
    parsed = urllib.parse.urlsplit(base_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise EvaluationAbortedError(
            code="BASE_URL_ERROR",
            title="Invalid Base URL",
            message=f"Base URL '{base_url}' for '{model_id}' must start with http:// or https:// and include a valid host.",
            user_action="Open Evaluate → Edit Model, fix the Base URL, and restart the evaluation.",
            provider=provider,
            model_id=model_id,
            retryable=False,
            attempts=0,
            raw_error=f"Invalid base_url: {base_url}",
        )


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
        on_reasoning_chunk: Callable[[str], None] | None = None,
        *,
        provider_name: str = "",
        base_url: str | None = None,
        task_id: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        delay = 2.0
        for attempt in range(max_retries + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise EvaluationAbortedError(
                    code="USER_CANCELLED",
                    title="Evaluation Stopped by User",
                    message=f"Evaluation was stopped by user before task '{task_id or ''}' completed.",
                    user_action="Click Review & Restart Evaluation when you are ready to run again (any completed tasks remain cached).",
                    provider=provider_name,
                    model_id=provider.model_id,
                    task_id=task_id,
                    retryable=False,
                    attempts=attempt,
                    raw_error="Stopped by user request.",
                )
            try:
                if getattr(provider, "supports_reasoning_stream", False):
                    return provider.generate(
                        system_prompt=SYSTEM_PROMPT,
                        user_prompt=user_prompt,
                        image_path=image_path,
                        temperature=temperature,
                        max_output_tokens=max_output_tokens,
                        on_reasoning_chunk=on_reasoning_chunk,
                    )
                return provider.generate(
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    image_path=image_path,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                )
            except Exception as exc:
                info = classify_provider_error(
                    exc,
                    provider=provider_name,
                    model_id=provider.model_id,
                    base_url=base_url,
                )
                if not info["retryable"]:
                    raise EvaluationAbortedError(
                        code=info["code"],
                        title=info["title"],
                        message=info["message"],
                        user_action=info["user_action"],
                        provider=provider_name,
                        model_id=provider.model_id,
                        task_id=task_id,
                        http_status=info["http_status"],
                        retryable=False,
                        attempts=attempt + 1,
                        raw_error=info["raw_error"],
                    ) from exc
                if attempt >= max_retries:
                    raise EvaluationAbortedError(
                        code="RETRIES_EXHAUSTED" if max_retries > 0 else info["code"],
                        title=(
                            f"Stopped After {max_retries} Retries Failed"
                            + (f" (HTTP {info['http_status']})" if info["http_status"] else "")
                            if max_retries > 0
                            else info["title"]
                        ),
                        message=(
                            f"Task '{task_id}' failed on '{provider.model_id}' ({provider_name}) after "
                            f"{attempt + 1} attempt(s)."
                            if task_id
                            else info["message"]
                        ),
                        user_action=(
                            "Please check provider status, rate limits, or credentials and restart the evaluation "
                            "(any already completed tasks remain cached)."
                        ),
                        provider=provider_name,
                        model_id=provider.model_id,
                        task_id=task_id,
                        http_status=info["http_status"],
                        retryable=True,
                        attempts=attempt + 1,
                        raw_error=info["raw_error"],
                    ) from exc
                if on_retry is not None:
                    on_retry(attempt + 1, max_retries, delay, exc)
                if cancel_event is not None:
                    if cancel_event.wait(delay):
                        raise EvaluationAbortedError(
                            code="USER_CANCELLED",
                            title="Evaluation Stopped by User",
                            message=f"Evaluation was stopped by user during retry wait on task '{task_id or ''}'.",
                            user_action="Click Review & Restart Evaluation when you are ready to run again (any completed tasks remain cached).",
                            provider=provider_name,
                            model_id=provider.model_id,
                            task_id=task_id,
                            retryable=False,
                            attempts=attempt + 1,
                            raw_error="Stopped by user request.",
                        )
                else:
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
        max_calls: int | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 32768,
        retry: bool = True,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        cancel_event: threading.Event | None = None,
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

        active_models = [m for m in models if m.get("enabled", True)]
        for model_cfg in active_models:
            _validate_base_url(
                model_cfg.get("base_url"),
                provider=str(model_cfg.get("provider", "")),
                model_id=str(model_cfg.get("model_id", "")),
            )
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
                        chosen = str(task.image_path).replace("\\", "/")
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

        if progress_callback is not None:
            progress_callback(
                {
                    "stage": "plan_ready",
                    "total_planned": len(plan),
                    "multimodal": multimodal_count,
                    "text_only": text_only_count,
                    "cached": cached_count,
                    "uncached": uncached_count,
                    "models": [m["model_id"] for m in active_models],
                }
            )

        providers: dict[tuple[str, str, str | None], VLMProvider] = {}
        results_with_tasks: list[tuple[EvalResult, TaskRecord]] = []
        live_calls = 0
        skipped_count = 0
        last_call_ts: float | None = None
        max_retries = 4 if retry else 0
        total_plan = len(plan)

        # If a real provider has all tasks cached and max_calls != 0, run lightweight credential check
        # so invalid API keys or wrong/deprecated models are still caught immediately.
        if (
            self._provider_factory is create_provider
            and (max_calls is None or max_calls > 0)
            and total_plan > 0
        ):
            for model_cfg in active_models:
                m_uncached = sum(
                    1
                    for mc, _, _, _, _, ck in plan
                    if mc is model_cfg and self.cache.get(ck) is None
                )
                if m_uncached > 0:
                    continue
                p_name = model_cfg["provider"]
                m_id = model_cfg["model_id"]
                b_url = model_cfg.get("base_url")
                pkey = (p_name, m_id, b_url)
                try:
                    if pkey not in providers:
                        providers[pkey] = create_provider(
                            p_name,
                            m_id,
                            base_url=b_url,
                            api_key=model_cfg.get("api_key"),
                            env_var=model_cfg.get("api_key_env"),
                        )
                    providers[pkey].verify_credentials()
                except Exception as exc:
                    info = classify_provider_error(
                        exc,
                        provider=p_name,
                        model_id=m_id,
                        base_url=b_url,
                    )
                    if not info["retryable"]:
                        abort_exc = EvaluationAbortedError(
                            code=info["code"],
                            title=info["title"],
                            message=info["message"],
                            user_action=info["user_action"],
                            provider=p_name,
                            model_id=m_id,
                            http_status=info["http_status"],
                            retryable=False,
                            attempts=1,
                            raw_error=info["raw_error"],
                        )
                        self.last_run_summary = {
                            "total_planned": total_plan,
                            "completed": 0,
                            "skipped": 0,
                            "live_calls": 0,
                            "aborted": True,
                            "error": abort_exc.to_dict(),
                        }
                        if progress_callback is not None:
                            progress_callback(
                                {
                                    "stage": "eval_aborted",
                                    "idx": 0,
                                    "total": total_plan,
                                    **abort_exc.to_dict(),
                                }
                            )
                        raise abort_exc from exc

        for idx, (model_cfg, mode, task, img_path, user_prompt, cache_key) in enumerate(
            plan, start=1
        ):
            provider_name = model_cfg["provider"]
            model_id = model_cfg["model_id"]

            if cancel_event is not None and cancel_event.is_set():
                abort_exc = EvaluationAbortedError(
                    code="USER_CANCELLED",
                    title="Evaluation Stopped by User",
                    message=f"Stopped at step {idx}/{total_plan} ({len(results_with_tasks)} task(s) completed before stopping).",
                    user_action="Click Review & Restart Evaluation when you are ready to run again (any completed tasks remain cached).",
                    provider=provider_name,
                    model_id=model_id,
                    task_id=task.task_id,
                    retryable=False,
                    attempts=0,
                    raw_error="Stopped by user request.",
                )
                self.last_run_summary = {
                    "total_planned": total_plan,
                    "completed": len(results_with_tasks),
                    "skipped": skipped_count,
                    "live_calls": live_calls,
                    "aborted": True,
                    "error": abort_exc.to_dict(),
                }
                if progress_callback is not None:
                    progress_callback(
                        {
                            "stage": "eval_aborted",
                            "idx": idx,
                            "total": total_plan,
                            "mode": mode,
                            **abort_exc.to_dict(),
                        }
                    )
                raise abort_exc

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

            request_payload = {
                "provider": provider_name,
                "model_id": model_id,
                "task_id": task.task_id,
                "prompt_mode": mode,
                "system_prompt": SYSTEM_PROMPT,
                "user_prompt": user_prompt,
                "image_filename": img_path.name if img_path is not None else None,
                "temperature": temperature,
                "max_output_tokens": max_output_tokens,
            }

            cached = self.cache.get(cache_key)
            if cached is not None:
                payload = cached
                source = "cached"
                self.cache.log_request(
                    cache_key=cache_key,
                    provider=provider_name,
                    model_id=model_id,
                    task_id=task.task_id,
                    prompt_mode=mode,
                    source=source,
                    request_payload=request_payload,
                    response_payload=payload,
                )
                if progress_callback is None:
                    print(
                        f"[{idx}/{total_plan}] {model_id} ({mode}) {task.task_id} -> CACHED",
                        flush=True,
                    )
            else:
                if max_calls is not None and live_calls >= max_calls:
                    continue
                pkey = (provider_name, model_id, model_cfg.get("base_url"))
                if pkey not in providers:
                    try:
                        if self._provider_factory is create_provider:
                            providers[pkey] = create_provider(
                                provider_name,
                                model_id,
                                base_url=model_cfg.get("base_url"),
                                api_key=model_cfg.get("api_key"),
                                env_var=model_cfg.get("api_key_env"),
                            )
                        else:
                            providers[pkey] = self._provider_factory(provider_name, model_id)
                    except Exception as exc:
                        info = classify_provider_error(
                            exc,
                            provider=provider_name,
                            model_id=model_id,
                            base_url=model_cfg.get("base_url"),
                        )
                        abort_exc = EvaluationAbortedError(
                            code=info["code"],
                            title=info["title"],
                            message=info["message"],
                            user_action=info["user_action"],
                            provider=provider_name,
                            model_id=model_id,
                            task_id=task.task_id,
                            http_status=info["http_status"],
                            retryable=False,
                            attempts=0,
                            raw_error=info["raw_error"],
                        )
                        self.cache.log_request(
                            cache_key=cache_key,
                            provider=provider_name,
                            model_id=model_id,
                            task_id=task.task_id,
                            prompt_mode=mode,
                            source="error",
                            request_payload=request_payload,
                            response_payload=abort_exc.to_dict(),
                        )
                        self.last_run_summary = {
                            "total_planned": total_plan,
                            "completed": len(results_with_tasks),
                            "skipped": skipped_count,
                            "live_calls": live_calls,
                            "aborted": True,
                            "error": abort_exc.to_dict(),
                        }
                        if progress_callback is not None:
                            progress_callback(
                                {
                                    "stage": "eval_aborted",
                                    "idx": idx,
                                    "total": total_plan,
                                    "mode": mode,
                                    **abort_exc.to_dict(),
                                }
                            )
                        raise abort_exc from exc

                if min_interval > 0 and last_call_ts is not None:
                    elapsed = time.monotonic() - last_call_ts
                    if elapsed < min_interval:
                        wait_s = min_interval - elapsed
                        if cancel_event is not None:
                            cancel_event.wait(wait_s)
                        else:
                            self._sleep(wait_s)

                if cancel_event is not None and cancel_event.is_set():
                    abort_exc = EvaluationAbortedError(
                        code="USER_CANCELLED",
                        title="Evaluation Stopped by User",
                        message=f"Stopped at step {idx}/{total_plan} ({len(results_with_tasks)} task(s) completed before stopping).",
                        user_action="Click Review & Restart Evaluation when you are ready to run again (any completed tasks remain cached).",
                        provider=provider_name,
                        model_id=model_id,
                        task_id=task.task_id,
                        retryable=False,
                        attempts=0,
                        raw_error="Stopped by user request.",
                    )
                    self.last_run_summary = {
                        "total_planned": total_plan,
                        "completed": len(results_with_tasks),
                        "skipped": skipped_count,
                        "live_calls": live_calls,
                        "aborted": True,
                        "error": abort_exc.to_dict(),
                    }
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "stage": "eval_aborted",
                                "idx": idx,
                                "total": total_plan,
                                "mode": mode,
                                **abort_exc.to_dict(),
                            }
                        )
                    raise abort_exc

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

                def _on_reasoning(chunk_text: str) -> None:
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "stage": "item_reasoning",
                                "idx": idx,
                                "total": total_plan,
                                "model_id": model_id,
                                "mode": mode,
                                "task_id": task.task_id,
                                "chunk": chunk_text,
                            }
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
                        on_reasoning_chunk=_on_reasoning,
                        provider_name=provider_name,
                        base_url=model_cfg.get("base_url"),
                        task_id=task.task_id,
                        cancel_event=cancel_event,
                    )
                except EvaluationAbortedError as abort_exc:
                    self.cache.log_request(
                        cache_key=cache_key,
                        provider=provider_name,
                        model_id=model_id,
                        task_id=task.task_id,
                        prompt_mode=mode,
                        source="error",
                        request_payload=request_payload,
                        response_payload=abort_exc.to_dict(),
                    )
                    self.last_run_summary = {
                        "total_planned": total_plan,
                        "completed": len(results_with_tasks),
                        "skipped": skipped_count,
                        "live_calls": live_calls,
                        "aborted": True,
                        "error": abort_exc.to_dict(),
                    }
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "stage": "eval_aborted",
                                "idx": idx,
                                "total": total_plan,
                                "mode": mode,
                                **abort_exc.to_dict(),
                            }
                        )
                    else:
                        print(
                            f"[{idx}/{total_plan}] ABORTED {model_id} ({mode}) {task.task_id} — {abort_exc}",
                            flush=True,
                        )
                    raise

                last_call_ts = time.monotonic()
                live_calls += 1
                thinking_text = payload.get("reasoning")
                clean_payload = {k: v for k, v in payload.items() if k != "reasoning"}
                self.cache.set(cache_key, clean_payload)
                source = "live"
                self.cache.log_request(
                    cache_key=cache_key,
                    provider=provider_name,
                    model_id=model_id,
                    task_id=task.task_id,
                    prompt_mode=mode,
                    source=source,
                    request_payload=request_payload,
                    response_payload=clean_payload,
                    thinking_tokens=thinking_text,
                )
                if progress_callback is None:
                    elapsed_s = float(payload.get("latency_ms", 0)) / 1000.0
                    print(
                        f"[{idx}/{total_plan}] {model_id} ({mode}) {task.task_id} -> "
                        f"time elapsed {elapsed_s:.2f}s",
                        flush=True,
                    )

            raw_response = str(payload.get("raw_response", ""))
            parsed_json, parse_success = self.grader.parse_json(raw_response)
            if parse_success:
                parsed_json = self.grader.normalize_prediction(task, parsed_json)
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
                        "finish_reason": payload.get("finish_reason"),
                        "reasoning_tokens": payload.get("reasoning_tokens"),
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
                reasoning_tokens=payload.get("reasoning_tokens"),
                finish_reason=payload.get("finish_reason"),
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
        if final_results or not output_jsonl.exists() or output_jsonl.stat().st_size == 0:
            lines = [r.model_dump_json() for r in final_results]
            output_jsonl.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        self.last_run_summary = {
            "total_planned": total_plan,
            "completed": len(final_results),
            "skipped": skipped_count,
            "live_calls": live_calls,
        }
        return final_results
