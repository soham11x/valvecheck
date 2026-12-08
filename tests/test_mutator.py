"""Tests for counterfactual valve-state flip mutation and pixel-diff locality."""
from __future__ import annotations

import json
from pathlib import Path

from valvecheck.generator import CounterfactualMutator, bundle_paths, generate_one
from valvecheck.renderer import assemble_svg_and_rasterize
from valvecheck.schemas import EditType
from valvecheck.solver import FlowEngine
from valvecheck.validation import SVGAuditor


def test_mutator_instantiates() -> None:
    assert CounterfactualMutator() is not None


def test_valve_state_flip_changes_reachability_and_preserves_pixel_locality(tmp_path: Path) -> None:
    manifest = generate_one("easy", 42, tmp_path)
    stem = manifest["diagram_id"]
    bp = bundle_paths(tmp_path, stem)
    base_graph = json.loads(bp["graph_path"].read_text(encoding="utf-8"))
    base_png = bp["png_path"]

    nodes_by_id = {n["id"]: n for n in base_graph["nodes"]}
    src = nodes_by_id[base_graph["sources"][0]]["tag"]
    sink_nodes = [nodes_by_id[sid] for sid in base_graph["sinks"] if sid in nodes_by_id]
    non_vent_sinks = [n for n in sink_nodes if n["type"] != "vent"]
    dst = non_vent_sinks[0]["tag"] if non_vent_sinks else sink_nodes[0]["tag"]

    mutator = CounterfactualMutator()
    fe = FlowEngine()
    mut_graph, desc, bbox_vb = mutator.mutate(base_graph, EditType.VALVE_STATE_FLIP, src, dst)
    assert "Flipped manual valve" in desc
    assert fe.is_reachable(mut_graph, src, dst) != fe.is_reachable(base_graph, src, dst)

    # Render counterfactual with frozen layout and verify pixel diff is strictly inside valve bbox
    variant = manifest["resolved_config"]["symbol_style_variant"]
    rendered = assemble_svg_and_rasterize(mut_graph, "easy", 42, variant)
    edit_png = tmp_path / f"{stem}_edit.png"
    edit_png.write_bytes(rendered["png"])

    scale = base_graph["visual_metrics"]["scale"]
    bx, by, bw, bh = bbox_vb
    pad = 12.0
    allowed = (
        (bx - pad) * scale,
        (by - pad) * scale,
        (bx + bw + pad) * scale,
        (by + bh + pad) * scale,
    )
    auditor = SVGAuditor()
    issues = auditor.audit_counterfactual_locality(base_png, edit_png, stem, allowed_region=allowed)
    assert issues == []


def test_counterfactual_dexpi_snapshot_reflects_flipped_valve_state(tmp_path: Path) -> None:
    from pydexpi.loaders.json_serializer import JsonSerializer
    from valvecheck.dexpi.semantic import project
    from valvecheck.generator import generate_dataset

    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=tmp_path,
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    base_ref = next(d for d in ds_manifest.diagrams if "__cf_" not in d.diagram_id)
    edit_ref = next(d for d in ds_manifest.diagrams if "__cf_" in d.diagram_id)

    codec = JsonSerializer()
    base_model = codec.load_from_bytes(Path(base_ref.dexpi_path).read_bytes())
    edit_model = codec.load_from_bytes(Path(edit_ref.dexpi_path).read_bytes())
    base_nodes, _ = project(base_model)
    edit_nodes, _ = project(edit_model)

    changed_states = {
        nid: (base_nodes[nid].get("state"), edit_nodes[nid].get("state"))
        for nid in base_nodes
        if base_nodes[nid].get("state") != edit_nodes[nid].get("state")
    }
    assert len(changed_states) == 1
    old_st, new_st = next(iter(changed_states.values()))
    assert {old_st, new_st} == {"open", "closed"}
