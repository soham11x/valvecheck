from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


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


def create_provider(provider_name: str, model_id: str) -> VLMProvider:
    raise NotImplementedError
