from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

import typer
import yaml
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table
from typer.core import TyperGroup

from valvecheck.eval import EvalRunner, ResponseCache
from valvecheck.generator.pipeline import generate_dataset, seed_run_dir
from valvecheck.report import ReportGenerator
from valvecheck.validation import SpotCheckExporter, SVGAuditor


def _format_param_signature(param: Any, ctx: Any) -> str:
    """Format a Typer parameter into a compact CLI signature."""
    if getattr(param, "param_type_name", None) == "argument":
        name = str(getattr(param, "human_readable_name", param.name)).upper()
        return name if getattr(param, "required", False) else f"[{name}]"
    opts = "/".join(getattr(param, "opts", []))
    secondary_opts = getattr(param, "secondary_opts", [])
    if getattr(param, "is_flag", False):
        if secondary_opts:
            return f"{opts} / {'/'.join(secondary_opts)}"
        return opts
    type_label = param.display_type(ctx) if hasattr(param, "display_type") else "<value>"
    return f"{opts} {type_label}"


class ValveCheckGroup(TyperGroup):
    """Custom TyperGroup that also lists each command's options/args in --help."""

    def format_help(self, ctx: Any, formatter: Any) -> None:
        super().format_help(ctx, formatter)
        rows: list[tuple[str, str]] = []
        for subcommand in self.list_commands(ctx):
            cmd = self.get_command(ctx, subcommand)
            if cmd is None or cmd.hidden:
                continue
            parts = [
                _format_param_signature(p, ctx)
                for p in cmd.params
                if p.name != "help"
            ]
            if getattr(cmd, "allow_extra_args", False) or cmd.context_settings.get(
                "allow_extra_args", False
            ):
                parts.append("[SEEDS...]")
            rows.append((subcommand, "  ".join(parts) if parts else "(no options)"))

        if not rows:
            return

        if self.rich_markup_mode is not None:
            try:
                from typer import rich_utils

                rich_console = rich_utils._get_rich_console()
                table = Table(show_header=False, box=None, padding=(0, 1), expand=True)
                table.add_column(style="bold cyan", no_wrap=True)
                table.add_column(style="yellow")
                for cmd_name, sig in rows:
                    table.add_row(cmd_name, sig)
                rich_console.print(
                    Panel(
                        table,
                        title="Command Arguments & Options",
                        title_align="left",
                        border_style="dim",
                        box=box.ROUNDED,
                    )
                )
                return
            except Exception:
                pass

        with formatter.section("Command Arguments & Options"):
            formatter.write_dl(rows)


