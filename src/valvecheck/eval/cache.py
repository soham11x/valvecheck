"""SQLite-backed deterministic API response cache for VLM evaluations."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ResponseCache:
    """Persistent SQLite cache keyed by request parameters, task, image hash, and prompt."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                pass
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS request_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp_utc TEXT NOT NULL,
                    cache_key TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    prompt_mode TEXT NOT NULL,
                    source TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    thinking_tokens TEXT
                )
                """
            )
            cols = {
                row[1]
                for row in conn.execute("PRAGMA table_info(request_logs)").fetchall()
            }
            if "thinking_tokens" not in cols:
                conn.execute("ALTER TABLE request_logs ADD COLUMN thinking_tokens TEXT")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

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
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def get_existing_keys(self, cache_keys: Sequence[str]) -> set[str]:
        """Return the subset of cache_keys currently present in the cache."""
        unique = list(dict.fromkeys(cache_keys))
        if not unique:
            return set()
        found: set[str] = set()
        chunk_size = 500
        with self._connect() as conn:
            for start in range(0, len(unique), chunk_size):
                chunk = unique[start : start + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT cache_key FROM cache WHERE cache_key IN ({placeholders})",
                    chunk,
                ).fetchall()
                found.update(r[0] for r in rows)
        return found

    def set(self, cache_key: str, payload: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        clean_payload = {k: v for k, v in payload.items() if k != "reasoning"}
        encoded = json.dumps(clean_payload, sort_keys=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO cache (cache_key, payload_json, created_at)
                VALUES (?, ?, ?)
                """,
                (cache_key, encoded, now),
            )

    def log_request(
        self,
        *,
        cache_key: str,
        provider: str,
        model_id: str,
        task_id: str,
        prompt_mode: str,
        source: str,
        request_payload: dict[str, Any],
        response_payload: dict[str, Any],
        thinking_tokens: str | None = None,
    ) -> None:
        """Append a timestamped audit entry for every request, response, and separated thinking tokens."""
        now = datetime.now(timezone.utc).isoformat()
        separated_thinking = (
            thinking_tokens
            if thinking_tokens is not None
            else response_payload.get("reasoning")
        )
        clean_response = {k: v for k, v in response_payload.items() if k != "reasoning"}
        req_encoded = json.dumps(request_payload, sort_keys=True)
        resp_encoded = json.dumps(clean_response, sort_keys=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO request_logs (
                    timestamp_utc,
                    cache_key,
                    provider,
                    model_id,
                    task_id,
                    prompt_mode,
                    source,
                    request_json,
                    response_json,
                    thinking_tokens
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    cache_key,
                    provider,
                    model_id,
                    task_id,
                    prompt_mode,
                    source,
                    req_encoded,
                    resp_encoded,
                    separated_thinking,
                ),
            )

    def get_request_logs(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Read timestamped request/response log entries (oldest first)."""
        query = (
            "SELECT id, timestamp_utc, cache_key, provider, model_id, task_id, "
            "prompt_mode, source, request_json, response_json, thinking_tokens "
            "FROM request_logs ORDER BY id ASC"
        )
        params: tuple[Any, ...] = ()
        if limit is not None:
            query += " LIMIT ?"
            params = (limit,)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "id": r[0],
                "timestamp_utc": r[1],
                "cache_key": r[2],
                "provider": r[3],
                "model_id": r[4],
                "task_id": r[5],
                "prompt_mode": r[6],
                "source": r[7],
                "request": json.loads(r[8]),
                "response": json.loads(r[9]),
                "thinking_tokens": r[10],
            }
            for r in rows
        ]
