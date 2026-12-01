from __future__ import annotations

from typing import Any

from valvecheck.schemas import EvalResult


class MetricsAggregator:
    def summarize(self, results: list[EvalResult]) -> dict[str, Any]:
        raise NotImplementedError

    def compute_cfs(self, results: list[EvalResult]) -> dict[str, dict[str, float]]:
        raise NotImplementedError
