"""Deterministic retry orchestration and dataset generation for ValveCheck P&IDs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from valvecheck.generator.compose import BUILDERS, FAMILIES_BY_TIER, TIER_BUDGETS, compose
from valvecheck.generator.motifs import EQUIPMENT
from valvecheck.generator.task_builder import TaskBuilder
from valvecheck.renderer.layout import LayoutValidationError, layout
from valvecheck.schemas import (
    DatasetManifest,
    DiagramBundleRef,
    DifficultyTier,
    EditType,
    PairRole,
    TaskRecord,
    TaskType,
)

DEFAULT_DIAGRAMS_DIR = Path("outputs/diagrams")
BUNDLE_ARTIFACTS_SUBDIR = "artifacts"
VALID_SINGLE_TIERS = ("easy", "medium", "hard")


def resolve_tiers(tiers: list[str] | str) -> tuple[str, list[str]]:
    """Resolve tier spec to (folder_tier_label, list_of_tiers).

    Only 'all' (or an explicit list of all three tiers) generates all three tiers.
    If multiple partial tiers are passed (e.g. ['easy', 'medium']), only the last one is selected.
    """
    if isinstance(tiers, str):
        norm = tiers.strip().lower()
        if norm == "all":
            return "all", list(VALID_SINGLE_TIERS)
        if norm in VALID_SINGLE_TIERS:
            return norm, [norm]
        raise ValueError(f"Invalid tier '{tiers}'. Allowed values: easy, medium, hard, or all.")

    items = [str(t).strip().lower() for t in tiers if str(t).strip()]
    if not items:
        raise ValueError("At least one tier must be provided (easy, medium, hard, or all).")
    for item in items:
        if item != "all" and item not in VALID_SINGLE_TIERS:
            raise ValueError(f"Invalid tier '{item}'. Allowed values: easy, medium, hard, or all.")
    last = items[-1]
    if last == "all" or set(items) == set(VALID_SINGLE_TIERS):
        return "all", list(VALID_SINGLE_TIERS)
    return last, [last]


def dataset_run_dir(output_dir: Path, tier_label: str, seed: int) -> Path:
    """Return the per-run dataset folder <output_dir>/pid_<tier>_<seed>."""
    return Path(output_dir) / f"pid_{tier_label.lower()}_{seed}"


def bundle_paths(diagrams_dir: Path, diagram_id: str) -> dict[str, Path]:
    """Return canonical paths for a per-diagram bundle folder."""
    bundle_dir = Path(diagrams_dir) / diagram_id
    artifacts_dir = bundle_dir / BUNDLE_ARTIFACTS_SUBDIR
    return {
        "bundle_dir": bundle_dir,
        "artifacts_dir": artifacts_dir,
        "manifest_path": bundle_dir / f"{diagram_id}.manifest.json",
        "png_path": bundle_dir / f"{diagram_id}.png",
        "svg_path": artifacts_dir / f"{diagram_id}.svg",
        "graph_path": artifacts_dir / f"{diagram_id}.graph.json",
        "dexpi_path": artifacts_dir / f"{diagram_id}.dexpi.json",
    }


def role_bundle_paths(role_dir: Path, diagram_id: str) -> dict[str, Path]:
    """Return canonical paths for a diagram stored directly inside a base/ or edit/ role folder."""
    role_dir = Path(role_dir)
    artifacts_dir = role_dir / BUNDLE_ARTIFACTS_SUBDIR
    return {
        "bundle_dir": role_dir,
        "artifacts_dir": artifacts_dir,
        "manifest_path": role_dir / f"{diagram_id}.manifest.json",
        "png_path": role_dir / f"{diagram_id}.png",
        "svg_path": artifacts_dir / f"{diagram_id}.svg",
        "graph_path": artifacts_dir / f"{diagram_id}.graph.json",
        "dexpi_path": artifacts_dir / f"{diagram_id}.dexpi.json",
    }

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
    long_side_px: int | None = None,
    bundle_dir_override: Path | None = None,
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
                    long_side_px=long_side_px,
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
                    long_side_px=long_side_px,
                    bundle_dir_override=bundle_dir_override,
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


def _update_dexpi_valve_state_snapshot(
    base_snapshot: bytes,
    mutated_graph: dict[str, Any],
    base_graph: dict[str, Any],
) -> bytes:
    """Update the changed valve's state Note in the serialized DEXPI JSON so .dexpi.json stays consistent."""
    base_states = {n["id"]: n.get("state") for n in base_graph["nodes"] if "state" in n}
    changed = {
        n["id"]: n["state"]
        for n in mutated_graph["nodes"]
        if "state" in n and base_states.get(n["id"]) != n["state"]
    }
    if not changed:
        return base_snapshot

    doc = json.loads(base_snapshot.decode("utf-8"))
    notes = doc.get("conceptualModel", {}).get("notes", [])
    target_note_ids = {f"{nid}-state": new_state for nid, new_state in changed.items()}
    for note in notes:
        nid = note.get("id")
        if nid in target_note_ids:
            strings = note.get("noteText", {}).get("singleLanguageStrings", [])
            if strings:
                strings[0]["value"] = target_note_ids[nid]
    return (json.dumps(doc, indent=2) + "\n").encode("utf-8")


