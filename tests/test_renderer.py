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

    seed_dir = tmp_path / "diagram_42"
    assert not (tmp_path / "diagrams").exists()
    manifest_file = seed_dir / "manifest.json"
    assert manifest_file.exists()

    # Verify each diagram output is in its own folder under diagram_<seed>/
    # with .png and .manifest.json at root, all remaining artifacts inside artifacts/,
    # and no family name in the diagram_id or filenames.
    for ref in ds_manifest.diagrams:
        assert ref.family not in ref.diagram_id
        bundle_dir = seed_dir / ref.diagram_id
        assert bundle_dir.is_dir()
        root_entries = {p.name for p in bundle_dir.iterdir()}
        assert root_entries == {
            f"{ref.diagram_id}.png",
            f"{ref.diagram_id}.manifest.json",
            "artifacts",
        }
        art_entries = {p.name for p in (bundle_dir / "artifacts").iterdir()}
        assert art_entries == {
            f"{ref.diagram_id}_1500.png",
            f"{ref.diagram_id}.svg",
            f"{ref.diagram_id}.graph.json",
            f"{ref.diagram_id}.dexpi.json",
        }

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
        ["generate", "--tier", "easy", "--seed", "42", "43", "--output", str(out_dir)],
    )
    assert res_gen.exit_code == 0, res_gen.output
    assert not (out_dir / "diagrams").exists()

    seed42_manifest = out_dir / "diagram_42" / "manifest.json"
    seed43_manifest = out_dir / "diagram_43" / "manifest.json"
    assert seed42_manifest.exists()
    assert seed43_manifest.exists()

    # Allow --tier all and reject invalid tiers and removed flags (--family, --count, --no-overwrite)
    all_tier = runner.invoke(app, ["generate", "--tier", "all", "--seed", "44", "--output", str(out_dir)])
    assert all_tier.exit_code == 0, all_tier.output
    seed44_manifest = out_dir / "diagram_44" / "manifest.json"
    assert seed44_manifest.exists()
    assert (out_dir / "diagram_44" / "pid_easy_44").is_dir()
    assert (out_dir / "diagram_44" / "pid_medium_44").is_dir()
    assert (out_dir / "diagram_44" / "pid_hard_44").is_dir()

    bad_tier = runner.invoke(app, ["generate", "--tier", "invalid", "--seed", "42", "--output", str(out_dir)])
    assert bad_tier.exit_code != 0
    bad_family = runner.invoke(app, ["generate", "--tier", "easy", "--family", "series_bypass", "--output", str(out_dir)])
    assert bad_family.exit_code != 0
    bad_count = runner.invoke(app, ["generate", "--tier", "easy", "--count", "2", "--output", str(out_dir)])
    assert bad_count.exit_code != 0

    res_val = runner.invoke(
        app,
        ["validate", "--dataset", str(seed42_manifest)],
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
            str(seed42_manifest),
            "--output",
            str(eval_out),
            "--include-blind-baseline",
            "--dry-run",
        ],
    )
    assert res_eval.exit_code == 0, res_eval.output
    assert "Dry run" in res_eval.output
