"""End-to-end dataset generation, counterfactual pairing, task building, and audit tests."""
from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from valvecheck.cli import app
from valvecheck.generator import generate_dataset
from valvecheck.schemas import EditType, PairRole, TaskType
from valvecheck.validation import SVGAuditor


def test_dataset_generation_tasks_pairs_and_audit(tmp_path: Path) -> None:
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=tmp_path,
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    # 1 base diagram + 1 VALVE_STATE_FLIP counterfactual diagram
    assert ds_manifest.total_diagrams == 2
    # 5 standalone tasks + 2 paired tasks (base + edit)
    assert ds_manifest.total_tasks == len(TaskType) + 2

    paired = [t for t in ds_manifest.tasks if t.pair_id is not None]
    assert len(paired) == 2
    base_task = next(t for t in paired if t.pair_role == PairRole.BASE)
    edit_task = next(t for t in paired if t.pair_role == PairRole.EDIT)
    assert base_task.pair_id == edit_task.pair_id
    assert base_task.ground_truth != edit_task.ground_truth

    manifest_file = tmp_path / "manifest.json"
    assert manifest_file.exists()

    report = SVGAuditor().run_audit(manifest_file)
    assert report.total_checked == 2
    assert report.passed == 2
    assert report.failed == 0
    assert report.issues == []


def test_cli_generate_validate_and_eval_dry_run(tmp_path: Path) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "ds"
    res_gen = runner.invoke(
        app,
        ["generate", "--tier", "easy", "--seed", "42", "--count", "1", "--output", str(out_dir)],
    )
    assert res_gen.exit_code == 0, res_gen.output

    res_val = runner.invoke(
        app,
        ["validate", "--dataset", str(out_dir / "manifest.json")],
    )
    assert res_val.exit_code == 0, res_val.output
    assert "Validation passed" in res_val.output

    eval_out = tmp_path / "eval" / "eval_results.jsonl"
    res_eval = runner.invoke(
        app,
        [
            "evaluate",
            "--config",
            "configs/smoke_test.yaml",
            "--dataset",
            str(out_dir / "manifest.json"),
            "--output",
            str(eval_out),
            "--include-blind-baseline",
            "--dry-run",
        ],
    )
    assert res_eval.exit_code == 0, res_eval.output
    assert "Dry run" in res_eval.output
