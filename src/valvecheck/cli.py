from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

import typer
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

from valvecheck.config import (
    DEFAULT_CONFIG_PATH,
    ConfigError,
    get_config_optional,
    load_config,
    require_config,
)
from valvecheck.eval import EvalRunner, ResponseCache
from valvecheck.generator.pipeline import generate_dataset, seed_run_dir
from valvecheck.report import ReportGenerator
from valvecheck.validation import SpotCheckExporter, SVGAuditor


def _load_cfg_or_error(config: Path) -> dict[str, Any]:
    try:
        return load_config(config)
    except ConfigError as exc:
        raise typer.BadParameter(str(exc), param_hint="--config") from exc


def _cfg_require(cfg: dict[str, Any], *keys: str) -> Any:
    try:
        return require_config(cfg, *keys)
    except ConfigError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _cfg_optional(cfg: dict[str, Any], *keys: str) -> Any:
    try:
        return get_config_optional(cfg, *keys)
    except ConfigError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _parse_bool_opt(raw: str, flag_name: str) -> bool:
    norm = raw.strip().lower()
    if norm == "true":
        return True
    if norm == "false":
        return False
    raise typer.BadParameter(
        f"Invalid boolean value '{raw}' for {flag_name}. Use 'true' or 'false'.",
        param_hint=flag_name,
    )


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
    metavar = getattr(param, "metavar", None)
    if metavar:
        return f"{opts} <{metavar}>"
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


def _resolve_manifest_paths(dataset: Path) -> list[Path]:
    """Resolve one or all per-seed manifest paths from a file or directory."""
    target = dataset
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
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    seed: Optional[list[int]] = typer.Option(
        None, "--seed", help="One or more integer seeds (defaults to config seed)"
    ),
    tier: Optional[str] = typer.Option(
        None, "--tier", help="Difficulty tier: easy, medium, hard, or all (defaults to config dataset.tiers)"
    ),
    output: Optional[Path] = typer.Option(
        None, "--output", help="Dataset output directory (defaults to config dataset.output)"
    ),
) -> None:
    """Generate validated graph-first P&ID diagram bundles (one diagram_<seed> folder per seed)."""
    cfg = _load_cfg_or_error(config)

    resolved_seeds: list[int] = list(seed or [])
    for tok in ctx.args:
        try:
            resolved_seeds.append(int(tok))
        except ValueError as exc:
            raise typer.BadParameter(f"Unexpected argument or non-integer seed: '{tok}'") from exc
    if not resolved_seeds:
        resolved_seeds = [int(_cfg_require(cfg, "seed"))]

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
        raw_tiers = _cfg_require(cfg, "dataset", "tiers")
        cfg_tiers = [str(t).strip().lower() for t in raw_tiers]
        invalid = [t for t in cfg_tiers if t not in ("easy", "medium", "hard")]
        if invalid or not cfg_tiers:
            raise typer.BadParameter(f"Invalid tiers in config: {cfg_tiers}")
        resolved_tiers = cfg_tiers

    out_dir = output if output is not None else Path(_cfg_require(cfg, "dataset", "output"))
    task_types = _cfg_require(cfg, "dataset", "task_types")
    edit_types = _cfg_require(cfg, "dataset", "edit_types")
    long_side_px = int(_cfg_require(cfg, "renderer", "long_side_px"))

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
                long_side_px=long_side_px,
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
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    dataset: Optional[Path] = typer.Option(
        None,
        "--dataset",
        help="Path to manifest.json or dataset directory (defaults to config validate.dataset)",
    ),
) -> None:
    """Audit artifact hashes, geometry invariants, and visible SVG agreement."""
    cfg = _load_cfg_or_error(config)
    resolved_dataset = dataset if dataset is not None else Path(_cfg_require(cfg, "validate", "dataset"))
    targets = _resolve_manifest_paths(resolved_dataset)
    if not targets:
        console.print(
            f"[red]Validation error:[/red] No manifest found under [bold]{resolved_dataset}[/bold]. "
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
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    dataset: Optional[Path] = typer.Option(
        None,
        "--dataset",
        help="Path to dataset manifest.json (defaults to config export_spotcheck.dataset)",
    ),
    count: Optional[int] = typer.Option(
        None, "--count", help="Number of diagrams to sample (defaults to config export_spotcheck.count)"
    ),
    output_dir: Optional[Path] = typer.Option(
        None,
        "--output-dir",
        help="Output directory for spot_check.csv and spot_check.html (defaults to config export_spotcheck.output_dir)",
    ),
    seed: Optional[int] = typer.Option(
        None, "--seed", help="Random seed for stratified sampling (defaults to config export_spotcheck.seed)"
    ),
) -> None:
    """Export stratified diagrams to CSV and HTML for human spot-check review."""
    cfg = _load_cfg_or_error(config)
    resolved_dataset = (
        dataset if dataset is not None else Path(_cfg_require(cfg, "export_spotcheck", "dataset"))
    )
    resolved_count = (
        count if count is not None else int(_cfg_require(cfg, "export_spotcheck", "count"))
    )
    resolved_out_dir = (
        output_dir
        if output_dir is not None
        else Path(_cfg_require(cfg, "export_spotcheck", "output_dir"))
    )
    resolved_seed = (
        seed if seed is not None else int(_cfg_require(cfg, "export_spotcheck", "seed"))
    )

    exporter = SpotCheckExporter()
    csv_path, html_path = exporter.export(
        manifest_path=_resolve_manifest_path(resolved_dataset),
        output_csv=resolved_out_dir / "spot_check.csv",
        output_html=resolved_out_dir / "spot_check.html",
        count=resolved_count,
        seed=resolved_seed,
    )
    console.print(f"[green]Exported spot-check[/green]: {csv_path} and {html_path}")


