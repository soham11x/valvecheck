from __future__ import annotations

from pathlib import Path

from valvecheck.report.charts import ChartBuilder
from valvecheck.report.metrics import MetricsAggregator


class ReportGenerator:
    def __init__(
        self,
        aggregator: MetricsAggregator | None = None,
        charts: ChartBuilder | None = None,
    ) -> None:
        self.aggregator = aggregator or MetricsAggregator()
        self.charts = charts or ChartBuilder()

    def generate(self, results_jsonl: Path, output_dir: Path) -> tuple[Path, Path]:
        raise NotImplementedError
