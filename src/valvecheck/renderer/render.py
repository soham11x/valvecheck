"""Deterministic custom SVG assembly, visible-content SVG audit, rasterization, and manifest."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import platform
import re
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from importlib import metadata
from pathlib import Path

from valvecheck.generator.motifs import MOTIF_LIBRARY_VERSION
from valvecheck.renderer.layout import resolve_font
from valvecheck.renderer.symbols import (
    ARROW_PATH_D,
    BLUE,
    HOP_GAP_HALF,
    HOP_RADIUS,
    JUNCTION_RADIUS,
    ORIENTATION_ANGLES,
    PAPER,
    PIPE,
    RENDERER_BACKEND,
    RENDERER_LONG_SIDE_PX,
    STROKE_PROCESS,
    STROKE_SIGNAL,
    STROKE_SYMBOL,
    SYMBOL_LIBRARY_VERSION,
    glyph,
    hop_arc_command,
    hop_legend_svg,
    hop_underpass_break,
)
from valvecheck.schemas import (
    EQUIPMENT_NODE_TYPES,
    INSTRUMENT_NODE_TYPES,
    MANUAL_VALVE_TYPES,
    STATEFUL_VALVE_TYPES,
)

GENERATOR_VERSION = "4.0.0"
RENDERER_VERSION = "valvecheck-v4"


def text(x, y, value, size=18, align="start", color=PIPE, extra=""):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
        f'text-anchor="{align}"{extra}>{value}</text>'
    )


def line_art(edge, jumps):
    points = edge["polyline"]
    signal = edge["type"] == "SIGNAL_LINE"
    x, y = points[0]
    path = f"M{x},{y}"
    signal_arc_paths = []
    segments = list(zip(points, points[1:]))
    for (x, y), (u, v) in segments:
        if abs(y - v) < 1e-6:
            under = sorted(
                (
                    j
                    for j in jumps
                    if edge["id"] in j["edges"]
                    and j["jumping_edge"] != edge["id"]
                    and abs(j["position"][1] - y) < 1e-6
                    and min(x, u) < j["position"][0] < max(x, u)
                ),
                key=lambda j: j["position"][0],
                reverse=u < x,
            )
            sign_x = 1 if u > x else -1
            for j in under:
                path += hop_underpass_break(
                    j["position"][0], y, sign_x, gap_half=j.get("gap_half", HOP_GAP_HALF)
                )
        sign = 1 if v > y else -1
        hits = sorted(
            (
                j
                for j in jumps
                if j["jumping_edge"] == edge["id"]
                and abs(j["position"][0] - x) < 1e-6
                and abs(x - u) < 1e-6
                and min(y, v) < j["position"][1] < max(y, v)
            ),
            key=lambda j: j["position"][1],
            reverse=sign < 0,
        )
        for j in hits:
            r = j.get("radius", HOP_RADIUS)
            ky = j["position"][1]
            if signal:
                path += f" V{ky - r * sign} M{x},{ky + r * sign}"
                signal_arc_paths.append(
                    f"M{x},{ky - r * sign} a{r},{r} 0 0,{int(sign > 0)} 0,{2 * r * sign}"
                )
            else:
                path += hop_arc_command(ky, sign, radius=r)
        path += f" L{u},{v}"

    color = BLUE if signal else PIPE
    sw = STROKE_SIGNAL if signal else STROKE_PROCESS
    dash = ' stroke-dasharray="7 4"' if signal else ""
    u, v = edge["arrow"]["position"]
    angle = edge["arrow"]["rotation"]
    arc_els = "".join(
        f'<path data-role="signal-hop-arc" d="{ad}" fill="none" stroke="{color}" stroke-width="{sw}"/>'
        for ad in signal_arc_paths
    )
    return (
        f'<g id="{edge["id"]}" data-role="edge" data-edge-type="{edge["type"]}" '
        f'data-source="{edge["source"]}" data-target="{edge["target"]}">'
        f'<path data-role="edge-path" d="{path}" fill="none" stroke="{color}" stroke-width="{sw}"{dash}/>'
        + arc_els
        + f'<path data-role="arrow" data-edge-id="{edge["id"]}" data-rotation="{angle}" '
        f'transform="translate({u} {v}) rotate({angle})" d="{ARROW_PATH_D}" fill="{color}"/>'
        "</g>"
    )


def symbol(x, y, kind, state, variant, orientation="E"):
    return (
        f'<g transform="translate({x} {y})" stroke="{PIPE}" stroke-width="{STROKE_SYMBOL}" stroke-linejoin="round">'
        + glyph(kind, state, variant, orientation=orientation)
        + "</g>"
    )


def legend(y, variant, legend_spec):
    panel_w = legend_spec["panel_w"]
    panel_h = legend_spec["panel_h"]
    lsize = legend_spec["lsize"]
    note_size = legend_spec["note_size"]
    parts = [
        '<g id="legend" data-role="legend-only">',
        f'<rect x="12" y="{y}" width="{panel_w}" height="{panel_h}" rx="6" fill="#f4f8f8" stroke="#a0b1b6"/>',
        text(28, y + 26, "LEGEND", lsize),
    ]

    for row_idx, row_cells in enumerate(legend_spec["r1_rows"]):
        r_y = y + 26.0 + row_idx * legend_spec["r1_row_step"]
        cx = 28.0 + legend_spec["title_w"] + 22.0 if row_idx == 0 else 28.0
        row_need = sum(iw + tw for _, _, iw, tw in row_cells)
        avail = (panel_w - 8.0) - cx
        cell_gap = (
            max(16.0, (avail - row_need) / max(1, len(row_cells)))
            if row_idx == 0 and len(legend_spec["r1_rows"]) == 1
            else 22.0
        )
        for key, label, iw, tw in row_cells:
            if key == "process":
                parts.append(
                    f'<path d="M{cx},{r_y - 5} H{cx + 46}" stroke="{PIPE}" stroke-width="{STROKE_PROCESS}" fill="none"/>'
                )
                parts.append(
                    f'<path transform="translate({cx + 26} {r_y - 5})" d="{ARROW_PATH_D}" fill="{PIPE}"/>'
                )
            elif key == "signal":
                parts.append(
                    f'<path d="M{cx},{r_y - 5} H{cx + 46}" stroke="{BLUE}" stroke-width="{STROKE_SIGNAL}" stroke-dasharray="7 4" fill="none"/>'
                )
                parts.append(
                    f'<path transform="translate({cx + 26} {r_y - 5})" d="{ARROW_PATH_D}" fill="{BLUE}"/>'
                )
            elif key == "junction":
                parts.append(
                    f'<path d="M{cx},{r_y - 5} H{cx + 34} M{cx + 17},{r_y - 17} V{r_y + 7}" stroke="{PIPE}" stroke-width="{STROKE_SIGNAL}" fill="none"/>'
                )
                parts.append(
                    f'<circle cx="{cx + 17}" cy="{r_y - 5}" r="{JUNCTION_RADIUS}" fill="{PIPE}"/>'
                )
            elif key == "hop":
                parts.append(hop_legend_svg(round(cx + 24, 1), round(r_y - 5, 1), signal=False))
            elif key == "signal_hop":
                parts.append(hop_legend_svg(round(cx + 24, 1), round(r_y - 5, 1), signal=True))
            elif key == "open_valve":
                parts.append(symbol(cx + 18, r_y - 5, "gate", "open", variant))
            elif key == "closed_valve":
                parts.append(symbol(cx + 18, r_y - 5, "gate", "closed", variant))
            elif key == "check":
                parts.append(symbol(cx + 18, r_y - 5, "check", "open", variant, orientation="E"))
            parts.append(text(round(cx + iw, 1), r_y, label, lsize - 0.5))
            cx += iw + tw + cell_gap

    for idx, line in enumerate(legend_spec["note_lines"]):
        ny = y + legend_spec["note_y0"] + idx * legend_spec["note_line_step"]
        parts.append(text(28, ny, line, note_size, "start", "#354f5a"))

    per_row = legend_spec["per_row"]
    item_step = (panel_w - 40.0) / per_row
    for i, (kind, label, _, _) in enumerate(legend_spec["sym_cells"]):
        ix = 48.0 + (i % per_row) * item_step
        iy = y + legend_spec["sym_y0"] + (i // per_row) * legend_spec["sym_row_step"]
        parts.append(symbol(ix, iy, kind, "open", variant))
        parts.append(text(round(ix + 26, 1), round(iy + 6, 1), label, lsize - 0.5))

    parts.append("</g>")
    return "".join(parts)


def _strip_ns(tag):
    return tag.split("}", 1)[-1]


def _parse_translate_rotate(transform_str):
    m = re.match(
        r"translate\(\s*([-\d.]+)\s+([-\d.]+)\s*\)\s*rotate\(\s*([-\d.]+)\s*\)",
        transform_str or "",
    )
    if not m:
        return None
    return float(m.group(1)), float(m.group(2)), float(m.group(3))


def verify_svg_agreement(svg_bytes, graph):
    """Verify actual rendered SVG geometry, fills, dashes, transforms, text, dots, and hops against graph."""
    root = ET.fromstring(svg_bytes)
    for element in root.iter():
        if any(
            key in element.attrib
            for key in ("style", "opacity", "display", "visibility", "clip-path", "mask")
        ):
            raise ValueError("Unsupported SVG visibility/style override")
        if element.attrib.get("data-role") in ("node", "edge") and "transform" in element.attrib:
            raise ValueError("Unexpected semantic group transform")

    legend_els = [el for el in root.iter() if el.attrib.get("data-role") == "legend-only"]
    if len(legend_els) != 1:
        raise ValueError(f"Expected 1 legend-only group, found {len(legend_els)}")
    legend_ids = {id(child) for child in legend_els[0].iter()}

    seen_ids = set()
    dom_nodes = {}
    dom_edges = {}
    for el in root.iter():
        if id(el) in legend_ids:
            continue
        eid = el.attrib.get("id")
        role = el.attrib.get("data-role")
        if eid and role in ("node", "edge"):
            if eid in seen_ids:
                raise ValueError(f"Duplicate semantic SVG ID: {eid}")
            seen_ids.add(eid)
        if role == "node":
            dom_nodes[eid] = el
        elif role == "edge":
            dom_edges[eid] = el

    expected_node_ids = {n["id"] for n in graph["nodes"]}
    expected_edge_ids = {e["id"] for e in graph["edges"]}
    if set(dom_nodes.keys()) != expected_node_ids:
        raise ValueError(
            f"SVG node ID set mismatch: missing={expected_node_ids - set(dom_nodes.keys())}, "
            f"extra={set(dom_nodes.keys()) - expected_node_ids}"
        )
    if set(dom_edges.keys()) != expected_edge_ids:
        raise ValueError(
            f"SVG edge ID set mismatch: missing={expected_edge_ids - set(dom_edges.keys())}, "
            f"extra={set(dom_edges.keys()) - expected_edge_ids}"
        )

    for n in graph["nodes"]:
        nid = n["id"]
        el = dom_nodes[nid]
        if el.attrib.get("data-node-type") != n["type"] or el.attrib.get("data-tag") != n["tag"]:
            raise ValueError(f"SVG node metadata mismatch for {nid}")
        symbol_group = next(iter(el), None)
        cx, cy = n["center"]
        if symbol_group is None or symbol_group.attrib.get("transform") != f"translate({cx} {cy})":
            raise ValueError(f"Symbol position mismatch for {nid}")

        if n["type"] == "junction":
            circles = [c for c in el.iter() if _strip_ns(c.tag) == "circle"]
            if len(circles) != 1 or float(circles[0].attrib.get("r", "0")) != JUNCTION_RADIUS:
                raise ValueError(f"Junction {nid} missing visible dot circle")
            if circles[0].attrib.get("fill") != PIPE or any(
                k in circles[0].attrib for k in ("transform", "cx", "cy")
            ):
                raise ValueError(f"Junction {nid} dot geometry/fill mismatch")
            continue

        label_els = [t for t in el.iter() if t.attrib.get("data-role") == "label"]
        if "label_bbox" in n:
            if len(label_els) != 1 or (label_els[0].text or "") != n["tag"]:
                raise ValueError(f"Displayed label text mismatch on {nid}")

        if n["type"] in STATEFUL_VALVE_TYPES:
            paths = [p for p in el.iter() if _strip_ns(p.tag) == "path"]
            if not paths:
                raise ValueError(f"Valve {nid} missing bowtie path")
            expected_fill = PIPE if n["state"] == "closed" else PAPER
            actual_fill = paths[0].attrib.get("fill")
            if actual_fill != expected_fill:
                raise ValueError(
                    f"Valve {nid} visible fill '{actual_fill}' != '{expected_fill}' for state '{n['state']}'"
                )

        if n["type"] == "check":
            orient = n.get("orientation", "E")
            exp_angle = ORIENTATION_ANGLES[orient]
            rot_groups = [g for g in el.iter() if g.attrib.get("data-glyph-role") == "check"]
            if not rot_groups or f"rotate({exp_angle})" not in rot_groups[0].attrib.get("transform", ""):
                raise ValueError(f"Check valve {nid} visible rotation does not match orientation {orient}")

    for e in graph["edges"]:
        eid = e["id"]
        el = dom_edges[eid]
        epaths = [p for p in el.iter() if p.attrib.get("data-role") == "edge-path"]
        if len(epaths) != 1:
            raise ValueError(f"Edge {eid} missing edge-path")
        ep = epaths[0]
        d_str = ep.attrib.get("d", "")

        is_sig = e["type"] == "SIGNAL_LINE"
        exp_color = BLUE if is_sig else PIPE
        if ep.attrib.get("stroke") != exp_color:
            raise ValueError(f"Edge {eid} stroke '{ep.attrib.get('stroke')}' != '{exp_color}'")
        has_dash = bool(ep.attrib.get("stroke-dasharray"))
        if has_dash != is_sig:
            raise ValueError(f"Edge {eid} dasharray mismatch for type {e['type']}")
        if is_sig and ep.attrib.get("stroke-dasharray") != "7 4":
            raise ValueError(f"Edge {eid} dasharray mismatch")
        if float(ep.attrib.get("stroke-width", "0")) != (STROKE_SIGNAL if is_sig else STROKE_PROCESS):
            raise ValueError(f"Edge {eid} stroke width mismatch")

        p0, p1 = e["polyline"][0], e["polyline"][-1]
        if not d_str.startswith(f"M{p0[0]},{p0[1]}"):
            raise ValueError(f"Edge {eid} path start does not match {p0}")
        if not d_str.endswith(f"L{p1[0]},{p1[1]}"):
            raise ValueError(f"Edge {eid} path end does not match {p1}")

        jumping_here = [j for j in graph["jumps"] if j["jumping_edge"] == eid]
        sig_arcs = [p for p in el.iter() if p.attrib.get("data-role") == "signal-hop-arc"]
        if is_sig:
            if len(sig_arcs) != len(jumping_here):
                raise ValueError(
                    f"Signal edge {eid} rendered {len(sig_arcs)} continuous signal-hop-arcs, expected {len(jumping_here)}"
                )
            for sa, j in zip(sig_arcs, sorted(jumping_here, key=lambda x: x["position"][1])):
                if sa.attrib.get("stroke") != BLUE or sa.attrib.get("stroke-dasharray"):
                    raise ValueError(
                        f"Signal hop arc on {eid} must be continuous blue without dasharray"
                    )
                sd = sa.attrib.get("d", "")
                r = j.get("radius", HOP_RADIUS)
                ky = j["position"][1]
                if not re.search(rf"a{r},{r}\s+0\s+0,[01]\s+0,[-\d.]+", sd):
                    raise ValueError(
                        f"Signal hop arc on {eid} missing arc command for hop {j['id']}"
                    )
                if f"M{j['position'][0]},{ky + r}" not in d_str and f"M{j['position'][0]},{ky - r}" not in d_str:
                    raise ValueError(f"Signal edge {eid} dashed path does not break at hop {j['id']}")
        else:
            if sig_arcs:
                raise ValueError(f"Process edge {eid} should not contain signal-hop-arc elements")
            arc_matches = re.findall(r"a([\d.]+),([\d.]+)\s+0\s+0,([01])\s+0,([-\d.]+)", d_str)
            if len(arc_matches) != len(jumping_here):
                raise ValueError(
                    f"Edge {eid} rendered {len(arc_matches)} hop arcs, expected {len(jumping_here)}"
                )
            for j in jumping_here:
                r = j.get("radius", HOP_RADIUS)
                ky = j["position"][1]
                if f"V{ky - r}" not in d_str and f"V{ky + r}" not in d_str:
                    raise ValueError(f"Edge {eid} missing hop arc at y={ky}")

        under_here = [j for j in graph["jumps"] if eid in j["edges"] and j["jumping_edge"] != eid]
        for j in under_here:
            cx, cy = j["position"]
            gh = j.get("gap_half", HOP_GAP_HALF)
            if f"M{cx + gh},{cy}" not in d_str and f"M{cx - gh},{cy}" not in d_str:
                raise ValueError(f"Edge {eid} missing underpass break for hop {j['id']}")

        expected = ET.fromstring(line_art(e, graph["jumps"]))
        expected_path = next(p for p in expected if p.attrib.get("data-role") == "edge-path")
        expected_sig_arcs = [p for p in expected if p.attrib.get("data-role") == "signal-hop-arc"]
        if d_str != expected_path.attrib["d"] or ep.attrib.get("fill") != "none" or "transform" in ep.attrib:
            raise ValueError(f"Edge {eid} full path geometry mismatch")
        if is_sig:
            if len(sig_arcs) != len(expected_sig_arcs):
                raise ValueError(
                    f"Signal edge {eid} rendered {len(sig_arcs)} continuous signal-hop-arcs, expected {len(expected_sig_arcs)}"
                )
            for sa, exp_sa in zip(sig_arcs, expected_sig_arcs):
                if (
                    sa.attrib.get("d") != exp_sa.attrib.get("d")
                    or sa.attrib.get("fill") != "none"
                    or float(sa.attrib.get("stroke-width", "0")) != STROKE_SIGNAL
                    or "transform" in sa.attrib
                ):
                    raise ValueError(f"Signal hop arc geometry mismatch on {eid}")

        arrows = [p for p in el.iter() if p.attrib.get("data-role") == "arrow"]
        if len(arrows) != 1:
            raise ValueError(f"Edge {eid} missing arrow element")
        arr = arrows[0]
        if arr.attrib.get("d") != ARROW_PATH_D:
            raise ValueError(f"Edge {eid} arrow polygon mismatch")
        if arr.attrib.get("fill") != exp_color:
            raise ValueError(f"Edge {eid} arrow visible fill mismatch")
        parsed = _parse_translate_rotate(arr.attrib.get("transform", ""))
        if parsed is None:
            raise ValueError(f"Edge {eid} arrow missing valid translate/rotate transform")
        ax, ay, arot = parsed
        ex, ey = e["arrow"]["position"]
        erot = e["arrow"]["rotation"]
        if math.dist([ax, ay], [ex, ey]) > 0.2 or abs(arot - erot) > 0.2:
            raise ValueError(f"Edge {eid} arrow transform ({ax},{ay},{arot}) != ({ex},{ey},{erot})")
        if arr.attrib.get("transform") != f"translate({ex} {ey}) rotate({erot})":
            raise ValueError(f"Edge {eid} arrow transform contains unsupported operations")


def dump(value) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def _crossing_breakdown(graph):
    edges_by_id = {e["id"]: e for e in graph["edges"]}
    counts = {"process_process": 0, "process_signal": 0, "signal_signal": 0}
    for j in graph["jumps"]:
        t1 = edges_by_id[j["edges"][0]]["type"]
        t2 = edges_by_id[j["edges"][1]]["type"]
        if t1 == "PROCESS_PIPE" and t2 == "PROCESS_PIPE":
            counts["process_process"] += 1
        elif t1 == "SIGNAL_LINE" and t2 == "SIGNAL_LINE":
            counts["signal_signal"] += 1
        else:
            counts["process_signal"] += 1
    return counts


def _valve_breakdown(graph):
    open_manual = 0
    closed_manual = 0
    by_role = {}
    for n in graph["nodes"]:
        if n["type"] in MANUAL_VALVE_TYPES:
            st = n.get("state", "open")
            if st == "open":
                open_manual += 1
            else:
                closed_manual += 1
            role = n.get("role", "manual")
            by_role.setdefault(role, {"open": 0, "closed": 0})
            by_role[role][st] += 1
    return dict(open_manual=open_manual, closed_manual=closed_manual, by_role=by_role)


def assemble_svg_and_rasterize(
    g, tier: str, seed: int, variant: str, long_side_px: int | None = None
):
    """Assemble SVG bytes from a routed graph, verify SVG agreement, and rasterize to a single PNG."""
    family = g["composition"]["family"]
    w, h = g["viewBox"][2:]
    resolved_long_side = (
        int(long_side_px)
        if long_side_px is not None
        else int(
            g.get("long_side_px")
            or (g.get("visual_metrics") or {}).get("long_side_px")
            or RENDERER_LONG_SIDE_PX
        )
    )
    scale = resolved_long_side / max(w, h)
    width, height = round(w * scale), round(h * scale)
    font_size = g.get("font_size", 22.5)
    font, font_path, font_hash = resolve_font(font_size)
    font_family = font.getname()[0]
    font_data = base64.b64encode(Path(font_path).read_bytes()).decode("ascii")

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {w} {h}" font-family="{font_family}">',
        f'<defs><style>@font-face {{font-family:"{font_family}";src:url(data:font/ttf;base64,{font_data}) format("truetype");}}</style></defs>',
        '<rect width="100%" height="100%" fill="white"/>',
        text(28, 34, "VALVECHECK   /   PROCESS SCHEMATIC", 23),
        text(w - 28, 34, f"{tier.upper()}   /   {seed}   /   {family.upper()}", 19, "end"),
        f'<path d="M24 51 H{w - 24}" stroke="#8da2a9"/>',
    ]
    parts.extend(line_art(e, g["jumps"]) for e in g["edges"])
    for n in g["nodes"]:
        cx, cy = n["center"]
        state_attr = f' data-state="{n["state"]}"' if "state" in n else ""
        orient_attr = f' data-orientation="{n["orientation"]}"' if "orientation" in n else ""
        parts.append(
            f'<g id="{n["id"]}" data-role="node" data-node-type="{n["type"]}" '
            f'data-tag="{n["tag"]}"{state_attr}{orient_attr}>'
            + symbol(cx, cy, n["type"], n.get("state"), variant, orientation=n.get("orientation", "E"))
        )
        if "label_bbox" in n:
            lx, ly, lw, lh = n["label_bbox"]
            parts.append(
                text(
                    round(lx + lw / 2, 1),
                    round(ly + lh - 4, 1),
                    n["tag"],
                    font_size,
                    "middle",
                    PIPE,
                    f' data-role="label" data-node-id="{n["id"]}"',
                )
            )
        parts.append("</g>")
    parts.extend([legend(g["legend_y"], variant, g["legend_spec"]), "</svg>"])
    svg = "".join(parts).encode()

    verify_svg_agreement(svg, g)

    import resvg_py

    png = resvg_py.svg_to_bytes(
        svg_string=svg.decode(),
        skip_system_fonts=True,
        font_files=[font_path],
        font_family=font_family,
    )

    return dict(
        svg=svg,
        png=png,
        width=width,
        height=height,
        long_side_px=resolved_long_side,
        font_family=font_family,
        font_path=font_path,
        font_hash=font_hash,
        backend=RENDERER_BACKEND,
    )


def publish(
    g,
    instances,
    tier,
    seed,
    folder,
    snapshot,
    validation_report,
    retry_history,
    resolved_config,
    requested_family=None,
    allow_overwrite=True,
    diagram_id_override=None,
    counterfactual_meta=None,
    long_side_px: int | None = None,
    bundle_dir_override: Path | None = None,
):
    from valvecheck.dexpi.semantic import SEMANTIC_MAPPING_VERSION

    folder = Path(folder)
    family = g["composition"]["family"]
    name = diagram_id_override or f"pid_{tier}_{seed}"
    g["diagram_id"] = name
    w, h = g["viewBox"][2:]
    variant = resolved_config.get("symbol_style_variant", "tinted" if tier == "hard" else "standard")

    rendered = assemble_svg_and_rasterize(g, tier, seed, variant, long_side_px=long_side_px)
    svg = rendered["svg"]
    png = rendered["png"]
    width, height = rendered["width"], rendered["height"]
    resolved_long_side = rendered["long_side_px"]
    font_family = rendered["font_family"]
    font_hash = rendered["font_hash"]
    backend = rendered["backend"]

    bundle_dir = Path(bundle_dir_override) if bundle_dir_override is not None else (folder / name)
    artifacts_subdir = "artifacts"
    source_file = f"{artifacts_subdir}/{name}.dexpi.json"
    g["semantic_source"] = source_file
    files = {
        f"{name}.png": png,
        f"{artifacts_subdir}/{name}.svg": svg,
        f"{artifacts_subdir}/{name}.graph.json": dump(g),
        source_file: snapshot,
    }

    area = w * g["drawing_height"]
    density = {
        kind: round(
            sum(
                math.dist(a, b)
                for e in g["edges"]
                if e["type"] == kind
                for a, b in zip(e["polyline"], e["polyline"][1:])
            )
            / area
            * (max(w, h) / resolved_long_side),
            6,
        )
        for kind in ("PROCESS_PIPE", "SIGNAL_LINE")
    }

    motif_counts = dict(Counter(inst["name"] for inst in instances))
    split_j = sum(
        1
        for n in g["nodes"]
        if n["type"] == "junction"
        and sum(1 for e in g["edges"] if e["type"] == "PROCESS_PIPE" and e["source"] == n["id"]) > 1
    )
    merge_j = sum(
        1
        for n in g["nodes"]
        if n["type"] == "junction"
        and sum(1 for e in g["edges"] if e["type"] == "PROCESS_PIPE" and e["target"] == n["id"]) > 1
    )
    instruments = [n for n in g["nodes"] if n["type"] in INSTRUMENT_NODE_TYPES]
    controllers = [n for n in instruments if n["type"] == "controller"]

    achieved_knobs = dict(
        equipment_count=sum(n["type"] in EQUIPMENT_NODE_TYPES for n in g["nodes"]),
        total_node_count=len(g["nodes"]),
        motif_count=len(instances),
        crossing_count=len(g["jumps"]),
        line_density=round(sum(density.values()), 6),
        symbol_style_variant=variant,
        resolution=[width, height],
        scan_noise=None,
    )

    config_hash = hashlib.sha256(dump(resolved_config)).hexdigest()
    manifest = dict(
        schema_version=4,
        diagram_id=name,
        seed=seed,
        tier=tier,
        requested_family=requested_family,
        accepted_family=family,
        resolved_config=resolved_config,
        config_hash=config_hash,
        requested_knobs=g["composition"]["requested_knobs"],
        achieved_knobs=achieved_knobs,
        composition=dict(
            family=family,
            branch_nesting_depth=g["composition"]["branch_nesting_depth"],
            variants=g["composition"].get("variants", {}),
            motif_counts_by_type=motif_counts,
            split_junctions=split_j,
            merge_junctions=merge_j,
            source_count=len(g["sources"]),
            sink_count=len(g["sinks"]),
            instrument_count=len(instruments),
            controller_count=len(controllers),
        ),
        motifs_used=instances,
        valve_states=_valve_breakdown(g),
        crossings_by_type=_crossing_breakdown(g),
        density_by_edge_type=density,
        junction_count=len(g["junctions"]),
        visual_metrics=g["visual_metrics"],
        retry_history=retry_history,
        versions=dict(
            generator=GENERATOR_VERSION,
            renderer=RENDERER_VERSION,
            motif_library=MOTIF_LIBRARY_VERSION,
            symbol_library=SYMBOL_LIBRARY_VERSION,
            semantic_mapping=SEMANTIC_MAPPING_VERSION,
            pydexpi=metadata.version("pydexpi"),
            pillow=metadata.version("Pillow"),
            backend=backend,
            backend_version=metadata.version(backend),
            python=platform.python_version(),
        ),
        platform=platform.platform(),
        font=g["visual_metrics"]["font_identity"],
        font_sha256=g["visual_metrics"]["font_sha256"],
        font_rendering=dict(
            family=font_family,
            file_sha256=font_hash,
            system_fonts=False,
            svg_font_embedded=True,
        ),
        semantic_source=source_file,
        audits=dict(
            pydexpi_validation=validation_report,
            geometry_audit="passed",
            svg_visible_content_audit="passed",
            raster_review_status="pending_human_review",
        ),
        streams=[f"{seed}/{tier}/composition", f"{seed}/{tier}/tags"],
        artifacts={k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
    )
    if counterfactual_meta is not None:
        manifest["counterfactual"] = counterfactual_meta
    files[name + ".manifest.json"] = dump(manifest)

    bundle_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir = bundle_dir / artifacts_subdir
    existing_manifest = bundle_dir / (name + ".manifest.json")
    if existing_manifest.exists() and not allow_overwrite:
        raise FileExistsError(f"Refusing to overwrite existing accepted bundle: {existing_manifest}")

    with tempfile.TemporaryDirectory(dir=bundle_dir) as tmpdir:
        tmp_path = Path(tmpdir)
        for rel_path, data in files.items():
            dest_tmp = tmp_path / rel_path
            dest_tmp.parent.mkdir(parents=True, exist_ok=True)
            dest_tmp.write_bytes(data)
        for rel_path, expected_hash in manifest["artifacts"].items():
            actual_hash = hashlib.sha256((tmp_path / rel_path).read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                raise IOError(f"Staged hash verification failed for {rel_path}")
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        for rel_path in files:
            dest_final = bundle_dir / rel_path
            dest_final.parent.mkdir(parents=True, exist_ok=True)
            os.replace(tmp_path / rel_path, dest_final)

    return manifest
