"""Tests for MetricsAggregator, ChartBuilder, ReportGenerator, SpotCheckExporter, and CLI."""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from typer.testing import CliRunner

from valvecheck.cli import app
from valvecheck.generator import generate_dataset
from valvecheck.report import ChartBuilder, MetricsAggregator, ReportGenerator
from valvecheck.schemas import (
    DifficultyTier,
    EditType,
    ErrorCategory,
    EvalResult,
    PairRole,
    TaskType,
)
from valvecheck.validation import SpotCheckExporter


def _make_eval_result(
    task_id: str,
    model_id: str = "gemini-2.5-flash",
    prompt_mode: str = "multimodal",
    tier: DifficultyTier = DifficultyTier.EASY,
    task_type: TaskType = TaskType.FLOW_REACHABILITY,
    score: float = 1.0,
    pair_id: str | None = None,
    pair_role: PairRole = PairRole.STANDALONE,
    edit_type: EditType | None = None,
    parsed_json: dict | None = None,
    error_category: ErrorCategory | None = None,
) -> EvalResult:
    return EvalResult(
        task_id=task_id,
        pair_id=pair_id,
        pair_role=pair_role,
        edit_type=edit_type,
        difficulty_tier=tier,
        task_type=task_type,
        model_id=model_id,
        prompt_mode=prompt_mode,
        raw_response=json.dumps(parsed_json) if parsed_json is not None else "bad",
        parsed_json=parsed_json,
        parse_success=parsed_json is not None,
        primary_score=score,
        secondary_score=None,
        error_category=error_category,
        latency_ms=25,
        timestamp_utc=datetime.now(timezone.utc),
    )


def test_metrics_charts_and_report_generation(tmp_path: Path) -> None:
    ds_dir = tmp_path / "dataset"
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    manifest_path = ds_dir / "manifest.json"
    paired = [t for t in ds_manifest.tasks if t.pair_id is not None]
    base_t = next(t for t in paired if t.pair_role == PairRole.BASE)
    edit_t = next(t for t in paired if t.pair_role == PairRole.EDIT)
    standalone_t = next(t for t in ds_manifest.tasks if t.pair_id is None)

    results = [
        _make_eval_result(
            base_t.task_id,
            score=1.0,
            pair_id=base_t.pair_id,
            pair_role=PairRole.BASE,
            edit_type=EditType.VALVE_STATE_FLIP,
            parsed_json={"reachable": True},
        ),
        _make_eval_result(
            edit_t.task_id,
            score=0.0,
            pair_id=edit_t.pair_id,
            pair_role=PairRole.EDIT,
            edit_type=EditType.VALVE_STATE_FLIP,
            parsed_json={"reachable": True},
            error_category=ErrorCategory.VISUAL_BLINDNESS_VALVE,
        ),
        _make_eval_result(
            standalone_t.task_id,
            task_type=standalone_t.task_type,
            score=1.0,
            parsed_json=standalone_t.ground_truth,
        ),
        _make_eval_result(
            base_t.task_id,
            prompt_mode="text_only",
            score=0.0,
            parsed_json={"reachable": False},
        ),
    ]

    results_jsonl = tmp_path / "eval" / "eval_results.jsonl"
    results_jsonl.parent.mkdir(parents=True, exist_ok=True)
    results_jsonl.write_text(
        "\n".join(r.model_dump_json() for r in results) + "\n", encoding="utf-8"
    )

    agg = MetricsAggregator()
    summary = agg.summarize(results, manifest_path=manifest_path)
    m_stats = summary["per_model"]["gemini-2.5-flash"]
    assert m_stats["cfs"] == 0.0
    assert m_stats["stubbornness_rate"] == 1.0
    assert m_stats["blind_acc"] == 0.0
    assert m_stats["visual_gain"] > 0.0

    report_dir = tmp_path / "report"
    report_path, gallery_path = ReportGenerator(agg, ChartBuilder()).generate(
        results_jsonl=results_jsonl,
        output_dir=report_dir,
        manifest_path=manifest_path,
    )
    assert report_path.exists()
    assert gallery_path.exists()
    assert "Executive Leaderboard" in report_path.read_text(encoding="utf-8")
    assert "VISUAL_BLINDNESS_VALVE" in gallery_path.read_text(encoding="utf-8")
    for fname in (
        "fig1_accuracy_by_difficulty.png",
        "fig2_counterfactual_sensitivity.png",
        "fig3_accuracy_vs_crossings.png",
        "fig4_multimodal_vs_blind.png",
    ):
        assert (report_dir / "charts" / fname).exists()

    # Spot-check exporter + CLI report/export-spotcheck smoke
    runner = CliRunner()
    val_dir = tmp_path / "validation"
    res_sc = runner.invoke(
        app,
        [
            "export-spotcheck",
            "--dataset",
            str(manifest_path),
            "--count",
            "5",
            "--output-dir",
            str(val_dir),
        ],
    )
    assert res_sc.exit_code == 0, res_sc.output
    csv_path = val_dir / "spot_check.csv"
    html_path = val_dir / "spot_check.html"
    assert csv_path.exists() and html_path.exists()
    with csv_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == ds_manifest.total_diagrams

    res_rep = runner.invoke(
        app,
        [
            "report",
            "--results",
            str(results_jsonl),
            "--output-dir",
            str(tmp_path / "report_cli"),
            "--dataset",
            str(manifest_path),
        ],
    )
    assert res_rep.exit_code == 0, res_rep.output
