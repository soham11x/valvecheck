"""End-to-end dataset generation, task building, and audit verification tests."""
from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from valvecheck.cli import app
from valvecheck.generator import generate_dataset
from valvecheck.schemas import TaskType
from valvecheck.validation import SVGAuditor


def test_dataset_generation_tasks_and_audit(tmp_path: Path) -> None:
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=tmp_path,
    )
    assert ds_manifest.total_diagrams == 1
    assert ds_manifest.total_tasks == len(TaskType)

    manifest_file = tmp_path / "manifest.json"
    assert manifest_file.exists()

    report = SVGAuditor().run_audit(manifest_file)
    assert report.total_checked == 1
    assert report.passed == 1
    assert report.failed == 0
    assert report.issues == []


def test_cli_generate_and_validate_smoke(tmp_path: Path) -> None:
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
