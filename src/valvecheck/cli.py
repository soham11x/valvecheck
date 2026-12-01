from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

app = typer.Typer(name="valvecheck", no_args_is_help=True)
console = Console()


@app.command()
def generate(
    config: Path = typer.Option(Path("configs/default_benchmark.yaml"), "--config"),
    seed: Optional[int] = typer.Option(None, "--seed"),
) -> None:
    console.print(f"generate: config={config} seed={seed}")
    raise NotImplementedError("generate pipeline not yet implemented")


@app.command()
def validate(
    dataset: Path = typer.Option(Path("outputs/dataset/manifest.json"), "--dataset"),
) -> None:
    console.print(f"validate: dataset={dataset}")
    raise NotImplementedError("validate pipeline not yet implemented")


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
