from __future__ import annotations

from pathlib import Path
from typing import Any


class ResponseCache:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def make_key(
        self, model_id: str, task_id: str, prompt_mode: str, prompt_text: str
    ) -> str:
        raise NotImplementedError

    def get(self, cache_key: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def set(self, cache_key: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError
