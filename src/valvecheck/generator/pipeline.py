"""Deterministic retry orchestration and dataset generation for ValveCheck P&IDs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from valvecheck.generator.compose import BUILDERS, FAMILIES_BY_TIER, TIER_BUDGETS, compose
from valvecheck.generator.motifs import EQUIPMENT
from valvecheck.generator.task_builder import TaskBuilder
from valvecheck.renderer.layout import LayoutValidationError, layout
from valvecheck.schemas import (
    DatasetManifest,
    DiagramBundleRef,
    DifficultyTier,
    TaskRecord,
    TaskType,
)

DEFAULT_DIAGRAMS_DIR = Path("outputs/dataset/diagrams")

RETRY_ATTEMPTS = [
    dict(col_pitch=104.0, lane_pitch=108.0, font_size=22.5),
    dict(col_pitch=108.0, lane_pitch=114.0, font_size=23.0),
    dict(col_pitch=112.0, lane_pitch=120.0, font_size=23.5),
    dict(col_pitch=116.0, lane_pitch=126.0, font_size=24.0),
]


def validate_cli_family(tiers: list[str], family: str | None) -> None:
    if family is None:
        return
    if family not in BUILDERS:
        raise ValueError(f"Unknown family '{family}'. Supported families: {sorted(BUILDERS)}")
    incompatible = [t for t in tiers if family not in FAMILIES_BY_TIER[t.lower()]]
    if incompatible:
        raise ValueError(
            f"Family '{family}' is incompatible with tier(s) {incompatible}. "
            f"Supported mapping: {FAMILIES_BY_TIER}"
        )


def generate_one(
    tier: str,
    seed: int,
    out_dir: Path,
    family: str | None = None,
    allow_overwrite: bool = True,
) -> dict[str, Any]:
    """Generate, validate, route, audit, and publish one diagram with bounded deterministic retries."""
    from valvecheck.dexpi.semantic import (
        bind_and_validate_motif_interfaces,
        construct,
        project,
        validated_snapshot,
    )
    from valvecheck.renderer.render import publish

    tier_norm = tier.lower()
    validate_cli_family([tier_norm], family)

    families = FAMILIES_BY_TIER[tier_norm]
    spec0 = compose(tier_norm, seed, family=family)
    # Preserve explicitly requested family on retries; only rotate when family is None.
    ordered_families = (
        [spec0.family]
        if family is not None
        else [spec0.family] + [f for f in families if f != spec0.family]
    )

    retry_history: list[dict[str, Any]] = []
    budget = TIER_BUDGETS[tier_norm]

    for fam_idx, fam in enumerate(ordered_families):
        spec = spec0 if fam_idx == 0 else compose(tier_norm, seed, family=fam)
        model, positions, routes, instances, comp_meta = construct(spec, tier_norm, seed)
        restored, snapshot, val_report = validated_snapshot(model)
        nodes, edges = project(restored)
        instances = bind_and_validate_motif_interfaces(instances, nodes, edges, routes)

        for att_idx, cfg in enumerate(RETRY_ATTEMPTS):
            stage = "layout"
            try:
                graph = layout(
                    {k: dict(v) for k, v in nodes.items()},
                    [dict(e) for e in edges],
                    positions,
                    routes,
                    instances,
                    comp_meta,
                    col_pitch=cfg["col_pitch"],
                    lane_pitch=cfg["lane_pitch"],
                    font_size=cfg["font_size"],
                )
                stage = "tier_budget"
                eq_count = sum(n["type"] in EQUIPMENT for n in graph["nodes"])
                cr_count = len(graph["jumps"])
                if not (budget["equipment"][0] <= eq_count <= budget["equipment"][1]):
                    raise LayoutValidationError(
                        f"Equipment count {eq_count} outside {tier_norm} budget {budget['equipment']}"
                    )
                if not (budget["crossings"][0] <= cr_count <= budget["crossings"][1]):
                    raise LayoutValidationError(
                        f"Crossing count {cr_count} outside {tier_norm} budget {budget['crossings']}"
                    )
                resolved_config = dict(
                    tier=tier_norm,
                    seed=seed,
                    family=fam,
                    symbol_style_variant="tinted" if tier_norm == "hard" else "standard",
                    **cfg,
                )
                stage = "render_agreement"
                return publish(
                    graph,
                    instances,
                    tier_norm,
                    seed,
                    out_dir,
                    snapshot,
                    val_report,
                    retry_history,
                    resolved_config,
                    requested_family=family,
                    allow_overwrite=allow_overwrite,
                )
            except LayoutValidationError as exc:
                retry_history.append(
                    dict(
                        stage=stage,
                        family=fam,
                        attempt=att_idx + 1,
                        params=cfg,
                        reason=str(exc),
                    )
                )

    raise LayoutValidationError(
        f"Exhausted deterministic retries for {tier_norm}/{seed} (requested_family={family}). "
        f"History: {retry_history}"
    )


def generate_dataset(
    tiers: list[str],
    seed: int,
    diagrams_per_tier: int = 1,
    output_dir: Path = Path("outputs/dataset"),
    family: str | None = None,
    task_types: list[str] | None = None,
    allow_overwrite: bool = True,
) -> DatasetManifest:
    """Generate a multi-tier dataset of validated diagrams and graph-derived tasks."""
    from valvecheck.renderer.render import GENERATOR_VERSION, dump

    validate_cli_family(tiers, family)
    output_dir = Path(output_dir)
    diagrams_dir = output_dir / "diagrams"
    diagrams_dir.mkdir(parents=True, exist_ok=True)

    resolved_task_types = [
        TaskType(tt) if isinstance(tt, str) else tt
        for tt in (task_types or [t.value for t in TaskType])
    ]
    task_builder = TaskBuilder()
    diagram_refs: list[DiagramBundleRef] = []
    tasks: list[TaskRecord] = []

    for tier in tiers:
        tier_norm = tier.lower()
        tier_enum = DifficultyTier(tier_norm.upper())
        for idx in range(diagrams_per_tier):
            diagram_seed = seed + idx
            manifest = generate_one(
                tier=tier_norm,
                seed=diagram_seed,
                out_dir=diagrams_dir,
                family=family,
                allow_overwrite=allow_overwrite,
            )
            stem = manifest["diagram_id"]
            manifest_path = diagrams_dir / f"{stem}.manifest.json"
            graph_path = diagrams_dir / f"{stem}.graph.json"
            dexpi_path = diagrams_dir / f"{stem}.dexpi.json"
            svg_path = diagrams_dir / f"{stem}.svg"
            png_path = diagrams_dir / f"{stem}.png"
            ref_png_path = diagrams_dir / f"{stem}_1500.png"

            diagram_refs.append(
                DiagramBundleRef(
                    diagram_id=stem,
                    tier=tier_enum,
                    seed=diagram_seed,
                    family=manifest["accepted_family"],
                    manifest_path=str(manifest_path),
                    graph_path=str(graph_path),
                    dexpi_path=str(dexpi_path),
                    svg_path=str(svg_path),
                    png_path=str(png_path),
                    ref_png_path=str(ref_png_path),
                )
            )

            graph_data = json.loads(graph_path.read_text(encoding="utf-8"))
            for tt in resolved_task_types:
                task_id = f"{stem}__{tt.value.lower()}"
                try:
                    task = task_builder.build_task(
                        graph=graph_data,
                        task_type=tt,
                        task_id=task_id,
                        diagram_id=stem,
                        seed=diagram_seed,
                        difficulty_tier=tier_enum,
                        svg_path=svg_path,
                        png_path=png_path,
                        ref_png_path=ref_png_path,
                        graph_path=graph_path,
                        manifest_path=manifest_path,
                    )
                    tasks.append(task)
                except ValueError:
                    continue

    ds_manifest = DatasetManifest(
        schema_version=4,
        version=GENERATOR_VERSION,
        seed=seed,
        total_diagrams=len(diagram_refs),
        total_tasks=len(tasks),
        diagrams=diagram_refs,
        tasks=tasks,
    )
    (output_dir / "manifest.json").write_bytes(dump(ds_manifest.model_dump(mode="json")))
    return ds_manifest