@app.command()
def evaluate(
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    dataset: Optional[Path] = typer.Option(
        None,
        "--dataset",
        help="Path to manifest.json or dataset directory (defaults to config evaluation.dataset)",
    ),
    output: Optional[Path] = typer.Option(
        None, "--output", help="Path to eval_results.jsonl (defaults to config evaluation.output)"
    ),
    rpm: Optional[int] = typer.Option(
        None, "--rpm", help="Max API requests per minute (defaults to config evaluation.rpm)"
    ),
    dry_run: Optional[bool] = typer.Option(
        None, "--dry-run", help="Plan evaluation and report cache hits without making API calls"
    ),
    max_calls: Optional[int] = typer.Option(
        None, "--max-calls", help="Maximum number of uncached API calls (defaults to config evaluation.max_calls)"
    ),
    retry: Optional[str] = typer.Option(
        None,
        "--retry",
        metavar="true|false",
        help="Retry failed requests up to 4 times ('true' or 'false'; defaults to config evaluation.retry)",
    ),
) -> None:
    """Run cached multi-VLM evaluation (and optional text-only blind baseline) on a dataset."""
    cfg = _load_cfg_or_error(config)
    out_root = Path(_cfg_require(cfg, "output_dir"))

    resolved_dataset = (
        dataset if dataset is not None else Path(_cfg_require(cfg, "evaluation", "dataset"))
    )
    manifest_paths = _resolve_manifest_paths(resolved_dataset)
    if not manifest_paths:
        console.print(
            f"[red]Evaluation error:[/red] No manifest found under [bold]{resolved_dataset}[/bold]. "
            "Run [cyan]valvecheck generate[/cyan] first or pass [cyan]--dataset <path>[/cyan]."
        )
        raise typer.Exit(code=1)
    output_jsonl = (
        output if output is not None else Path(_cfg_require(cfg, "evaluation", "output"))
    )
    cache_path = out_root / "eval" / "cache.sqlite"

    models = _cfg_require(cfg, "evaluation", "models")
    if not models:
        raise typer.BadParameter("No models configured under evaluation.models")

    resolved_rpm = rpm if rpm is not None else int(_cfg_require(cfg, "evaluation", "rpm"))
    include_blind = bool(_cfg_require(cfg, "evaluation", "include-blind-baseline"))
    temperature = float(_cfg_require(cfg, "evaluation", "temperature"))
    max_output_tokens = int(_cfg_require(cfg, "evaluation", "max_output_tokens"))
    resolved_dry_run = (
        dry_run if dry_run is not None else bool(_cfg_require(cfg, "evaluation", "dry_run"))
    )
    resolved_max_calls = (
        max_calls if max_calls is not None else _cfg_optional(cfg, "evaluation", "max_calls")
    )
    resolved_retry = (
        _parse_bool_opt(retry, "--retry")
        if retry is not None
        else bool(_cfg_require(cfg, "evaluation", "retry"))
    )

    runner = EvalRunner(cache=ResponseCache(cache_path), rpm=resolved_rpm)
    t0 = time.perf_counter()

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
        prog_task: Any = None

        def _on_progress(event: dict[str, Any]) -> None:
            nonlocal prog_task
            stage = event.get("stage")
            if stage == "plan_ready":
                total = int(event["total_planned"])
                mm = int(event["multimodal"])
                to = int(event["text_only"])
                cached_n = int(event["cached"])
                uncached_n = int(event["uncached"])
                models_lbl = ", ".join(event.get("models", []))
                blind_lbl = "enabled" if include_blind else "disabled"
                retry_lbl = "on (max 4)" if resolved_retry else "off (skip on error)"
                progress.console.print(
                    f"[bold cyan]Starting ValveCheck evaluation[/bold cyan] "
                    f"[dim]|[/dim] total tasks: [bold]{total}[/bold] "
                    f"([cyan]{mm} multimodal[/cyan], [magenta]{to} text_only[/magenta]) "
                    f"[dim]|[/dim] cached: [bold]{cached_n}[/bold], uncached: [bold]{uncached_n}[/bold]\n"
                    f"  [dim]models:[/dim] [bold]{models_lbl}[/bold] "
                    f"[dim]| rpm:[/dim] [bold]{resolved_rpm}[/bold] "
                    f"[dim]| blind baseline:[/dim] [bold]{blind_lbl}[/bold] "
                    f"[dim]| retry:[/dim] [bold]{retry_lbl}[/bold]"
                )
                prog_task = progress.add_task("Evaluating...", total=max(total, 1))
            elif stage == "item_start" and prog_task is not None:
                progress.update(
                    prog_task,
                    description=f"[{event['idx']}/{event['total']}] {event['model_id']} ({event['mode']}) · {event['task_id']}",
                )
            elif stage == "item_retry":
                progress.console.print(
                    f"  [yellow]↻[/yellow] [{event['idx']}/{event['total']}] "
                    f"Retry {event['attempt']}/{event['max_retries']} in {event['delay']:.0f}s "
                    f"for [bold]{event['task_id']}[/bold] ({event['mode']}) — [yellow]{event['error']}[/yellow]"
                )
            elif stage == "item_skipped":
                if prog_task is not None:
                    progress.advance(prog_task, 1)
                progress.console.print(
                    f"  [red]✗[/red] [{event['idx']}/{event['total']}] "
                    f"Skipped [bold]{event['task_id']}[/bold] ({event['model_id']} · {event['mode']}) "
                    f"— [red]{event['error']}[/red]"
                )
            elif stage == "item_done":
                if prog_task is not None:
                    progress.advance(prog_task, 1)
                src_lbl = (
                    "[dim]CACHED[/dim]"
                    if event["source"] == "cached"
                    else f"[cyan]LIVE ({event['latency_ms']}ms)[/cyan]"
                )
                score_lbl = f"score={event['primary_score']:.2f}" if event["parse_success"] else "[red]JSON_ERR[/red]"
                progress.console.print(
                    f"  [green]✓[/green] [{event['idx']}/{event['total']}] "
                    f"[bold]{event['task_id']}[/bold] ({event['mode']}) · {src_lbl} · {score_lbl}"
                )
            elif stage == "pairing_start":
                progress.console.print(
                    f"[dim]Step 2/3:[/dim] Pairing counterfactual tasks & classifying errors ({event['total_results']} result(s))..."
                )
            elif stage == "writing_output":
                progress.console.print(
                    f"[dim]Step 3/3:[/dim] Writing {event['total_written']} result(s) to [bold]{event['output_jsonl']}[/bold]..."
                )

        results = runner.run(
            manifest_path=manifest_paths,
            output_jsonl=output_jsonl,
            models=models,
            include_blind_baseline=include_blind,
            dry_run=resolved_dry_run,
            max_calls=resolved_max_calls,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            retry=resolved_retry,
            progress_callback=_on_progress,
        )

    if resolved_dry_run:
        summary = getattr(runner, "last_dry_run_summary", {})
        console.print(
            f"[cyan]Dry run[/cyan]: planned={summary.get('total_planned', 0)} "
            f"(multimodal={summary.get('multimodal', 0)}, text_only={summary.get('text_only', 0)}) "
            f"cached={summary.get('cached', 0)} uncached_api_calls={summary.get('uncached_api_calls', 0)}"
        )
        return

    dt = time.perf_counter() - t0
    run_summary = getattr(runner, "last_run_summary", {})
    skipped = run_summary.get("skipped", 0)
    planned = run_summary.get("total_planned", len(results))
    console.print(
        f"[bold green]Evaluation complete:[/bold green] {len(results)}/{planned} completed, "
        f"{skipped} skipped in {dt:.1f}s -> [bold]{output_jsonl}[/bold]"
    )


