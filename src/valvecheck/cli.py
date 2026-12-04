from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console

from valvecheck.eval import EvalRunner, ResponseCache
from valvecheck.generator.pipeline import generate_dataset, validate_cli_family
from valvecheck.report import ReportGenerator
from valvecheck.validation import SpotCheckExporter, SVGAuditor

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
    edit_types = ds_cfg.get("edit_types")

    validate_cli_family(tiers, family)
    manifest = generate_dataset(
        tiers=tiers,
        seed=resolved_seed,
        diagrams_per_tier=diagrams_per_tier,
        output_dir=out_dir,
        family=family,
        task_types=task_types,
        edit_types=edit_types,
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
    output_dir: Path = typer.Option(Path("outputs/validation"), "--output-dir"),
    seed: int = typer.Option(42, "--seed"),
) -> None:
    """Export stratified 1500px diagrams to CSV and HTML for human spot-check review."""
    exporter = SpotCheckExporter()
    csv_path, html_path = exporter.export(
        manifest_path=dataset,
        output_csv=output_dir / "spot_check.csv",
        output_html=output_dir / "spot_check.html",
        count=count,
        seed=seed,
    )
    console.print(f"[green]Exported spot-check[/green]: {csv_path} and {html_path}")


@app.command()
def evaluate(
    config: Path = typer.Option(Path("configs/default_benchmark.yaml"), "--config"),
    dataset: Optional[Path] = typer.Option(None, "--dataset", help="Path to dataset manifest.json"),
    output: Optional[Path] = typer.Option(None, "--output", help="Path to eval_results.jsonl"),
    include_blind_baseline: bool = typer.Option(False, "--include-blind-baseline"),
    rpm: Optional[int] = typer.Option(None, "--rpm"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    max_calls: Optional[int] = typer.Option(None, "--max-calls"),
) -> None:
    """Run cached multi-VLM evaluation (and optional text-only blind baseline) on a dataset."""
    cfg = yaml.safe_load(config.read_text(encoding="utf-8")) if config.exists() else {}
    eval_cfg = cfg.get("evaluation", {})
    out_root = Path(cfg.get("output_dir", "outputs"))

    manifest_path = dataset if dataset is not None else out_root / "dataset" / "manifest.json"
    output_jsonl = output if output is not None else out_root / "eval" / "eval_results.jsonl"
    cache_path = out_root / "eval" / "cache.sqlite"

    models = eval_cfg.get("models", [])
    if not models:
        raise typer.BadParameter("No models configured under evaluation.models")

    resolved_rpm = rpm if rpm is not None else int(eval_cfg.get("rpm", 10))
    blind_count = int(eval_cfg.get("blind_baseline_count", 32))
    temperature = float(eval_cfg.get("temperature", 0.0))
    max_output_tokens = int(eval_cfg.get("max_output_tokens", 256))

    runner = EvalRunner(cache=ResponseCache(cache_path), rpm=resolved_rpm)
    results = runner.run(
        manifest_path=manifest_path,
        output_jsonl=output_jsonl,
        models=models,
        include_blind_baseline=include_blind_baseline,
        blind_baseline_count=blind_count,
        dry_run=dry_run,
        max_calls=max_calls,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )
    if dry_run:
        summary = getattr(runner, "last_dry_run_summary", {})
        console.print(
            f"[cyan]Dry run[/cyan]: planned={summary.get('total_planned', 0)} "
            f"cached={summary.get('cached', 0)} uncached_api_calls={summary.get('uncached_api_calls', 0)}"
        )
        return
    console.print(
        f"[green]Evaluated {len(results)} prediction(s)[/green] -> {output_jsonl}"
    )


@app.command()
def report(
    results: Path = typer.Option(Path("outputs/eval/eval_results.jsonl"), "--results"),
    output_dir: Path = typer.Option(Path("outputs/report"), "--output-dir"),
    dataset: Optional[Path] = typer.Option(
        Path("outputs/dataset/manifest.json"), "--dataset", help="Optional dataset manifest.json"
    ),
) -> None:
    """Build diagnostic_report.md, failure_gallery.md, and charts from eval_results.jsonl."""
    gen = ReportGenerator()
    manifest_arg = dataset if (dataset is not None and dataset.exists()) else None
    report_path, gallery_path = gen.generate(
        results_jsonl=results,
        output_dir=output_dir,
        manifest_path=manifest_arg,
    )
    console.print(f"[green]Generated report[/green]: {report_path} and {gallery_path}")


@app.command("run-all")
def run_all(
    config: Path = typer.Option(Path("configs/smoke_test.yaml"), "--config"),
    seed: Optional[int] = typer.Option(None, "--seed"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    max_calls: Optional[int] = typer.Option(None, "--max-calls"),
    include_blind_baseline: bool = typer.Option(True, "--include-blind-baseline/--no-blind-baseline"),
) -> None:
    """Run end-to-end pipeline: generate -> validate -> export-spotcheck -> evaluate -> report."""
    cfg = yaml.safe_load(config.read_text(encoding="utf-8")) if config.exists() else {}
    out_root = Path(cfg.get("output_dir", "outputs"))
    ds_dir = out_root / "dataset"
    val_dir = out_root / "validation"
    eval_jsonl = out_root / "eval" / "eval_results.jsonl"
    report_dir = out_root / "report"

    generate(config=config, seed=seed, output=ds_dir)
    manifest_path = ds_dir / "manifest.json"
    validate(dataset=manifest_path)
    export_spotcheck(dataset=manifest_path, output_dir=val_dir, seed=seed or int(cfg.get("seed", 42)))
    evaluate(
        config=config,
        dataset=manifest_path,
        output=eval_jsonl,
        include_blind_baseline=include_blind_baseline,
        dry_run=dry_run,
        max_calls=max_calls,
    )
    if not dry_run:
        report(results=eval_jsonl, output_dir=report_dir, dataset=manifest_path)


if __name__ == "__main__":
    app()
