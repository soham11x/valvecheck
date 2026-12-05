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

    seed_dir = tmp_path / "pid_easy_42"
    assert not (tmp_path / "diagrams").exists()
    manifest_file = seed_dir / "manifest.json"
    assert manifest_file.exists()
    assert (seed_dir / "base").is_dir()
    assert (seed_dir / "edit").is_dir()

    # Verify base diagrams live in base/ and counterfactual edits live in edit/
    # with .png and .manifest.json at root of base/ or edit/, remaining artifacts in artifacts/,
    # and no family name in the diagram_id or filenames.
    for ref in ds_manifest.diagrams:
        assert ref.family not in ref.diagram_id
        role_dir = seed_dir / ("edit" if "__cf_" in ref.diagram_id else "base")
        assert (role_dir / f"{ref.diagram_id}.png").is_file()
        assert (role_dir / f"{ref.diagram_id}.manifest.json").is_file()
        art_dir = role_dir / "artifacts"
        assert (art_dir / f"{ref.diagram_id}.svg").is_file()
        assert (art_dir / f"{ref.diagram_id}.graph.json").is_file()
        assert (art_dir / f"{ref.diagram_id}.dexpi.json").is_file()

    report = SVGAuditor().run_audit(manifest_file)
    assert report.total_checked == 2
    assert report.passed == 2
    assert report.failed == 0
    assert report.issues == []


def test_cli_generate_validate_and_eval_max_calls_zero(tmp_path: Path) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "ds"
    res_gen = runner.invoke(
        app,
        ["generate", "--tier", "easy", "--seed", "42", "43", "--output", str(out_dir)],
    )
    assert res_gen.exit_code == 0, res_gen.output
    assert not (out_dir / "diagrams").exists()

    seed42_manifest = out_dir / "pid_easy_42" / "manifest.json"
    seed43_manifest = out_dir / "pid_easy_43" / "manifest.json"
    assert seed42_manifest.exists()
    assert seed43_manifest.exists()

    # Passing multiple tiers selects only the last one passed
    double_tier = runner.invoke(
        app,
        ["generate", "--tier", "easy", "--tier", "medium", "--seed", "45", "--output", str(out_dir)],
    )
    assert double_tier.exit_code == 0, double_tier.output
    assert (out_dir / "pid_medium_45" / "manifest.json").exists()
    assert not (out_dir / "pid_easy_45").exists()

    # Only --tier all generates all three tiers under pid_all_<seed>/{base,edit}
    all_tier = runner.invoke(app, ["generate", "--tier", "all", "--seed", "44", "--output", str(out_dir)])
    assert all_tier.exit_code == 0, all_tier.output
    seed44_manifest = out_dir / "pid_all_44" / "manifest.json"
    assert seed44_manifest.exists()
    assert (out_dir / "pid_all_44" / "base" / "pid_easy_44.png").is_file()
    assert (out_dir / "pid_all_44" / "base" / "pid_medium_44.png").is_file()
    assert (out_dir / "pid_all_44" / "base" / "pid_hard_44.png").is_file()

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

    results_root = tmp_path / "results"
    res_eval = runner.invoke(
        app,
        [
            "evaluate",
            "--config",
            "configs/default_benchmark.yaml",
            "--dataset",
            str(seed42_manifest),
            "--output",
            str(results_root),
            "--retry",
            "false",
            "--max-calls",
            "0",
        ],
    )
    assert res_eval.exit_code == 0, res_eval.output
    assert "Evaluation complete:" in res_eval.output
    assert "Generated report" in res_eval.output
    run_res_dir = results_root / "pid_easy_42_results"
    assert (run_res_dir / "eval_results.jsonl").is_file()
    assert (run_res_dir / "diagnostic_report.md").is_file()
    assert (run_res_dir / "failure_gallery.md").is_file()
    assert (run_res_dir / "task_gallery.md").is_file()
    assert (run_res_dir / "charts").is_dir()
