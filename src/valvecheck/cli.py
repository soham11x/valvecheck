from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

import typer
import yaml
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)

from valvecheck.eval import EvalRunner, ResponseCache
from valvecheck.generator.pipeline import generate_dataset, seed_run_dir
from valvecheck.report import ReportGenerator
from valvecheck.validation import SpotCheckExporter, SVGAuditor

app = typer.Typer(name="valvecheck", no_args_is_help=True)
console = Console()


def _resolve_manifest_path(dataset: Path) -> Path:
    """Resolve explicit manifest path or fall back to the latest per-seed manifest under dataset dir."""
    if dataset.exists():
        return dataset
    dataset_root = dataset.parent
    if dataset_root.is_dir():
        candidates = sorted(
            dataset_root.glob("diagram_*/manifest.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return candidates[0]
    return dataset


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": False})
def generate(
    ctx: typer.Context,
    config: Path = typer.Option(Path("configs/default_benchmark.yaml"), "--config"),
    seed: Optional[list[int]] = typer.Option(
        None, "--seed", help="One or more integer seeds (e.g. --seed 42 43 44)"
    ),
    tier: Optional[str] = typer.Option(None, "--tier", help="easy, medium, hard, or all"),
    output: Optional[Path] = typer.Option(None, "--output", help="Dataset output directory"),
) -> None:
    """Generate validated graph-first P&ID diagram bundles (one diagram_<seed> folder per seed)."""
    cfg = yaml.safe_load(config.read_text(encoding="utf-8")) if config.exists() else {}
    ds_cfg = cfg.get("dataset", {})

    resolved_seeds: list[int] = list(seed or [])
    for tok in ctx.args:
        try:
            resolved_seeds.append(int(tok))
        except ValueError as exc:
            raise typer.BadParameter(f"Unexpected argument or non-integer seed: '{tok}'") from exc
    if not resolved_seeds:
        resolved_seeds = [int(cfg.get("seed", 42))]

    if tier is not None:
        tier_norm = tier.strip().lower()
        if tier_norm == "all":
            resolved_tiers = ["easy", "medium", "hard"]
        elif tier_norm in ("easy", "medium", "hard"):
            resolved_tiers = [tier_norm]
        else:
            raise typer.BadParameter(
                f"Invalid tier '{tier}'. Allowed values: easy, medium, hard, or all."
            )
    else:
        cfg_tiers = [str(t).strip().lower() for t in ds_cfg.get("tiers", ["easy", "medium", "hard"])]
        invalid = [t for t in cfg_tiers if t not in ("easy", "medium", "hard")]
        if invalid or not cfg_tiers:
            raise typer.BadParameter(f"Invalid tiers in config: {cfg_tiers}")
        resolved_tiers = cfg_tiers

    out_dir = output if output is not None else Path(cfg.get("output_dir", "outputs")) / "dataset"
    task_types = ds_cfg.get("task_types")
    edit_types = ds_cfg.get("edit_types")

    seeds_label = ", ".join(str(s) for s in resolved_seeds)
    tiers_label = ", ".join(resolved_tiers)
    console.print(
        f"[bold cyan]Generating ValveCheck diagrams[/bold cyan] "
        f"[dim]|[/dim] seeds: [bold]{seeds_label}[/bold] "
        f"[dim]|[/dim] tiers: [bold]{tiers_label}[/bold]"
    )

    total_steps = len(resolved_seeds) * len(resolved_tiers)
    total_diagrams = 0
    total_tasks = 0
    run_t0 = time.perf_counter()

    with Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(bar_width=28),
        MofNCompleteColumn(),
        TextColumn("[dim]· elapsed[/dim]"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task_id = progress.add_task("Preparing...", total=total_steps)

        def _on_progress(event: dict[str, Any]) -> None:
            stage = event.get("stage")
            s_val = event.get("seed")
            t_val = event.get("tier")
            if stage == "diagram_start":
                progress.update(
                    task_id,
                    description=f"seed {s_val} · {t_val}",
                )
            elif stage == "diagram_done":
                fam = event.get("family", "")
                eq = event.get("equipment")
                cr = event.get("crossings")
                progress.advance(task_id, 1)
                progress.console.print(
                    f"  [green]✓[/green] seed [bold]{s_val}[/bold] · {t_val} "
                    f"[cyan]({fam})[/cyan] [dim]— {eq} eq, {cr} crossings[/dim]"
                )

        for s in resolved_seeds:
            seed_t0 = time.perf_counter()
            manifest = generate_dataset(
                tiers=resolved_tiers,
                seed=s,
                diagrams_per_tier=1,
                output_dir=out_dir,
                family=None,
                task_types=task_types,
                edit_types=edit_types,
                allow_overwrite=True,
                progress_callback=_on_progress,
            )
            seed_dt = time.perf_counter() - seed_t0
            total_diagrams += manifest.total_diagrams
            total_tasks += manifest.total_tasks
            progress.console.print(
                f"[green]Seed {s} ready:[/green] {manifest.total_diagrams} diagram(s), "
                f"{manifest.total_tasks} task(s) [dim]({seed_dt:.1f}s)[/dim]"
            )

    total_dt = time.perf_counter() - run_t0
    console.print(
        f"[bold green]Complete:[/bold green] {len(resolved_seeds)} seed(s), "
        f"{total_diagrams} diagram(s), {total_tasks} task(s) in {total_dt:.1f}s"
    )


@app.command()
def validate(
    dataset: Path = typer.Option(Path("outputs/dataset/manifest.json"), "--dataset"),
) -> None:
    """Audit artifact hashes, geometry invariants, and visible SVG agreement."""
    auditor = SVGAuditor()
    report = auditor.run_audit(_resolve_manifest_path(dataset))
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
        manifest_path=_resolve_manifest_path(dataset),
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

    manifest_path = (
        dataset
        if dataset is not None
        else _resolve_manifest_path(out_root / "dataset" / "manifest.json")
    )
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
    resolved_ds = _resolve_manifest_path(dataset) if dataset is not None else None
    manifest_arg = resolved_ds if (resolved_ds is not None and resolved_ds.exists()) else None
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

    resolved_seed = seed if seed is not None else int(cfg.get("seed", 42))
    ds_cfg = cfg.get("dataset", {})
    cfg_tiers = [str(t).strip().lower() for t in ds_cfg.get("tiers", ["easy", "medium", "hard"])]
    generate_dataset(
        tiers=cfg_tiers,
        seed=resolved_seed,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        family=None,
        task_types=ds_cfg.get("task_types"),
        edit_types=ds_cfg.get("edit_types"),
        allow_overwrite=True,
    )
    manifest_path = seed_run_dir(ds_dir, resolved_seed) / "manifest.json"
    validate(dataset=manifest_path)
    export_spotcheck(
        dataset=manifest_path,
        count=15,
        output_dir=val_dir,
        seed=resolved_seed,
    )
    evaluate(
        config=config,
        dataset=manifest_path,
        output=eval_jsonl,
        include_blind_baseline=include_blind_baseline,
        rpm=None,
        dry_run=dry_run,
        max_calls=max_calls,
    )
    if not dry_run:
        report(results=eval_jsonl, output_dir=report_dir, dataset=manifest_path)


if __name__ == "__main__":
    app()
