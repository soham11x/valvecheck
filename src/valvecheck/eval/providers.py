"""Pluggable VLM API providers (Gemini AI Studio, OpenRouter, OpenAI)."""
from __future__ import annotations

import base64
import os
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _load_env() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        import os

        env_path = Path(".env")
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and v and k not in os.environ:
                    os.environ[k] = v


def _extract_openai_reasoning(obj: Any) -> str:
    """Extract reasoning/thinking text from an OpenAI-compatible delta or message."""
    if obj is None:
        return ""
    for attr in ("reasoning", "reasoning_content"):
        val = getattr(obj, attr, None)
        if isinstance(val, str) and val:
            return val
    extra = getattr(obj, "model_extra", None)
    if isinstance(extra, dict):
        for key in ("reasoning", "reasoning_content"):
            val = extra.get(key)
            if isinstance(val, str) and val:
                return val
        details = extra.get("reasoning_details")
        if isinstance(details, list):
            parts: list[str] = []
            for item in details:
                if isinstance(item, dict):
                    txt = item.get("text")
                    if isinstance(txt, str) and txt:
                        parts.append(txt)
            if parts:
                return "".join(parts)
    details = getattr(obj, "reasoning_details", None)
    if isinstance(details, list):
        parts = []
        for item in details:
            txt = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
            if isinstance(txt, str) and txt:
                parts.append(txt)
        if parts:
            return "".join(parts)
    return ""


def _extract_openai_reasoning_tokens(usage: Any) -> int | None:
    if usage is None:
        return None
    details = getattr(usage, "completion_tokens_details", None)
    if details is not None:
        rt = getattr(details, "reasoning_tokens", None)
        if isinstance(rt, int):
            return rt
        if isinstance(details, dict) and isinstance(details.get("reasoning_tokens"), int):
            return details["reasoning_tokens"]
    return None


class VLMProvider(ABC):
    supports_reasoning_stream: bool = False

    def __init__(self, model_id: str) -> None:
        self.model_id = model_id

    def verify_credentials(self) -> None:
        """Optional lightweight pre-flight check when all tasks would otherwise hit cache."""
        return None

    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 32768,
    ) -> dict[str, Any]:
        raise NotImplementedError


class GeminiProvider(VLMProvider):
    """Google Gemini provider using google-genai SDK."""

    supports_reasoning_stream: bool = True

    def __init__(
        self,
        model_id: str,
        api_key: str | None = None,
        env_var: str | None = None,
    ) -> None:
        super().__init__(model_id)
        _load_env()
        if api_key is not None:
            resolved_key = api_key
        elif env_var:
            resolved_key = os.environ.get(env_var, "").strip()
            if not resolved_key:
                raise EnvironmentError(f"{env_var} is not set")
        else:
            raise EnvironmentError("GeminiProvider requires api_key or api_key_env in config")
        from google import genai

        self._client = genai.Client(api_key=resolved_key)

    def verify_credentials(self) -> None:
        self._client.models.get(model=self.model_id)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 32768,
        on_reasoning_chunk: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        from google.genai import types

        contents: list[Any] = []
        if image_path is not None:
            img_bytes = Path(image_path).read_bytes()
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
        contents.append(user_prompt)

        def _make_config(include_thoughts: bool) -> Any:
            kwargs: dict[str, Any] = {
                "system_instruction": system_prompt,
                "temperature": temperature,
                "max_output_tokens": max_output_tokens,
                "response_mime_type": "application/json",
            }
            if include_thoughts and hasattr(types, "ThinkingConfig"):
                kwargs["thinking_config"] = types.ThinkingConfig(include_thoughts=True)
            return types.GenerateContentConfig(**kwargs)

        t0 = time.perf_counter()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        finish_reason: str | None = None
        usage: Any = None

        def _consume_stream(cfg: Any) -> None:
            nonlocal finish_reason, usage
            for chunk in self._client.models.generate_content_stream(
                model=self.model_id,
                contents=contents,
                config=cfg,
            ):
                if getattr(chunk, "usage_metadata", None) is not None:
                    usage = chunk.usage_metadata
                candidates = getattr(chunk, "candidates", None) or []
                for cand in candidates:
                    fr = getattr(cand, "finish_reason", None)
                    if fr is not None:
                        finish_reason = str(fr.value if hasattr(fr, "value") else fr)
                    cand_content = getattr(cand, "content", None)
                    parts = getattr(cand_content, "parts", None) or []
                    for part in parts:
                        txt = getattr(part, "text", None)
                        if not txt:
                            continue
                        if getattr(part, "thought", False):
                            reasoning_parts.append(txt)
                            if on_reasoning_chunk is not None:
                                on_reasoning_chunk(txt)
                        else:
                            content_parts.append(txt)

        try:
            _consume_stream(_make_config(include_thoughts=True))
        except Exception as exc:
            if "thinking" in str(exc).lower() and not content_parts and not reasoning_parts:
                _consume_stream(_make_config(include_thoughts=False))
            else:
                raise

        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        reasoning_text = "".join(reasoning_parts).strip() or None
        return {
            "raw_response": "".join(content_parts).strip(),
            "reasoning": reasoning_text,
            "finish_reason": finish_reason,
            "latency_ms": latency_ms,
            "input_tokens": getattr(usage, "prompt_token_count", None),
            "output_tokens": getattr(usage, "candidates_token_count", None),
            "reasoning_tokens": getattr(usage, "thoughts_token_count", None),
        }


