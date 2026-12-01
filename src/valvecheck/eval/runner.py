from __future__ import annotations

from pathlib import Path

from valvecheck.eval.cache import ResponseCache
from valvecheck.eval.grader import DeterministicGrader
from valvecheck.schemas import EvalResult


class EvalRunner:
    def __init__(
        self,
        cache: ResponseCache,
        grader: DeterministicGrader | None = None,
        rpm: int = 10,
    ) -> None:
        self.cache = cache
        self.grader = grader or DeterministicGrader()
        self.rpm = rpm

    def run(
        self,
        manifest_path: Path,
        output_jsonl: Path,
        models: list[dict[str, str]],
        include_blind_baseline: bool = False,
        blind_baseline_count: int = 32,
        dry_run: bool = False,
        max_calls: int | None = None,
    ) -> list[EvalResult]:
        raise NotImplementedError