def generate_dataset(
    tiers: list[str] | str,
    seed: int,
    diagrams_per_tier: int = 1,
    output_dir: Path = Path("outputs/dataset"),
    family: str | None = None,
    task_types: list[str] | None = None,
    edit_types: list[str] | None = None,
    allow_overwrite: bool = True,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    long_side_px: int | None = None,
) -> DatasetManifest:
    """Generate a per-seed dataset of validated diagrams, counterfactual pairs, and graph-derived tasks."""
    from valvecheck.generator.mutator import CounterfactualMutator
    from valvecheck.renderer.render import GENERATOR_VERSION, dump, publish

    tier_label, tier_list = resolve_tiers(tiers)
    validate_cli_family(tier_list, family)
    output_dir = Path(output_dir)
    diagrams_dir = dataset_run_dir(output_dir, tier_label, seed)
    base_dir = diagrams_dir / "base"
    edit_dir = diagrams_dir / "edit"
    base_dir.mkdir(parents=True, exist_ok=True)
    edit_dir.mkdir(parents=True, exist_ok=True)

    resolved_task_types = [
        TaskType(tt) if isinstance(tt, str) else tt
        for tt in (task_types or [t.value for t in TaskType])
    ]
    resolved_edit_types = [
        EditType(et) if isinstance(et, str) else et
        for et in (edit_types if edit_types is not None else [EditType.VALVE_STATE_FLIP.value])
    ]

    task_builder = TaskBuilder()
    mutator = CounterfactualMutator()
    diagram_refs: list[DiagramBundleRef] = []
    tasks: list[TaskRecord] = []

    for tier in tier_list:
        tier_norm = tier.lower()
        tier_enum = DifficultyTier(tier_norm.upper())
        for idx in range(diagrams_per_tier):
            diagram_seed = seed + idx
            if progress_callback is not None:
                progress_callback(
                    {"stage": "diagram_start", "seed": diagram_seed, "tier": tier_norm}
                )
            manifest = generate_one(
                tier=tier_norm,
                seed=diagram_seed,
                out_dir=base_dir,
                family=family,
                allow_overwrite=allow_overwrite,
                long_side_px=long_side_px,
                bundle_dir_override=base_dir,
            )
            if progress_callback is not None:
                knobs = manifest.get("achieved_knobs", {})
                progress_callback(
                    {
                        "stage": "diagram_done",
                        "seed": diagram_seed,
                        "tier": tier_norm,
                        "family": manifest["accepted_family"],
                        "equipment": knobs.get("equipment_count"),
                        "crossings": knobs.get("crossing_count"),
                    }
                )
            stem = manifest["diagram_id"]
            bp = role_bundle_paths(base_dir, stem)
            manifest_path = bp["manifest_path"]
            graph_path = bp["graph_path"]
            dexpi_path = bp["dexpi_path"]
            svg_path = bp["svg_path"]
            png_path = bp["png_path"]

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
                        graph_path=graph_path,
                        manifest_path=manifest_path,
                    )
                    tasks.append(task)
                except ValueError:
                    continue

            # Generate counterfactual minimal-edit pairs
            nodes_by_id = {n["id"]: n for n in graph_data["nodes"]}
            src_tag = nodes_by_id[graph_data["sources"][0]]["tag"]
            sink_nodes = [nodes_by_id[sid] for sid in graph_data["sinks"] if sid in nodes_by_id]
            non_vent_sinks = [n for n in sink_nodes if n["type"] != "vent"]
            dst_tag = non_vent_sinks[0]["tag"] if non_vent_sinks else sink_nodes[0]["tag"]
            base_snapshot = dexpi_path.read_bytes()

            for et in resolved_edit_types:
                try:
                    mut_graph, edit_desc, edit_bbox = mutator.mutate(
                        graph_data, et, src_tag, dst_tag
                    )
                except ValueError:
                    continue

                edit_stem = f"{stem}__cf_{et.value.lower()}"
                pair_id = f"{stem}__pair_{et.value.lower()}"
                edit_snapshot = _update_dexpi_valve_state_snapshot(
                    base_snapshot, mut_graph, graph_data
                )
                cf_meta = dict(
                    pair_id=pair_id,
                    base_diagram_id=stem,
                    edit_type=et.value,
                    description=edit_desc,
                    edit_bbox_viewbox=edit_bbox,
                )
                edit_manifest = publish(
                    mut_graph,
                    manifest["motifs_used"],
                    tier_norm,
                    diagram_seed,
                    edit_dir,
                    edit_snapshot,
                    manifest["audits"]["pydexpi_validation"],
                    [],
                    manifest["resolved_config"],
                    requested_family=manifest.get("requested_family"),
                    allow_overwrite=allow_overwrite,
                    diagram_id_override=edit_stem,
                    counterfactual_meta=cf_meta,
                    long_side_px=long_side_px,
                    bundle_dir_override=edit_dir,
                )

                edit_bp = role_bundle_paths(edit_dir, edit_stem)
                edit_manifest_path = edit_bp["manifest_path"]
                edit_graph_path = edit_bp["graph_path"]
                edit_dexpi_path = edit_bp["dexpi_path"]
                edit_svg_path = edit_bp["svg_path"]
                edit_png_path = edit_bp["png_path"]

                diagram_refs.append(
                    DiagramBundleRef(
                        diagram_id=edit_stem,
                        tier=tier_enum,
                        seed=diagram_seed,
                        family=edit_manifest["accepted_family"],
                        manifest_path=str(edit_manifest_path),
                        graph_path=str(edit_graph_path),
                        dexpi_path=str(edit_dexpi_path),
                        svg_path=str(edit_svg_path),
                        png_path=str(edit_png_path),
                    )
                )

                base_pair_task = task_builder.build_task(
                    graph=graph_data,
                    task_type=TaskType.FLOW_REACHABILITY,
                    task_id=f"{pair_id}__base",
                    diagram_id=stem,
                    seed=diagram_seed,
                    difficulty_tier=tier_enum,
                    svg_path=svg_path,
                    png_path=png_path,
                    graph_path=graph_path,
                    manifest_path=manifest_path,
                    pair_id=pair_id,
                    pair_role=PairRole.BASE,
                    edit_type=et,
                    source_tag=src_tag,
                    target_tag=dst_tag,
                )
                edit_pair_task = task_builder.build_task(
                    graph=mut_graph,
                    task_type=TaskType.FLOW_REACHABILITY,
                    task_id=f"{pair_id}__edit",
                    diagram_id=edit_stem,
                    seed=diagram_seed,
                    difficulty_tier=tier_enum,
                    svg_path=edit_svg_path,
                    png_path=edit_png_path,
                    graph_path=edit_graph_path,
                    manifest_path=edit_manifest_path,
                    pair_id=pair_id,
                    pair_role=PairRole.EDIT,
                    edit_type=et,
                    source_tag=src_tag,
                    target_tag=dst_tag,
                )
                tasks.extend([base_pair_task, edit_pair_task])

    ds_manifest = DatasetManifest(
        schema_version=4,
        version=GENERATOR_VERSION,
        seed=seed,
        total_diagrams=len(diagram_refs),
        total_tasks=len(tasks),
        diagrams=diagram_refs,
        tasks=tasks,
    )
    (diagrams_dir / "manifest.json").write_bytes(dump(ds_manifest.model_dump(mode="json")))
    return ds_manifest