class OpenAICompatibleProvider(VLMProvider):
    """OpenAI-compatible vision provider (local, OpenRouter, OpenAI) using openai SDK."""

    supports_reasoning_stream: bool = True

    def __init__(
        self,
        model_id: str,
        api_key: str | None = None,
        base_url: str | None = None,
        env_var: str | None = None,
    ) -> None:
        super().__init__(model_id)
        _load_env()
        if api_key is not None:
            resolved_key = api_key
        elif env_var:
            resolved_key = os.environ.get(env_var, "").strip()
            if not resolved_key:
                raise EnvironmentError(f"{env_var} is not set")
        else:
            resolved_key = "local"
        from openai import OpenAI

        # Disable hidden SDK retries so EvalRunner controls retry policy & fast-fail exactly.
        self._base_url = base_url
        self._api_key = resolved_key
        self._client = OpenAI(api_key=resolved_key, base_url=base_url, max_retries=0)

    def verify_credentials(self) -> None:
        base = (self._base_url or "").lower()
        if "api.openai.com" in base:
            self._client.models.retrieve(self.model_id)
        elif "openrouter.ai" in base:
            import urllib.error
            import urllib.request

            req = urllib.request.Request(
                f"{self._base_url.rstrip('/')}/auth/key",
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status >= 400:
                        raise RuntimeError(f"Error code: {resp.status} - Unauthorized")
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 402, 403):
                    raise RuntimeError(f"Error code: {exc.code} - {exc.reason}") from exc
            except urllib.error.URLError as exc:
                raise ConnectionError(f"Connection error: {exc.reason}") from exc

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 32768,
        on_reasoning_chunk: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        user_content: list[dict[str, Any]] = []
        if image_path is not None:
            b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                }
            )
        user_content.append({"type": "text", "text": user_prompt})

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

        t0 = time.perf_counter()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        finish_reason: str | None = None
        usage: Any = None

        def _run_stream(with_stream_options: bool) -> None:
            nonlocal finish_reason, usage
            kwargs: dict[str, Any] = {
                "model": self.model_id,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_output_tokens,
                "stream": True,
            }
            if with_stream_options:
                kwargs["stream_options"] = {"include_usage": True}
            stream = self._client.chat.completions.create(**kwargs)
            for chunk in stream:
                err_obj = getattr(chunk, "error", None)
                if err_obj is None and isinstance(getattr(chunk, "model_extra", None), dict):
                    err_obj = chunk.model_extra.get("error")
                if err_obj:
                    raise RuntimeError(f"Provider stream error: {err_obj}")
                if getattr(chunk, "usage", None) is not None:
                    usage = chunk.usage
                choices = getattr(chunk, "choices", None) or []
                for ch in choices:
                    fr = getattr(ch, "finish_reason", None)
                    if fr:
                        finish_reason = str(fr)
                    delta = getattr(ch, "delta", None)
                    if delta is None:
                        continue
                    r_chunk = _extract_openai_reasoning(delta)
                    if r_chunk:
                        reasoning_parts.append(r_chunk)
                        if on_reasoning_chunk is not None:
                            on_reasoning_chunk(r_chunk)
                    c_chunk = getattr(delta, "content", None)
                    if isinstance(c_chunk, str) and c_chunk:
                        content_parts.append(c_chunk)

        try:
            _run_stream(with_stream_options=True)
        except Exception as exc:
            err_l = str(exc).lower()
            if not content_parts and not reasoning_parts and ("stream_options" in err_l or "include_usage" in err_l):
                _run_stream(with_stream_options=False)
            elif not content_parts and not reasoning_parts and "stream" in err_l:
                response = self._client.chat.completions.create(
                    model=self.model_id,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_output_tokens,
                )
                usage = getattr(response, "usage", None)
                ch0 = response.choices[0]
                finish_reason = getattr(ch0, "finish_reason", None)
                msg = ch0.message
                r_text = _extract_openai_reasoning(msg)
                if r_text:
                    reasoning_parts.append(r_text)
                    if on_reasoning_chunk is not None:
                        on_reasoning_chunk(r_text)
                if msg.content:
                    content_parts.append(msg.content)
            else:
                raise

        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        reasoning_text = "".join(reasoning_parts).strip() or None
        return {
            "raw_response": "".join(content_parts).strip(),
            "reasoning": reasoning_text,
            "finish_reason": finish_reason,
            "latency_ms": latency_ms,
            "input_tokens": getattr(usage, "prompt_tokens", None),
            "output_tokens": getattr(usage, "completion_tokens", None),
            "reasoning_tokens": _extract_openai_reasoning_tokens(usage),
        }


def create_provider(
    provider_name: str,
    model_id: str,
    base_url: str | None = None,
    api_key: str | None = None,
    env_var: str | None = None,
) -> VLMProvider:
    name = provider_name.strip().lower()
    if name == "gemini":
        return GeminiProvider(model_id=model_id, api_key=api_key, env_var=env_var)
    if name in ("local", "openai_compatible", "openrouter", "openai"):
        if name != "local" and not base_url:
            raise ValueError(f"Provider '{provider_name}' requires base_url in config")
        return OpenAICompatibleProvider(
            model_id=model_id,
            api_key=api_key,
            base_url=base_url,
            env_var=env_var,
        )
    raise ValueError(
        f"Unknown provider '{provider_name}'. Supported: local, openai_compatible, gemini, openrouter, openai"
    )
