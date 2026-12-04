"""SQLite-backed deterministic API response cache for VLM evaluations."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ResponseCache:
    """Persistent SQLite cache keyed by request parameters, task, image hash, and prompt."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS responses (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def make_key(
        self,
        model_id: str,
        task_id: str,
        prompt_mode: str,
        prompt_text: str,
        image_hash: str = "",
        provider: str = "",
        model_parameters: str = "",
        schema_version: str = "4",
    ) -> str:
        material = "|".join(
            [
                provider,
                model_id,
                model_parameters,
                task_id,
                image_hash,
                prompt_mode,
                prompt_text,
                schema_version,
            ]
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def get(self, cache_key: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM responses WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def set(self, cache_key: str, payload: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        encoded = json.dumps(payload, sort_keys=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO responses (cache_key, payload_json, created_at)
                VALUES (?, ?, ?)
                """,
                (cache_key, encoded, now),
            )
            conn.commit()
