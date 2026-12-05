"""Pluggable VLM API providers (Gemini AI Studio, OpenRouter, OpenAI)."""
from __future__ import annotations

import base64
import os
import time
from abc import ABC, abstractmethod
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


class VLMProvider(ABC):
    def __init__(self, model_id: str) -> None:
        self.model_id = model_id

    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
    ) -> dict[str, Any]:
        raise NotImplementedError


class GeminiProvider(VLMProvider):
    """Google Gemini provider using google-genai SDK."""

    def __init__(self, model_id: str, api_key: str | None = None) -> None:
        super().__init__(model_id)
        _load_env()
        resolved_key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        if not resolved_key:
            raise EnvironmentError("GEMINI_API_KEY is not set")
        from google import genai

        self._client = genai.Client(api_key=resolved_key)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
    ) -> dict[str, Any]:
        from google.genai import types

        contents: list[Any] = []
        if image_path is not None:
            img_bytes = Path(image_path).read_bytes()
            contents.append(types.Part.from_bytes(data=img_bytes, mime_type="image/png"))
        contents.append(user_prompt)

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            response_mime_type="application/json",
        )
        t0 = time.perf_counter()
        response = self._client.models.generate_content(
            model=self.model_id,
            contents=contents,
            config=config,
        )
        latency_ms = int(round((time.perf_counter() - t0) * 1000))

        usage = getattr(response, "usage_metadata", None)
        return {
            "raw_response": (response.text or "").strip(),
            "latency_ms": latency_ms,
            "input_tokens": getattr(usage, "prompt_token_count", None),
            "output_tokens": getattr(usage, "candidates_token_count", None),
        }


class OpenAICompatibleProvider(VLMProvider):
    """OpenAI / OpenRouter vision provider using openai SDK."""

    def __init__(
        self,
        model_id: str,
        api_key: str | None = None,
        base_url: str | None = None,
        env_var: str = "OPENROUTER_API_KEY",
    ) -> None:
        super().__init__(model_id)
        _load_env()
        resolved_key = api_key or os.environ.get(env_var, "").strip()
        if not resolved_key:
            raise EnvironmentError(f"{env_var} is not set")
        from openai import OpenAI

        self._client = OpenAI(api_key=resolved_key, base_url=base_url)

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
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

        t0 = time.perf_counter()
        response = self._client.chat.completions.create(
            model=self.model_id,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=temperature,
            max_tokens=max_output_tokens,
        )
        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        choice = response.choices[0].message.content or ""
        usage = getattr(response, "usage", None)
        return {
            "raw_response": choice.strip(),
            "latency_ms": latency_ms,
            "input_tokens": getattr(usage, "prompt_tokens", None),
            "output_tokens": getattr(usage, "completion_tokens", None),
        }


def create_provider(provider_name: str, model_id: str) -> VLMProvider:
    name = provider_name.strip().lower()
    if name == "gemini":
        return GeminiProvider(model_id=model_id)
    if name == "openrouter":
        return OpenAICompatibleProvider(
            model_id=model_id,
            base_url="https://openrouter.ai/api/v1",
            env_var="OPENROUTER_API_KEY",
        )
    if name == "openai":
        return OpenAICompatibleProvider(
            model_id=model_id,
            base_url=None,
            env_var="OPENAI_API_KEY",
        )
    raise ValueError(f"Unknown provider '{provider_name}'. Supported: gemini, openrouter, openai")