@app.command()
def report(
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    results: Optional[Path] = typer.Option(
        None, "--results", help="Path to eval_results.jsonl (defaults to config report.results)"
    ),
    output_dir: Optional[Path] = typer.Option(
        None,
        "--output-dir",
        help="Output directory for report markdown and charts (defaults to config report.output_dir)",
    ),
    dataset: Optional[Path] = typer.Option(
        None,
        "--dataset",
        help="Optional dataset manifest.json for extra metadata (defaults to config report.dataset)",
    ),
) -> None:
    """Build diagnostic_report.md, failure_gallery.md, and charts from eval_results.jsonl."""
    cfg = _load_cfg_or_error(config)
    resolved_results = (
        results if results is not None else Path(_cfg_require(cfg, "report", "results"))
    )
    resolved_out_dir = (
        output_dir if output_dir is not None else Path(_cfg_require(cfg, "report", "output_dir"))
    )
    cfg_dataset = _cfg_optional(cfg, "report", "dataset")
    dataset_raw = dataset if dataset is not None else (Path(cfg_dataset) if cfg_dataset else None)

    gen = ReportGenerator()
    resolved_ds = _resolve_manifest_path(dataset_raw) if dataset_raw is not None else None
    manifest_arg = resolved_ds if (resolved_ds is not None and resolved_ds.exists()) else None
    report_path, gallery_path = gen.generate(
        results_jsonl=resolved_results,
        output_dir=resolved_out_dir,
        manifest_path=manifest_arg,
    )
    console.print(f"[green]Generated report[/green]: {report_path} and {gallery_path}")


