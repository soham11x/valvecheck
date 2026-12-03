from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console

from valvecheck.generator.pipeline import generate_dataset, validate_cli_family
from valvecheck.validation import SVGAuditor

app = typer.Typer(name="valvecheck", no_args_is_help=True)
console = Console()


@app.command()
def generate(
    config: Path = typer.Option(Path("configs/default_benchmark.yaml"), "--config"),
    seed: Optional[int] = typer.Option(None, "--seed"),
    tier: Optional[str] = typer.Option(None, "--tier", help="easy, medium, hard, or all"),
    count: Optional[int] = typer.Option(None, "--count", help="Diagrams per tier"),
    family: Optional[str] = typer.Option(None, "--family", help="Specific composition family"),
    output: Optional[Path] = typer.Option(None, "--output", help="Dataset output directory"),
    no_overwrite: bool = typer.Option(False, "--no-overwrite", help="Refuse overwriting existing bundles"),
) -> None:
    """Generate validated graph-first P&ID diagram bundles and dataset manifest."""
    cfg = yaml.safe_load(config.read_text(encoding="utf-8")) if config.exists() else {}
    ds_cfg = cfg.get("dataset", {})

    resolved_seed = seed if seed is not None else int(cfg.get("seed", 42))
    if tier is not None:
        tiers = ["easy", "medium", "hard"] if tier.lower() == "all" else [tier.lower()]
    else:
        tiers = [t.lower() for t in ds_cfg.get("tiers", ["easy", "medium", "hard"])]

    diagrams_per_tier = count if count is not None else int(ds_cfg.get("diagrams_per_tier", 1))
    if diagrams_per_tier < 1:
        raise typer.BadParameter("--count must be >= 1")

    out_dir = output if output is not None else Path(cfg.get("output_dir", "outputs")) / "dataset"
    task_types = ds_cfg.get("task_types")

    validate_cli_family(tiers, family)
    manifest = generate_dataset(
        tiers=tiers,
        seed=resolved_seed,
        diagrams_per_tier=diagrams_per_tier,
        output_dir=out_dir,
        family=family,
        task_types=task_types,
        allow_overwrite=not no_overwrite,
    )
    console.print(
        f"[green]Generated {manifest.total_diagrams} diagram(s) and {manifest.total_tasks} task(s)[/green] "
        f"-> {out_dir / 'manifest.json'}"
    )


@app.command()
def validate(
    dataset: Path = typer.Option(Path("outputs/dataset/manifest.json"), "--dataset"),
) -> None:
    """Audit artifact hashes, geometry invariants, and visible SVG agreement."""
    auditor = SVGAuditor()
    report = auditor.run_audit(dataset)
    if report.failed > 0:
        for issue in report.issues:
            console.print(f"[red]FAIL[/red] {issue.diagram_id} [{issue.check_name}]: {issue.message}")
        raise typer.Exit(code=1)
    console.print(
        f"[green]Validation passed[/green]: {report.passed}/{report.total_checked} bundle(s) verified."
    )


@app.command("export-spotcheck")
def export_spotcheck(
    dataset: Path = typer.Option(Path("outputs/dataset/manifest.json"), "--dataset"),
    count: int = typer.Option(15, "--count"),
) -> None:
    console.print(f"export-spotcheck: dataset={dataset} count={count}")
    raise NotImplementedError("export-spotcheck pipeline not yet implemented")


@app.command()
def evaluate(
    config: Path = typer.Option(Path("configs/default_benchmark.yaml"), "--config"),
    include_blind_baseline: bool = typer.Option(False, "--include-blind-baseline"),
    rpm: Optional[int] = typer.Option(None, "--rpm"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    max_calls: Optional[int] = typer.Option(None, "--max-calls"),
) -> None:
    console.print(
        f"evaluate: config={config} blind={include_blind_baseline} rpm={rpm} dry_run={dry_run} max_calls={max_calls}"
    )
    raise NotImplementedError("evaluate pipeline not yet implemented")


@app.command()
def report(
    results: Path = typer.Option(Path("outputs/eval/eval_results.jsonl"), "--results"),
) -> None:
    console.print(f"report: results={results}")
    raise NotImplementedError("report pipeline not yet implemented")


@app.command("run-all")
def run_all(
    config: Path = typer.Option(Path("configs/smoke_test.yaml"), "--config"),
    seed: Optional[int] = typer.Option(None, "--seed"),
) -> None:
    console.print(f"run-all: config={config} seed={seed}")
    raise NotImplementedError("run-all pipeline not yet implemented")


if __name__ == "__main__":
    app()
