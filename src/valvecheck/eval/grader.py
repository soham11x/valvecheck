from __future__ import annotations

from typing import Any

from valvecheck.schemas import ErrorCategory, EvalResult, TaskRecord


class DeterministicGrader:
    def parse_json(self, raw_response: str) -> tuple[dict[str, Any] | None, bool]:
        raise NotImplementedError

    def score_prediction(
        self, task: TaskRecord, parsed_json: dict[str, Any] | None
    ) -> tuple[float, float | None]:
        raise NotImplementedError

    def classify_error(
        self,
        result: EvalResult,
        task: TaskRecord,
        paired_result: EvalResult | None = None,
    ) -> ErrorCategory | None:
        raise NotImplementedError