@app.command("run-all")
def run_all(
    config: Path = typer.Option(
        Path("configs/smoke_test.yaml"), "--config", help="Path to YAML benchmark config"
    ),
    seed: Optional[int] = typer.Option(None, "--seed", help="Integer seed (defaults to config seed)"),
    dry_run: Optional[bool] = typer.Option(
        None, "--dry-run", help="Plan evaluation without making API calls (skips report)"
    ),
    max_calls: Optional[int] = typer.Option(
        None, "--max-calls", help="Maximum number of uncached API calls (defaults to config evaluation.max_calls)"
    ),
    retry: Optional[str] = typer.Option(
        None,
        "--retry",
        metavar="true|false",
        help="Retry failed requests up to 4 times ('true' or 'false'; defaults to config evaluation.retry)",
    ),
) -> None:
    """Run end-to-end pipeline: generate -> validate -> export-spotcheck -> evaluate -> report."""
    cfg = _load_cfg_or_error(config)
    ds_dir = Path(_cfg_require(cfg, "dataset", "output"))
    val_dir = Path(_cfg_require(cfg, "export_spotcheck", "output_dir"))
    eval_jsonl = Path(_cfg_require(cfg, "evaluation", "output"))
    report_dir = Path(_cfg_require(cfg, "report", "output_dir"))

    resolved_seed = seed if seed is not None else int(_cfg_require(cfg, "seed"))
    cfg_tiers = [str(t).strip().lower() for t in _cfg_require(cfg, "dataset", "tiers")]
    task_types = _cfg_require(cfg, "dataset", "task_types")
    edit_types = _cfg_require(cfg, "dataset", "edit_types")
    long_side_px = int(_cfg_require(cfg, "renderer", "long_side_px"))
    spotcheck_count = int(_cfg_require(cfg, "export_spotcheck", "count"))
    resolved_dry_run = (
        dry_run if dry_run is not None else bool(_cfg_require(cfg, "evaluation", "dry_run"))
    )

    generate_dataset(
        tiers=cfg_tiers,
        seed=resolved_seed,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        family=None,
        task_types=task_types,
        edit_types=edit_types,
        allow_overwrite=True,
        long_side_px=long_side_px,
    )
    manifest_path = seed_run_dir(ds_dir, resolved_seed) / "manifest.json"
    validate(config=config, dataset=manifest_path)
    export_spotcheck(
        config=config,
        dataset=manifest_path,
        count=spotcheck_count,
        output_dir=val_dir,
        seed=resolved_seed,
    )
    evaluate(
        config=config,
        dataset=manifest_path,
        output=eval_jsonl,
        rpm=None,
        dry_run=resolved_dry_run,
        max_calls=max_calls,
        retry=retry,
    )
    if not resolved_dry_run:
        report(config=config, results=eval_jsonl, output_dir=report_dir, dataset=manifest_path)


if __name__ == "__main__":
    app()
