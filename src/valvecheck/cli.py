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
    """Resolve one or all per-run manifest paths from a file or directory."""
    target = dataset
    if target.is_file():
        return [target]
    if target.is_dir():
        direct = target / "manifest.json"
        if direct.is_file():
            return [direct]
        candidates = sorted(target.glob("pid_*/manifest.json"))
        if candidates:
            return candidates
        bundle_manifests = sorted(target.glob("*.manifest.json"))
        if bundle_manifests:
            return bundle_manifests
        return []
    if target.name == "manifest.json" and target.parent.is_dir():
        return sorted(target.parent.glob("pid_*/manifest.json"))
    return []


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": False})
def generate(
    ctx: typer.Context,
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    seed: Optional[list[int]] = typer.Option(
        None, "--seed", help="One or more integer seeds (defaults to config seed)"
    ),
    tier: Optional[list[str]] = typer.Option(
        None, "--tier", help="Difficulty tier: easy, medium, hard, or all (if repeated, only the last is used)"
    ),
    output: Optional[Path] = typer.Option(
        None, "--output", help="Dataset output directory (defaults to config dataset.output)"
    ),
) -> None:
    """Generate validated graph-first P&ID diagram bundles (one pid_<tier>_<seed> folder per seed)."""
    from valvecheck.generator.pipeline import generate_dataset, resolve_tiers

    cfg = _load_cfg_or_error(config)

    resolved_seeds: list[int] = list(seed or [])
    for tok in ctx.args:
        try:
            resolved_seeds.append(int(tok))
        except ValueError as exc:
            raise typer.BadParameter(f"Unexpected argument or non-integer seed: '{tok}'") from exc
    if not resolved_seeds:
        resolved_seeds = [int(_cfg_require(cfg, "seed"))]

    try:
        if tier is not None:
            _, resolved_tiers = resolve_tiers(tier[-1])
        else:
            raw_tier = _cfg_require(cfg, "dataset", "tier")
            _, resolved_tiers = resolve_tiers(raw_tier)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--tier") from exc

    out_dir = output if output is not None else Path(_cfg_require(cfg, "dataset", "output"))
    task_types = _cfg_require(cfg, "dataset", "task_types")
    edit_types = _cfg_require(cfg, "dataset", "edit_types")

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
    from valvecheck.validation import SVGAuditor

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
        if not isinstance(manifest_data, dict):
            console.print(f"[red]Validation error:[/red] Manifest [bold]{target}[/bold] must be a JSON object.")
            raise typer.Exit(code=1)
        if "diagrams" in manifest_data:
            if not isinstance(manifest_data["diagrams"], list):
                console.print(
                    f"[red]Validation error:[/red] Manifest [bold]{target}[/bold] has non-list 'diagrams' field."
                )
                raise typer.Exit(code=1)
            total_bundles += len(manifest_data["diagrams"])
        else:
            total_bundles += 1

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
        None,
        "--output",
        help="Root directory for per-dataset results folders (defaults to config evaluation.results_dir)",
    ),
    rpm: Optional[int] = typer.Option(
        None, "--rpm", help="Max API requests per minute (defaults to config evaluation.rpm)"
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
    """Run cached multi-VLM evaluation and generate diagnostic reports into results/."""
    from valvecheck.eval import EvalRunner, EvaluationAbortedError, ResponseCache
    from valvecheck.report import ReportGenerator

    cfg = _load_cfg_or_error(config)
    out_root = Path(_cfg_require(cfg, "output_dir"))

    raw_models = _cfg_require(cfg, "evaluation", "models")
    if not isinstance(raw_models, list) or not raw_models:
        raise typer.BadParameter("No models configured under evaluation.models")
    models = []
    for entry in raw_models:
        if not isinstance(entry, dict) or "enabled" not in entry or not isinstance(entry["enabled"], bool):
            raise typer.BadParameter(
                f"Each entry in evaluation.models must be a mapping setting 'enabled: true|false' (got {entry!r})"
            )
        if entry["enabled"]:
            models.append(entry)
    if not models:
        raise typer.BadParameter("No enabled models (enabled: true) found under evaluation.models")

    resolved_rpm = rpm if rpm is not None else int(_cfg_require(cfg, "evaluation", "rpm"))
    include_blind = bool(_cfg_require(cfg, "evaluation", "include-blind-baseline"))
    temperature = float(_cfg_require(cfg, "evaluation", "temperature"))
    max_output_tokens = int(_cfg_require(cfg, "evaluation", "max_output_tokens"))
    resolved_max_calls = (
        max_calls if max_calls is not None else _cfg_optional(cfg, "evaluation", "max_calls")
    )
    resolved_retry = (
        _parse_bool_opt(retry, "--retry")
        if retry is not None
        else bool(_cfg_require(cfg, "evaluation", "retry"))
    )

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

    results_root = (
        output if output is not None else Path(_cfg_require(cfg, "evaluation", "results_dir"))
    )
    db_path = out_root / "database.sqlite"
    runner = EvalRunner(cache=ResponseCache(db_path), rpm=resolved_rpm)
    report_gen = ReportGenerator()

    remaining_calls: int | None = int(resolved_max_calls) if resolved_max_calls is not None else None

    for mp in manifest_paths:
        run_results_dir = results_root / f"{mp.parent.name}_results"
        output_jsonl = run_results_dir / "eval_results.jsonl"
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
            reasoning_chars = 0

            def _on_progress(event: dict[str, Any]) -> None:
                nonlocal prog_task, reasoning_chars
                stage = event.get("stage")
                if stage == "plan_ready":
                    total = int(event["total_planned"])
                    mm = int(event["multimodal"])
                    to = int(event["text_only"])
                    cached_n = int(event["cached"])
                    uncached_n = int(event["uncached"])
                    models_lbl = ", ".join(event.get("models", []))
                    blind_lbl = "enabled" if include_blind else "disabled"
                    retry_lbl = "on (max 4)" if resolved_retry else "off (stop on error)"
                    progress.console.print(
                        f"[bold cyan]Starting ValveCheck evaluation[/bold cyan] "
                        f"[dim]({mp.parent.name}) |[/dim] total tasks: [bold]{total}[/bold] "
                        f"([cyan]{mm} multimodal[/cyan], [magenta]{to} text_only[/magenta]) "
                        f"[dim]|[/dim] cached: [bold]{cached_n}[/bold], uncached: [bold]{uncached_n}[/bold]\n"
                        f"  [dim]models:[/dim] [bold]{models_lbl}[/bold] "
                        f"[dim]| rpm:[/dim] [bold]{resolved_rpm}[/bold] "
                        f"[dim]| blind baseline:[/dim] [bold]{blind_lbl}[/bold] "
                        f"[dim]| retry:[/dim] [bold]{retry_lbl}[/bold]"
                    )
                    prog_task = progress.add_task("Evaluating...", total=max(total, 1))
                elif stage == "item_start" and prog_task is not None:
                    reasoning_chars = 0
                    progress.update(
                        prog_task,
                        description=f"[{event['idx']}/{event['total']}] {event['model_id']} ({event['mode']}) · {event['task_id']}",
                    )
                elif stage == "item_reasoning" and prog_task is not None:
                    reasoning_chars += len(str(event.get("chunk", "")))
                    progress.update(
                        prog_task,
                        description=(
                            f"[{event['idx']}/{event['total']}] {event['model_id']} ({event['mode']}) · "
                            f"{event['task_id']} [dim](thinking: {reasoning_chars} chars)[/dim]"
                        ),
                    )
                elif stage == "item_retry":
                    progress.console.print(
                        f"  [yellow]↻[/yellow] [{event['idx']}/{event['total']}] "
                        f"Retry {event['attempt']}/{event['max_retries']} in {event['delay']:.0f}s "
                        f"for [bold]{event['task_id']}[/bold] ({event['mode']}) — [yellow]{event['error']}[/yellow]"
                    )
                elif stage == "eval_aborted":
                    progress.console.print(
                        f"  [bold red]✗ STOPPED[/bold red] [{event['idx']}/{event['total']}] "
                        f"[bold]{event['title']}[/bold] — {event['message']}"
                    )
                elif stage == "item_done":
                    if prog_task is not None:
                        progress.advance(prog_task, 1)
                    elapsed_s = float(event["latency_ms"]) / 1000.0
                    src_lbl = (
                        "[dim]CACHED[/dim]"
                        if event["source"] == "cached"
                        else f"[cyan]time elapsed {elapsed_s:.2f}s[/cyan]"
                    )
                    score_lbl = f"score={event['primary_score']:.2f}" if event["parse_success"] else "[red]JSON_ERR[/red]"
                    fr = str(event.get("finish_reason") or "").lower()
                    trunc_lbl = " · [yellow]truncated[/yellow]" if fr in ("length", "max_tokens") else ""
                    progress.console.print(
                        f"  [green]✓[/green] [{event['idx']}/{event['total']}] "
                        f"[bold]{event['task_id']}[/bold] ({event['mode']}) · {src_lbl} · {score_lbl}{trunc_lbl}"
                    )
                elif stage == "pairing_start":
                    progress.console.print(
                        f"[dim]Step 2/3:[/dim] Pairing counterfactual tasks & classifying errors ({event['total_results']} result(s))..."
                    )
                elif stage == "writing_output":
                    progress.console.print(
                        f"[dim]Step 3/3:[/dim] Writing {event['total_written']} result(s) to [bold]{event['output_jsonl']}[/bold]..."
                    )

            try:
                results = runner.run(
                    manifest_path=mp,
                    output_jsonl=output_jsonl,
                    models=models,
                    include_blind_baseline=include_blind,
                    max_calls=remaining_calls,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    retry=resolved_retry,
                    progress_callback=_on_progress,
                )
            except EvaluationAbortedError as exc:
                console.print(
                    f"[bold red]Evaluation stopped ({exc.code}):[/bold red] {exc.title}\n"
                    f"  [red]{exc.detail}[/red]\n"
                    f"  [yellow]Next step:[/yellow] {exc.user_action}\n"
                    f"  [dim]Raw error: {exc.raw_error}[/dim]"
                )
                raise typer.Exit(code=1) from exc

        dt = time.perf_counter() - t0
        run_summary = getattr(runner, "last_run_summary", {})
        skipped = run_summary.get("skipped", 0)
        planned = run_summary.get("total_planned", len(results))
        if remaining_calls is not None:
            remaining_calls = max(0, remaining_calls - int(run_summary.get("live_calls", 0)))
        console.print(
            f"[bold green]Evaluation complete:[/bold green] {len(results)}/{planned} completed, "
            f"{skipped} skipped in {dt:.1f}s -> [bold]{output_jsonl}[/bold]"
        )

        report_path, gallery_path = report_gen.generate(
            results_jsonl=output_jsonl,
            output_dir=run_results_dir,
            manifest_path=mp,
        )
        task_gallery_path = getattr(report_gen, "last_task_gallery_path", run_results_dir / "task_gallery.md")
        console.print(
            f"[green]Generated report[/green]: {report_path}, {gallery_path}, and {task_gallery_path}"
        )


@app.command("run-all")
def run_all(
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    seed: Optional[int] = typer.Option(None, "--seed", help="Integer seed (defaults to config seed)"),
    tier: Optional[list[str]] = typer.Option(
        None, "--tier", help="Difficulty tier: easy, medium, hard, or all (if repeated, only the last is used)"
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
    """Run end-to-end pipeline: generate -> validate -> evaluate (with reports)."""
    from valvecheck.generator.pipeline import dataset_run_dir, generate_dataset, resolve_tiers

    cfg = _load_cfg_or_error(config)
    ds_dir = Path(_cfg_require(cfg, "dataset", "output"))
    results_dir = Path(_cfg_require(cfg, "evaluation", "results_dir"))

    resolved_seed = seed if seed is not None else int(_cfg_require(cfg, "seed"))
    try:
        if tier is not None:
            tier_label, cfg_tiers = resolve_tiers(tier[-1])
        else:
            tier_label, cfg_tiers = resolve_tiers(_cfg_require(cfg, "dataset", "tier"))
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--tier") from exc
    task_types = _cfg_require(cfg, "dataset", "task_types")
    edit_types = _cfg_require(cfg, "dataset", "edit_types")

    generate_dataset(
        tiers=cfg_tiers,
        seed=resolved_seed,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        family=None,
        task_types=task_types,
        edit_types=edit_types,
        allow_overwrite=True,
    )
    manifest_path = dataset_run_dir(ds_dir, tier_label, resolved_seed) / "manifest.json"
    validate(config=config, dataset=manifest_path)
    evaluate(
        config=config,
        dataset=manifest_path,
        output=results_dir,
        rpm=None,
        max_calls=max_calls,
        retry=retry,
    )


@app.command()
def viewer(
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH, "--config", help="Path to YAML benchmark config"
    ),
    diagrams: Optional[Path] = typer.Option(
        None, "--diagrams", help="Diagrams root directory (defaults to config dataset.output)"
    ),
    results: Optional[Path] = typer.Option(
        None, "--results", help="Evaluation results directory (defaults to config evaluation.results_dir)"
    ),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host address"),
    port: int = typer.Option(8765, "--port", help="Bind port"),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open the browser automatically"),
) -> None:
    """Launch the ValveCheck Web UI (Generate, Validate, Evaluate, and Viewer)."""
    import webbrowser

    from valvecheck.viewer import serve_viewer

    if diagrams is not None and results is not None:
        diagrams_dir = diagrams
        results_dir = results
        db_path = diagrams_dir.parent / "database.sqlite"
    else:
        cfg = _load_cfg_or_error(config)
        diagrams_dir = diagrams if diagrams is not None else Path(_cfg_require(cfg, "dataset", "output"))
        results_dir = results if results is not None else Path(_cfg_require(cfg, "evaluation", "results_dir"))
        db_path = Path(_cfg_require(cfg, "output_dir")) / "database.sqlite"

    url = f"http://{host}:{port}"

    console.print(
        f"[bold cyan]ValveCheck Web UI[/bold cyan] "
        f"[dim]|[/dim] [link={url}]{url}[/link]\n"
        f"  [dim]diagrams:[/dim] {diagrams_dir}  [dim]|  results:[/dim] {results_dir}\n"
        f"  [dim]Press Ctrl+C to stop.[/dim]"
    )
    if not no_open:
        webbrowser.open(url)
    try:
        serve_viewer(
            diagrams_dir=diagrams_dir,
            results_dir=results_dir,
            host=host,
            port=port,
            database_path=db_path,
        )
    except KeyboardInterrupt:
        console.print("\n[dim]Viewer stopped.[/dim]")


if __name__ == "__main__":
    app()
