"""Semantic, visible-SVG, geometry, and reproducibility tests for the graph-first P&ID pipeline."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import networkx as nx
import pytest

import valvecheck.dexpi.semantic as sem
import valvecheck.generator.compose as comp
import valvecheck.generator.pipeline as gen
import valvecheck.renderer.layout as lay
import valvecheck.renderer.render as ren
import valvecheck.renderer.symbols as sym


def _build_valid_graph(tier="easy", seed=42, family=None):
    spec = comp.compose(tier, seed, family=family)
    model, positions, routes, instances, comp_meta = sem.construct(spec, tier, seed)
    restored, snapshot, report = sem.validated_snapshot(model)
    nodes, edges = sem.project(restored)
    g = lay.layout(
        nodes, edges, positions, routes, instances, comp_meta, col_pitch=104.0, font_size=23.5
    )
    return g, instances, snapshot, report, positions, routes, comp_meta, model


# ---------------------------------------------------------------------------
# 1. Semantic validation, projection, and boundary/relief contracts
# ---------------------------------------------------------------------------


def test_semantic_validation_and_reload_roundtrip():
    spec = comp.compose("easy", 42)
    model, _, _, _, _ = sem.construct(spec, "easy", 42)
    restored, snapshot, report = sem.validated_snapshot(model)
    assert len(snapshot) > 0
    assert report["construction_issues"] == 0
    assert report["reload_issues"] == 0
    nodes, edges = sem.project(restored)
    assert len(nodes) > 0
    assert len(edges) > 0


def test_corrupted_piping_node_reference_rejected():
    spec = comp.compose("easy", 42)
    model, _, _, _, _ = sem.construct(spec, "easy", 42)
    seg = model.conceptualModel.pipingNetworkSystems[0].segments[0]
    pipe = seg.connections[0]
    pipe.targetNode = pipe.sourceNode
    with pytest.raises(ValueError, match="pyDEXPI validation failed"):
        sem.validated_snapshot(model)


def test_missing_valve_state_note_rejected_by_projection():
    spec = comp.compose("easy", 42)
    model, _, _, _, _ = sem.construct(spec, "easy", 42)
    for seg in model.conceptualModel.pipingNetworkSystems[0].segments:
        for item in seg.items:
            if any(n.localNoteIdentifier == sem.STATE_NOTE for n in item.referencedNotes):
                item.referencedNotes = [
                    n for n in item.referencedNotes if n.localNoteIdentifier != sem.STATE_NOTE
                ]
                with pytest.raises(ValueError, match="Missing valve state note"):
                    sem.project(model)
                return
    pytest.fail("No stateful valve found")


def test_truncated_branch_falsely_becoming_sink_rejected():
    g, *_ = _build_valid_graph("easy", 42)
    g_bad = copy.deepcopy(g)
    sink_id = g_bad["sinks"][0]
    g_bad["edges"] = [e for e in g_bad["edges"] if e["target"] != sink_id]
    with pytest.raises(lay.LayoutValidationError, match="Declared sinks|disconnected"):
        lay.audit(g_bad)


def test_relief_valve_with_no_outlet_rejected():
    g, *_ = _build_valid_graph("medium", 42, family="parallel_branches")
    g_bad = copy.deepcopy(g)
    psv = next(n for n in g_bad["nodes"] if n["type"] == "relief")
    g_bad["edges"] = [e for e in g_bad["edges"] if e["source"] != psv["id"]]
    with pytest.raises(lay.LayoutValidationError, match="Declared sinks|no discharge outlet"):
        lay.audit(g_bad)


def test_duplicate_ids_and_tags_rejected_by_projection():
    spec = comp.compose("easy", 42)
    model, _, _, _, _ = sem.construct(spec, "easy", 42)
    tanks = list(model.conceptualModel.taggedPlantItems)
    tanks[1].tagName = tanks[0].tagName
    with pytest.raises(ValueError, match="Duplicate semantic tag"):
        sem.project(model)


def test_layout_hints_cannot_change_graph_connectivity():
    spec = comp.compose("medium", 42, family="parallel_branches")
    model, positions, routes, instances, comp_meta = sem.construct(spec, "medium", 42)
    restored, _, _ = sem.validated_snapshot(model)
    nodes1, edges1 = sem.project(restored)
    g1 = lay.layout(
        copy.deepcopy(nodes1),
        copy.deepcopy(edges1),
        positions,
        routes,
        instances,
        comp_meta,
        col_pitch=104.0,
        font_size=23.5,
    )

    alt_positions = copy.deepcopy(positions)
    for p in alt_positions.values():
        p["col"] += 1.0
    nodes2, edges2 = sem.project(restored)
    g2 = lay.layout(
        copy.deepcopy(nodes2),
        copy.deepcopy(edges2),
        alt_positions,
        routes,
        instances,
        comp_meta,
        col_pitch=106.0,
        font_size=23.5,
    )

    assert [n["center"] for n in g1["nodes"]] != [n["center"] for n in g2["nodes"]]
    assert [(e["id"], e["source"], e["target"], e["type"]) for e in g1["edges"]] == [
        (e["id"], e["source"], e["target"], e["type"]) for e in g2["edges"]
    ]


# ---------------------------------------------------------------------------
# 2. Visible-content SVG mutation tests (metadata kept intact!)
# ---------------------------------------------------------------------------


def _render_easy_svg(tmp_path):
    m = gen.generate_one("easy", 42, tmp_path, family="series_bypass")
    bp = gen.bundle_paths(tmp_path, m["diagram_id"])
    svg_bytes = bp["svg_path"].read_bytes()
    graph = json.loads(bp["graph_path"].read_text(encoding="utf-8"))
    return svg_bytes, graph


def _render_medium_svg(tmp_path):
    m = gen.generate_one("medium", 42, tmp_path, family="parallel_branches")
    bp = gen.bundle_paths(tmp_path, m["diagram_id"])
    svg_bytes = bp["svg_path"].read_bytes()
    graph = json.loads(bp["graph_path"].read_text(encoding="utf-8"))
    return svg_bytes, graph


def test_svg_audit_rejects_valve_fill_mutation(tmp_path):
    svg_bytes, graph = _render_easy_svg(tmp_path)
    closed_v = next(n for n in graph["nodes"] if n.get("state") == "closed")
    svg_str = svg_bytes.decode("utf-8")
    marker = f'id="{closed_v["id"]}"'
    idx = svg_str.index(marker)
    head, tail = svg_str[:idx], svg_str[idx:]
    tail_mut = tail.replace(f'fill="{sym.PIPE}"', f'fill="{sym.PAPER}"', 1)
    assert tail_mut != tail
    with pytest.raises(ValueError, match="visible fill"):
        ren.verify_svg_agreement((head + tail_mut).encode("utf-8"), graph)


def test_svg_audit_rejects_arrow_transform_only_mutation(tmp_path):
    svg_bytes, graph = _render_easy_svg(tmp_path)
    bad_svg = svg_bytes.replace(b"rotate(0.0)", b"rotate(180.0)", 1)
    assert bad_svg != svg_bytes
    with pytest.raises(ValueError, match="arrow transform"):
        ren.verify_svg_agreement(bad_svg, graph)


def test_svg_audit_rejects_missing_hop_arc(tmp_path):
    svg_bytes, graph = _render_medium_svg(tmp_path)
    assert len(graph["jumps"]) >= 1
    bad_svg, count = re.subn(rb"a7\.0,7\.0 0 0,[01] 0,[-\d.]+", b"", svg_bytes, count=1)
    assert count == 1
    with pytest.raises(ValueError, match="hop arc"):
        ren.verify_svg_agreement(bad_svg, graph)


def test_svg_audit_rejects_missing_junction_dot(tmp_path):
    svg_bytes, graph = _render_easy_svg(tmp_path)
    bad_svg = svg_bytes.replace(
        f'<circle r="{sym.JUNCTION_RADIUS}"'.encode(), b'<circle r="0.0"', 1
    )
    assert bad_svg != svg_bytes
    with pytest.raises(ValueError, match="missing visible dot circle"):
        ren.verify_svg_agreement(bad_svg, graph)


def test_svg_audit_rejects_signal_dash_removed(tmp_path):
    svg_bytes, graph = _render_easy_svg(tmp_path)
    bad_svg = svg_bytes.replace(b' stroke-dasharray="7 4"', b"", 1)
    assert bad_svg != svg_bytes
    with pytest.raises(ValueError, match="dasharray mismatch"):
        ren.verify_svg_agreement(bad_svg, graph)


def test_svg_audit_rejects_displayed_tag_text_mutation(tmp_path):
    svg_bytes, graph = _render_easy_svg(tmp_path)
    tag = graph["nodes"][0]["tag"].encode()
    bad_svg = svg_bytes.replace(b">" + tag + b"</text>", b">WRONG-999</text>", 1)
    assert bad_svg != svg_bytes
    with pytest.raises(ValueError, match="Displayed label text mismatch"):
        ren.verify_svg_agreement(bad_svg, graph)


def test_svg_audit_rejects_duplicate_semantic_id(tmp_path):
    svg_bytes, graph = _render_easy_svg(tmp_path)
    nid = graph["nodes"][0]["id"].encode()
    bad_svg = svg_bytes.replace(
        b"</svg>", f'<g id="{nid.decode()}" data-role="node"></g></svg>'.encode()
    )
    with pytest.raises(ValueError, match="Duplicate semantic SVG ID"):
        ren.verify_svg_agreement(bad_svg, graph)


def test_check_valve_directional_orientations_rendered():
    for orient, angle in sym.ORIENTATION_ANGLES.items():
        g = sym.glyph("check", orientation=orient)
        assert f"rotate({angle})" in g


# ---------------------------------------------------------------------------
# 3. Geometry, exact junctions, stroke separation, and arrow gates
# ---------------------------------------------------------------------------


def test_near_bend_crossing_rejected():
    g, *_ = _build_valid_graph("easy", 42)
    g_bad = copy.deepcopy(g)
    e0 = next(
        e
        for e in g_bad["edges"]
        if e["type"] == "PROCESS_PIPE" and abs(e["polyline"][0][1] - e["polyline"][1][1]) < 1e-6
    )
    e1 = next(
        e
        for e in g_bad["edges"]
        if e["id"] != e0["id"] and e["source"] != e0["source"] and e["target"] != e0["target"]
    )
    x_cross = e0["polyline"][0][0] + 5.0
    y_cross = e0["polyline"][0][1]
    e1["polyline"] = [
        e1["polyline"][0],
        [e1["polyline"][0][0], y_cross - 30],
        [x_cross, y_cross - 30],
        [x_cross, y_cross + 30],
        [e1["polyline"][-1][0], y_cross + 30],
        e1["polyline"][-1],
    ]
    with pytest.raises(lay.LayoutValidationError, match="Ambiguous tangency/near-bend crossing"):
        lay.audit(g_bad)


def test_self_crossing_polyline_rejected():
    g, *_ = _build_valid_graph("easy", 42)
    g_bad = copy.deepcopy(g)
    e0 = next(e for e in g_bad["edges"] if e["type"] == "PROCESS_PIPE")
    p0, p1 = e0["polyline"][0], e0["polyline"][-1]
    mx = (p0[0] + p1[0]) / 2
    e0["polyline"] = [
        p0,
        [mx + 15, p0[1]],
        [mx + 15, p0[1] - 30],
        [mx - 15, p0[1] - 30],
        [mx - 15, p0[1] + 20],
        [mx + 30, p0[1] + 20],
        [mx + 30, p1[1]],
        p1,
    ]
    with pytest.raises(lay.LayoutValidationError, match="Self-crossing polyline"):
        lay.audit(g_bad)


def test_stroke_separation_below_6_ref_px_rejected():
    g, *_ = _build_valid_graph("easy", 42)
    g_bad = copy.deepcopy(g)
    e0 = next(
        e
        for e in g_bad["edges"]
        if e["type"] == "PROCESS_PIPE" and abs(e["polyline"][0][1] - e["polyline"][1][1]) < 1e-6
    )
    e1 = next(
        e
        for e in g_bad["edges"]
        if e["id"] != e0["id"] and e["polyline"][0][1] < e0["polyline"][0][1]
    )
    x0, y0 = e0["polyline"][0]
    x1, _ = e0["polyline"][1]
    e1["polyline"] = [
        e1["polyline"][0],
        [x0 + 10, e1["polyline"][0][1]],
        [x0 + 10, y0 - 6.0],
        [x1 - 10, y0 - 6.0],
        [x1 - 10, e1["polyline"][-1][1]],
        e1["polyline"][-1],
    ]
    with pytest.raises(lay.LayoutValidationError, match="Parallel stroke separation"):
        lay.audit(g_bad)


def test_arrow_short_run_rejected():
    g, *_ = _build_valid_graph("easy", 42)
    nodes_by_id = {n["id"]: n for n in g["nodes"]}
    e0 = copy.deepcopy(g["edges"][0])
    e0["polyline"] = [[100.0, 200.0], [108.0, 200.0]]
    with pytest.raises(lay.LayoutValidationError, match="No valid unobstructed arrow placement"):
        lay._compute_arrow(e0, [], nodes_by_id, [e0], clear_vb=5.0)


def test_hop_geometry_has_no_stroke_contact():
    assert sym.HOP_GAP_HALF > sym.HOP_RADIUS + sym.STROKE_PROCESS


# ---------------------------------------------------------------------------
# 4. Family validation, non-overwriting bundles, and deterministic reproduction
# ---------------------------------------------------------------------------


def test_invalid_or_incompatible_family_rejected(tmp_path):
    with pytest.raises(ValueError, match="Unknown family"):
        gen.generate_one("easy", 42, tmp_path, family="nonexistent_family")
    with pytest.raises(ValueError, match="incompatible with tier"):
        gen.generate_one("easy", 42, tmp_path, family="nested_branch")
    with pytest.raises(ValueError, match="incompatible with tier"):
        gen.validate_cli_family(["easy", "medium", "hard"], "nested_branch")


def test_different_seeds_do_not_overwrite_and_omit_family_from_filename(tmp_path):
    m1 = gen.generate_one("medium", 42, tmp_path)
    m2 = gen.generate_one("medium", 43, tmp_path)
    assert m1["diagram_id"] == "pid_medium_42"
    assert m2["diagram_id"] == "pid_medium_43"
    assert m1["accepted_family"] not in m1["diagram_id"]
    assert m2["accepted_family"] not in m2["diagram_id"]
    assert gen.bundle_paths(tmp_path, m1["diagram_id"])["png_path"].exists()
    assert gen.bundle_paths(tmp_path, m2["diagram_id"])["png_path"].exists()
    with pytest.raises(FileExistsError):
        gen.generate_one("medium", 42, tmp_path, allow_overwrite=False)


@pytest.mark.parametrize(
    "tier,family",
    [
        ("easy", "series_bypass"),
        ("easy", "series_relief_train"),
        ("easy", "split_bypass_pump"),
        ("medium", "parallel_branches"),
        ("medium", "parallel_pumps_branches"),
        ("medium", "multi_source_train"),
        ("hard", "nested_branch"),
        ("hard", "multi_source_nested"),
        ("hard", "dual_stage_nested"),
    ],
)
def test_composition_families_structural_connectivity(tier, family, tmp_path):
    manifest = gen.generate_one(tier, 42, tmp_path, family=family)
    assert manifest["requested_family"] == family
    assert manifest["accepted_family"] == family
    bp = gen.bundle_paths(tmp_path, manifest["diagram_id"])
    g = json.loads(bp["graph_path"].read_text(encoding="utf-8"))

    process = nx.DiGraph()
    for e in g["edges"]:
        if e["type"] == "PROCESS_PIPE":
            process.add_edge(e["source"], e["target"])
    assert len(g["sources"]) == (2 if "multi_source" in family else 1)
    assert all(
        any(nx.has_path(process, s, n) for s in g["sources"])
        and any(nx.has_path(process, n, t) for t in g["sinks"])
        for n in process
    )
    if tier == "hard":
        assert manifest["composition"]["branch_nesting_depth"] >= 2


def test_deterministic_reproduction(tmp_path):
    d1 = tmp_path / "run1"
    d2 = tmp_path / "run2"
    m1 = gen.generate_one("medium", 42, d1)
    m2 = gen.generate_one("medium", 42, d2)
    stem = m1["diagram_id"]
    bp1 = gen.bundle_paths(d1, stem)
    bp2 = gen.bundle_paths(d2, stem)
    for key in ("svg_path", "graph_path", "dexpi_path", "png_path", "manifest_path"):
        b1 = bp1[key].read_bytes()
        b2 = bp2[key].read_bytes()
        assert hashlib.sha256(b1).hexdigest() == hashlib.sha256(b2).hexdigest()
    assert m1["artifacts"] == m2["artifacts"]


def test_bundle_folder_layout_png_and_manifest_at_root(tmp_path):
    from valvecheck.validation import SVGAuditor

    m = gen.generate_one("easy", 42, tmp_path, family="series_bypass")
    stem = m["diagram_id"]
    bp = gen.bundle_paths(tmp_path, stem)

    assert bp["bundle_dir"].is_dir()
    assert {p.name for p in bp["bundle_dir"].iterdir()} == {
        f"{stem}.png",
        f"{stem}.manifest.json",
        "artifacts",
    }
    assert {p.name for p in bp["artifacts_dir"].iterdir()} == {
        f"{stem}.svg",
        f"{stem}.graph.json",
        f"{stem}.dexpi.json",
    }
    issues = SVGAuditor().audit_bundle(bp["manifest_path"])
    assert issues == []


def test_parametric_variation_across_seeds():
    """Different seeds for the same family produce meaningfully different layouts and measurements."""
    easy_variants = [comp.compose("easy", s, family="series_bypass").variants for s in range(1, 12)]
    assert len({v["measurement"] for v in easy_variants}) >= 2
    assert len({v["stage_order"] for v in easy_variants}) == 2
    assert len({v["bypass_side"] for v in easy_variants}) == 2

    med_variants = [comp.compose("medium", s, family="parallel_branches").variants for s in range(1, 12)]
    assert len({v["branches_flipped"] for v in med_variants}) == 2
    assert len({tuple(sorted(v["measurements"].items())) for v in med_variants}) >= 3

    hard_variants = [comp.compose("hard", s, family="dual_stage_nested").variants for s in range(1, 12)]
    assert len({v["stage1_flipped"] for v in hard_variants}) == 2
    assert len({v["stage2_flipped"] for v in hard_variants}) == 2


# ---------------------------------------------------------------------------
# 5. Signal hops, compact Easy legend, motif interfaces, and v4 geometry gates
# ---------------------------------------------------------------------------


def test_signal_hops_upward_and_downward_rendered_and_audited(tmp_path):
    m = gen.generate_one("hard", 42, tmp_path, family="nested_branch")
    bp = gen.bundle_paths(tmp_path, m["diagram_id"])
    svg_str = bp["svg_path"].read_text(encoding="utf-8")
    graph = json.loads(bp["graph_path"].read_text(encoding="utf-8"))

    assert 'data-role="signal-hop-arc"' in svg_str
    assert "0 0,0 0,-14.0" in svg_str
    assert "0 0,1 0,14.0" in svg_str

    bad_missing = svg_str.replace('data-role="signal-hop-arc"', 'data-role="removed-arc"', 1)
    with pytest.raises(ValueError, match="continuous signal-hop-arcs"):
        ren.verify_svg_agreement(bad_missing.encode("utf-8"), graph)

    bad_dashed = svg_str.replace(
        'data-role="signal-hop-arc"', 'data-role="signal-hop-arc" stroke-dasharray="7 4"', 1
    )
    with pytest.raises(ValueError, match="without dasharray"):
        ren.verify_svg_agreement(bad_dashed.encode("utf-8"), graph)

    bad_arc_pos = re.sub(
        r'(<path data-role="signal-hop-arc" d="M)([-\d.]+),',
        r"\g<1>9999.0,",
        svg_str,
        count=1,
    )
    assert bad_arc_pos != svg_str
    with pytest.raises(ValueError, match="Signal hop arc geometry mismatch"):
        ren.verify_svg_agreement(bad_arc_pos.encode("utf-8"), graph)


def test_closely_spaced_crossings_rejected():
    g, *_ = _build_valid_graph("medium", 42, family="parallel_branches")
    g_bad = copy.deepcopy(g)
    j0 = g_bad["jumps"][0]
    e_h = next(e for e in g_bad["edges"] if e["id"] == j0["edges"][0])
    e_other = next(
        e for e in g_bad["edges"] if e["id"] not in j0["edges"] and e["source"] != e_h["source"]
    )
    x_close = j0["position"][0] + 10.0
    y_h = j0["position"][1]
    e_other["polyline"] = [
        e_other["polyline"][0],
        [x_close, e_other["polyline"][0][1]],
        [x_close, y_h - 30],
        [x_close, y_h + 30],
        [e_other["polyline"][-1][0], y_h + 30],
        e_other["polyline"][-1],
    ]
    with pytest.raises(lay.LayoutValidationError):
        lay.audit(g_bad)


def test_easy_legend_is_more_compact_than_hard(tmp_path):
    m_easy = gen.generate_one("easy", 42, tmp_path)
    m_hard = gen.generate_one("hard", 42, tmp_path)
    g_easy = json.loads(gen.bundle_paths(tmp_path, m_easy["diagram_id"])["graph_path"].read_text(encoding="utf-8"))
    g_hard = json.loads(gen.bundle_paths(tmp_path, m_hard["diagram_id"])["graph_path"].read_text(encoding="utf-8"))

    assert len(g_easy["legend_spec"]["sym_cells"]) < len(g_hard["legend_spec"]["sym_cells"])
    assert g_easy["legend_spec"]["panel_h"] <= 240.0
    assert m_easy["visual_metrics"]["measured_metrics"]["min_text_cap_height_px"] >= 12.0


@pytest.mark.parametrize(
    "tier,family",
    [
        ("easy", "series_bypass"),
        ("easy", "series_relief_train"),
        ("easy", "split_bypass_pump"),
        ("medium", "parallel_branches"),
        ("medium", "parallel_pumps_branches"),
        ("medium", "multi_source_train"),
        ("hard", "nested_branch"),
        ("hard", "multi_source_nested"),
        ("hard", "dual_stage_nested"),
    ],
)
def test_motif_interface_metadata_complete_and_non_overlapping(tier, family, tmp_path):
    m = gen.generate_one(tier, 42, tmp_path, family=family)
    motifs_used = m["motifs_used"]

    all_owned = [nid for inst in motifs_used for nid in inst["owned_nodes"]]
    assert len(all_owned) == len(set(all_owned))

    for inst in motifs_used:
        if inst["name"] == "mixer":
            assert len(inst["inlets"]) == 2
            assert len({b["port"] for b in inst["inlets"]}) == 2
            assert len(inst["outlets"]) == 1
        elif inst["name"] == "splitter":
            assert len(inst["inlets"]) == 1
            assert len(inst["outlets"]) == 2
            assert len({b["port"] for b in inst["outlets"]}) == 2
        elif inst["name"] == "tank_level":
            assert inst["inlets"] == []
            assert len(inst["terminal_sources"]) == 1
            assert len(inst["outlets"]) == 1
        elif inst["name"] == "vessel_transfer":
            assert len(inst["inlets"]) == 1
            assert inst["outlets"] == []
            assert len(inst["terminal_sinks"]) == 1


def test_motif_interface_mismatch_rejected():
    spec = comp.compose("medium", 42, family="parallel_branches")
    model, _, routes, instances, _ = sem.construct(spec, "medium", 42)
    restored, _, _ = sem.validated_snapshot(model)
    nodes, edges = sem.project(restored)
    mixer_inst = next(inst for inst in instances if inst["name"] == "mixer")
    mixer_inst["declared_inlets"] = []
    with pytest.raises(ValueError, match="inlet mismatch"):
        sem.bind_and_validate_motif_interfaces(instances, nodes, edges, routes)


@pytest.mark.parametrize("mutation", ["interior", "junction", "invisible_arrow", "arc_radius"])
def test_remaining_visible_geometry_mutations_rejected(tmp_path, mutation):
    svg, graph = _render_medium_svg(tmp_path)
    root = ET.fromstring(svg)
    if mutation == "interior":
        element = next(x for x in root.iter() if x.get("data-role") == "edge-path")
        path = element.get("d")
        first_space = path.index(" ")
        element.set("d", path[:first_space] + " L10,10" + path[first_space:])
    elif mutation == "junction":
        node = next(x for x in root.iter() if x.get("data-node-type") == "junction")
        next(iter(node)).set("transform", "translate(20 20)")
    elif mutation == "invisible_arrow":
        next(x for x in root.iter() if x.get("data-role") == "arrow").set("fill", "none")
    else:
        element = next(
            x
            for x in root.iter()
            if x.get("data-role") in ("edge-path", "signal-hop-arc") and "a7.0,7.0" in x.get("d", "")
        )
        element.set("d", element.get("d").replace("a7.0,7.0", "a30.0,30.0"))
    with pytest.raises(
        ValueError, match="geometry mismatch|position mismatch|visible fill|missing arc command"
    ):
        ren.verify_svg_agreement(ET.tostring(root), graph)


def test_reversed_attachment_segment_rejected():
    graph, *_ = _build_valid_graph()
    edge = next(e for e in graph["edges"] if e["source_port"] == "E")
    p = edge["polyline"][0]
    end = edge["polyline"][-1]
    edge["polyline"] = [p, [p[0] - 40, p[1]], [p[0] - 40, p[1] + 70], [end[0], p[1] + 70], end]
    with pytest.raises(lay.LayoutValidationError, match="attachment corridor"):
        lay.audit(graph)


def test_rasterizer_receives_only_measured_font(tmp_path, monkeypatch):
    import resvg_py

    original = resvg_py.svg_to_bytes
    calls = []

    def capture(**kwargs):
        calls.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(resvg_py, "svg_to_bytes", capture)
    result = gen.generate_one("easy", 42, tmp_path)
    assert len(calls) == 1
    assert calls[0]["skip_system_fonts"] is True
    _, path, digest = lay.resolve_font(result["resolved_config"]["font_size"])
    assert calls[0]["font_files"] == [path]
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest


def test_label_clearance_includes_junction_dot():
    graph, *_ = _build_valid_graph()
    jx, jy = graph["junctions"][0]["position"]
    labeled = next(n for n in graph["nodes"] if "label_bbox" in n)
    labeled["label_bbox"] = [jx + 7, jy + 7, 12, 12]
    with pytest.raises(lay.LayoutValidationError, match="collides with junction"):
        lay.audit(graph)