app = typer.Typer(
    name="valvecheck",
    cls=ValveCheckGroup,
    help="Deterministic P&ID Visual Task Factory and VLM Evaluation Harness.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


def _resolve_manifest_paths(dataset: Optional[Path]) -> list[Path]:
    """Resolve one or all per-seed manifest paths from a file, directory, or default dataset root."""
    target = dataset if dataset is not None else Path("outputs/dataset")
    if target.is_file():
        return [target]
    if target.is_dir():
        direct = target / "manifest.json"
        if direct.is_file():
            return [direct]
        candidates = sorted(target.glob("diagram_*/manifest.json"))
        if candidates:
            return candidates
        bundle_manifests = sorted(target.glob("*.manifest.json"))
        if bundle_manifests:
            return bundle_manifests
        return []
    if target.name == "manifest.json" and target.parent.is_dir():
        return sorted(target.parent.glob("diagram_*/manifest.json"))
    return []
    """Resolve explicit manifest path, directory, or fall back to the latest per-seed manifest."""
def _resolve_manifest_path(dataset: Path) -> Path:
    """Resolve explicit manifest path, directory, or fall back to the latest per-seed manifest."""
    if dataset.is_file():
        return dataset
    if dataset.is_dir():
        direct = dataset / "manifest.json"
        if direct.is_file():
            return direct
        candidates = sorted(
            dataset.glob("diagram_*/manifest.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return candidates[0]
        bundle_manifests = sorted(dataset.glob("*.manifest.json"))
        if bundle_manifests:
            return bundle_manifests[0]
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
    config: Path = typer.Option(
        Path("configs/default_benchmark.yaml"), "--config", help="Path to YAML benchmark config"
    ),
    seed: Optional[list[int]] = typer.Option(
        None, "--seed", help="One or more integer seeds (e.g. --seed 42 43 44)"
    ),
    tier: Optional[str] = typer.Option(
        None, "--tier", help="Difficulty tier: easy, medium, hard, or all"
    ),
    output: Optional[Path] = typer.Option(
        None, "--output", help="Dataset output directory (default: <output_dir>/dataset)"
    ),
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
    dataset: Optional[Path] = typer.Option(
        None,
        "--dataset",
        show_default="all outputs/dataset/diagram_*/manifest.json",
        help="Path to manifest.json or dataset directory (defaults to all outputs/dataset/diagram_*/manifest.json)",
    ),
) -> None:
    """Audit artifact hashes, geometry invariants, and visible SVG agreement."""
    targets = _resolve_manifest_paths(dataset)
    if not targets:
        hint = str(dataset) if dataset is not None else "outputs/dataset"
        console.print(
            f"[red]Validation error:[/red] No manifest found under [bold]{hint}[/bold]. "
            "Run [cyan]valvecheck generate[/cyan] first or pass [cyan]--dataset <path>[/cyan]."
        )
        raise typer.Exit(code=1)

    total_bundles = 0
    for target in targets:
        try:
            manifest_data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            console.print(f"[red]Validation error:[/red] Failed to parse manifest [bold]{target}[/bold]: {exc}")
            raise typer.Exit(code=1) from exc
        total_bundles += len(manifest_data["diagrams"]) if "diagrams" in manifest_data else 1

    if total_bundles == 0:
        console.print("[yellow]Validation error:[/yellow] Manifest contains 0 diagrams.")
        raise typer.Exit(code=1)

    console.print(
        f"[bold cyan]Validating ValveCheck diagrams[/bold cyan] "
        f"[dim]|[/dim] {len(targets)} manifest(s), {total_bundles} bundle(s)"
    )

    t0 = time.perf_counter()
    auditor = SVGAuditor()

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
        task_id = progress.add_task("Validating...", total=total_bundles)

        def _on_progress(event: dict[str, Any]) -> None:
            stage = event.get("stage")
            did = event.get("diagram_id", "")
            if stage == "bundle_start":
                progress.update(task_id, description=did)
            elif stage == "bundle_done":
                progress.advance(task_id, 1)
                tier_val = str(event.get("tier") or "").lower()
                fam_val = event.get("family") or ""
                tier_label = f" · {tier_val}" if tier_val else ""
                fam_label = f" [cyan]({fam_val})[/cyan]" if fam_val else ""
                if event.get("passed"):
                    progress.console.print(
                        f"  [green]✓[/green] [bold]{did}[/bold]{tier_label}{fam_label}"
                    )
                else:
                    n_issues = len(event.get("issues", []))
                    progress.console.print(
                        f"  [red]✗[/red] [bold]{did}[/bold]{tier_label}{fam_label} "
                        f"[red]— {n_issues} issue(s)[/red]"
                    )

        report = auditor.run_audit_many(targets, progress_callback=_on_progress)

    dt = time.perf_counter() - t0
    if report.failed > 0:
        for issue in report.issues:
            console.print(f"[red]FAIL[/red] {issue.diagram_id} \\[{issue.check_name}]: {issue.message}")
        console.print(
            f"[bold red]Validation failed[/bold red]: {report.failed}/{report.total_checked} failed, "
            f"{report.passed} passed ({dt:.1f}s)"
        )
        raise typer.Exit(code=1)
    console.print(
        f"[bold green]Validation passed[/bold green]: {report.passed}/{report.total_checked} "
        f"bundle(s) verified ({dt:.1f}s)"
    )


@app.command("export-spotcheck")
def export_spotcheck(
    dataset: Path = typer.Option(
        Path("outputs/dataset/manifest.json"),
        "--dataset",
        help="Path to dataset manifest.json",
    ),
    count: int = typer.Option(15, "--count", help="Number of diagrams to sample for spot-check"),
    output_dir: Path = typer.Option(
        Path("outputs/validation"),
        "--output-dir",
        help="Output directory for spot_check.csv and spot_check.html",
    ),
    seed: int = typer.Option(42, "--seed", help="Random seed for stratified sampling"),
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
    config: Path = typer.Option(
        Path("configs/default_benchmark.yaml"), "--config", help="Path to YAML benchmark config"
    ),
    dataset: Optional[Path] = typer.Option(None, "--dataset", help="Path to dataset manifest.json"),
    output: Optional[Path] = typer.Option(None, "--output", help="Path to eval_results.jsonl"),
    include_blind_baseline: bool = typer.Option(
        False,
        "--include-blind-baseline",
        help="Also run text-only blind baseline without diagram images",
    ),
    rpm: Optional[int] = typer.Option(None, "--rpm", help="Max API requests per minute (overrides config)"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Plan evaluation and report cache hits without making API calls"
    ),
    max_calls: Optional[int] = typer.Option(
        None, "--max-calls", help="Maximum number of uncached API calls to execute"
    ),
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
    results: Path = typer.Option(
        Path("outputs/eval/eval_results.jsonl"), "--results", help="Path to eval_results.jsonl"
    ),
    output_dir: Path = typer.Option(
        Path("outputs/report"),
        "--output-dir",
        help="Output directory for report markdown and charts",
    ),
    dataset: Optional[Path] = typer.Option(
        Path("outputs/dataset/manifest.json"),
        "--dataset",
        help="Optional dataset manifest.json for extra metadata",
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
    config: Path = typer.Option(
        Path("configs/smoke_test.yaml"), "--config", help="Path to YAML benchmark config"
    ),
    seed: Optional[int] = typer.Option(None, "--seed", help="Integer seed (overrides config)"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Plan evaluation without making API calls (skips report)"
    ),
    max_calls: Optional[int] = typer.Option(
        None, "--max-calls", help="Maximum number of uncached API calls"
    ),
    include_blind_baseline: bool = typer.Option(
        True,
        "--include-blind-baseline/--no-blind-baseline",
        help="Include or skip text-only blind baseline",
    ),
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
