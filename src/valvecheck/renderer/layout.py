"""Constrained grid placement, orthogonal A* routing, and reference-scale visual audit."""
from __future__ import annotations

import hashlib
import heapq
import math
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import networkx as nx
from PIL import ImageFont

from valvecheck.renderer.symbols import (
    ARROW_HALF_LEN,
    ARROW_HALF_W,
    HOP_GAP_HALF,
    HOP_RADIUS,
    INSTRUMENT_FONT_SIZE,
    JUNCTION_RADIUS,
    ORIENTATION_ANGLES,
    STROKE_PROCESS,
    STROKE_SIGNAL,
    SYMBOL_SPECS,
)

HEADER_HEIGHT = 56
MARGIN_X = 56
MARGIN_TOP = 30
MARGIN_BOTTOM = 16
NATIVE_LONG_SIDE = 2700
REF_LONG_SIDE = 1500
MIN_TEXT_REF_PX = 12.0
MIN_TEXT_NATIVE_PX = 15.0
MIN_STROKE_SEP_REF_PX = 6.0
MIN_LABEL_CLEAR_REF_PX = 4.0
MIN_ARROW_CLEAR_REF_PX = 4.0

LEGEND_NOTE_TEXT = (
    "Note: Arrows show nominal direction even when a closed valve blocks passage. "
    "TX = Transmitter (L: Level, F: Flow, T: Temp, P: Pressure); C = Indicating Controller."
)

LEGEND_ROW1_ITEMS = [
    ("process", "Process flow (dir.)"),
    ("signal", "Signal (no fluid)"),
    ("junction", "Joined pipes"),
    ("hop", "Process hop"),
    ("signal_hop", "Signal hop"),
    ("open_valve", "Open valve"),
    ("closed_valve", "Closed (blocks)"),
    ("check", "Check (1-way)"),
]

LEGEND_SYMBOL_ITEMS = [
    ("tank", "Tank"),
    ("vessel", "Vessel"),
    ("pump", "Pump"),
    ("exchanger", "Exchanger"),
    ("gate", "Gate valve"),
    ("ball", "Ball valve"),
    ("control", "Control valve"),
    ("relief", "Relief valve"),
    ("vent", "Vent to atm."),
    ("level", "Level TX (LT)"),
    ("flow", "Flow TX (FT)"),
    ("temperature", "Temp TX (TT)"),
    ("pressure", "Press TX (PT)"),
    ("controller", "Controller (C)"),
]


class LayoutValidationError(ValueError):
    """Raised when a routed diagram violates structural or visual acceptance rules."""


@lru_cache(maxsize=32)
def resolve_font(size):
    """Load exact TrueType font used by SVG renderer, or fail if unavailable."""
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/msttcorefonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for path in candidates:
        if path.exists():
            try:
                font = ImageFont.truetype(str(path), int(round(size)))
                return font, str(path), hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                continue
    # Fallback to name lookup if standard path differs
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(name, int(round(size)))
            fpath = Path(font.path)
            fhash = hashlib.sha256(fpath.read_bytes()).hexdigest() if fpath.exists() else None
            return font, str(font.path), fhash
        except OSError:
            continue
    raise LayoutValidationError("Exact TrueType font unavailable; cannot verify rendered text metrics")


def measure_text(text, font_size):
    """Return (width, cap_height, full_height, font_path, font_sha256) in viewBox units."""
    font, font_path, font_hash = resolve_font(font_size)
    bx0, by0, bx1, by1 = font.getbbox(text)
    _, cy0, _, cy1 = font.getbbox("HX")
    return float(bx1 - bx0), float(cy1 - cy0), float(by1 - by0), font_path, font_hash


def _edge_stroke(edge_type):
    return STROKE_SIGNAL if edge_type == "SIGNAL_LINE" else STROKE_PROCESS


def anchor(node, side):
    cx, cy = node["center"]
    ox, oy = SYMBOL_SPECS[node["type"]]["ports"][side]
    return [round(cx + ox, 2), round(cy + oy, 2)]


def _boxes_overlap(a, b, pad=0.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw + pad <= bx
        or bx + bw + pad <= ax
        or ay + ah + pad <= by
        or by + bh + pad <= ay
    )


def _box_gap(a, b):
    """Exact minimum axis-aligned gap between two boxes (negative means overlap)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    dx = max(bx - (ax + aw), ax - (bx + bw), 0.0)
    dy = max(by - (ay + ah), ay - (by + bh), 0.0)
    if dx == 0.0 and dy == 0.0:
        ox = min(ax + aw, bx + bw) - max(ax, bx)
        oy = min(ay + ah, by + bh) - max(ay, by)
        return -min(ox, oy)
    return math.hypot(dx, dy)


def _seg_box_gap(p, q, box):
    """Exact Euclidean distance from orthogonal segment pq to axis-aligned box (negative if intersecting)."""
    bx, by, bw, bh = box
    x0, x1 = min(p[0], q[0]), max(p[0], q[0])
    y0, y1 = min(p[1], q[1]), max(p[1], q[1])
    dx = max(bx - x1, x0 - (bx + bw), 0.0)
    dy = max(by - y1, y0 - (by + bh), 0.0)
    if dx == 0.0 and dy == 0.0:
        ox = min(x1, bx + bw) - max(x0, bx)
        oy = min(y1, by + bh) - max(y0, by)
        return -min(ox, oy)
    return math.hypot(dx, dy)


def _seg_hits_box(p, q, box, pad=0.0):
    return _seg_box_gap(p, q, box) <= pad


def _parallel_gap(a, b, c, d):
    """If segments ab and cd are both horizontal or both vertical and overlap in span, return (centerline_gap, overlap_len)."""
    if abs(a[1] - b[1]) < 1e-6 and abs(c[1] - d[1]) < 1e-6:
        ax0, ax1 = min(a[0], b[0]), max(a[0], b[0])
        cx0, cx1 = min(c[0], d[0]), max(c[0], d[0])
        ov = min(ax1, cx1) - max(ax0, cx0)
        if ov >= -1e-6:
            return abs(a[1] - c[1]), ov
    elif abs(a[0] - b[0]) < 1e-6 and abs(c[0] - d[0]) < 1e-6:
        ay0, ay1 = min(a[1], b[1]), max(a[1], b[1])
        cy0, cy1 = min(c[1], d[1]), max(c[1], d[1])
        ov = min(ay1, cy1) - max(ay0, cy0)
        if ov >= -1e-6:
            return abs(a[0] - c[0]), ov
    return None


def _wrap_note_lines(text, font_size, max_width):
    words = text.split()
    lines = []
    cur = []
    for w in words:
        cand = " ".join([*cur, w])
        tw, _, _, _, _ = measure_text(cand, font_size)
        if cur and tw > max_width:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def compute_legend_layout(width, font_size, used_node_types=None):
    """Compute exact cell widths, wrapped rows/note lines, and required legend height from actual font metrics."""
    lsize = max(18.5, font_size - 1.0)
    note_size = max(18.5, font_size - 1.5)
    panel_w = width - 24.0
    title_w, _, _, _, _ = measure_text("LEGEND", lsize)

    icon_widths = {
        "process": 52.0,
        "signal": 52.0,
        "junction": 38.0,
        "hop": 54.0,
        "signal_hop": 54.0,
        "open_valve": 38.0,
        "closed_valve": 38.0,
        "check": 38.0,
    }
    row1_cells = []
    for key, label in LEGEND_ROW1_ITEMS:
        tw, _, _, _, _ = measure_text(label, lsize - 0.5)
        row1_cells.append((key, label, icon_widths[key], tw))

    r1_rows = []
    cur_row = []
    cur_x = 28.0 + title_w + 22.0
    max_x = panel_w - 8.0
    cell_gap = 20.0
    for cell in row1_cells:
        need = cell[2] + cell[3]
        if cur_row and cur_x + need > max_x:
            r1_rows.append(cur_row)
            cur_row = [cell]
            cur_x = 28.0 + need + cell_gap
        else:
            cur_row.append(cell)
            cur_x += need + cell_gap
    if cur_row:
        r1_rows.append(cur_row)

    r1_row_step = 30.0
    note_y0 = 26.0 + len(r1_rows) * r1_row_step + 4.0
    note_lines = _wrap_note_lines(LEGEND_NOTE_TEXT, note_size, panel_w - 36.0)
    _, _, note_full_h, _, _ = measure_text("HX", note_size)
    note_line_step = max(22.0, note_full_h + 4.0)

    sym_items = [
        (k, lbl)
        for k, lbl in LEGEND_SYMBOL_ITEMS
        if used_node_types is None or k in used_node_types
    ]
    sym_cells = []
    for key, label in sym_items:
        tw, _, _, _, _ = measure_text(label, lsize - 0.5)
        sym_cells.append((key, label, 44.0, tw))

    per_row = 7
    num_sym_rows = max(1, math.ceil(len(sym_cells) / per_row))
    sym_row_step = 46.0
    sym_y0 = note_y0 + len(note_lines) * note_line_step + 22.0
    panel_h = sym_y0 + (num_sym_rows - 1) * sym_row_step + 34.0
    return dict(
        lsize=lsize,
        note_size=note_size,
        panel_w=panel_w,
        panel_h=round(panel_h, 1),
        title_w=title_w,
        r1_rows=r1_rows,
        r1_row_step=r1_row_step,
        note_lines=note_lines,
        note_y0=note_y0,
        note_line_step=note_line_step,
        sym_y0=sym_y0,
        sym_row_step=sym_row_step,
        sym_cells=sym_cells,
        per_row=per_row,
        legend_total_height=round(panel_h + 14.0, 1),
    )


def _place_label(node, all_node_bboxes, used_label_bboxes, font_size, occupied_ports, pad_vb, bounds):
    x, y, w, h = node["bbox"]
    cx, cy = x + w / 2, y + h / 2
    tw, _, th, _, _ = measure_text(node["tag"], font_size)
    lw = max(tw + 6.0, 24.0)
    lh = max(th + 6.0, 18.0)

    port_stubs = []
    for side in occupied_ports:
        px, py = anchor(node, side)
        if side == "E":
            port_stubs.append([px, py - 8.0, 22.0, 16.0])
        elif side == "W":
            port_stubs.append([px - 22.0, py - 8.0, 22.0, 16.0])
        elif side == "S":
            port_stubs.append([px - 8.0, py, 16.0, 22.0])
        elif side == "N":
            port_stubs.append([px - 8.0, py - 22.0, 16.0, 22.0])

    if node["type"] in ("flow", "controller", "level", "temperature", "pressure"):
        order = ["N", "S", "E", "W"]
    else:
        order = ["S", "N", "E", "W"]

    free_order = [s for s in order if s not in occupied_ports] + [
        s for s in order if s in occupied_ports
    ]

    min_x, min_y, max_x, max_y = bounds
    for side in free_order:
        if side == "S":
            cand = [cx - lw / 2, y + h + pad_vb + 3.0, lw, lh]
        elif side == "N":
            cand = [cx - lw / 2, y - lh - pad_vb - 3.0, lw, lh]
        elif side == "E":
            cand = [x + w + pad_vb + 4.0, cy - lh / 2, lw, lh]
        else:
            cand = [x - lw - pad_vb - 4.0, cy - lh / 2, lw, lh]

        if cand[0] < min_x or cand[1] < min_y or cand[0] + lw > max_x or cand[1] + lh > max_y:
            continue
        if any(_boxes_overlap(cand, nb, pad=pad_vb + 1.0) for nb in all_node_bboxes):
            continue
        if any(_boxes_overlap(cand, lb, pad=pad_vb + 1.0) for lb in used_label_bboxes):
            continue
        if any(_boxes_overlap(cand, sb, pad=pad_vb + 1.0) for sb in port_stubs):
            continue
        return cand

    return [cx - lw / 2, y + h + pad_vb + 3.0, lw, lh]


def _simplify_polyline(pts):
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    for p in pts[1:]:
        if p == out[-1]:
            continue
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if (abs(a[0] - b[0]) < 1e-6 and abs(b[0] - p[0]) < 1e-6) or (
                abs(a[1] - b[1]) < 1e-6 and abs(b[1] - p[1]) < 1e-6
            ):
                out[-1] = p
                continue
        out.append(p)
    return out


def _route_orthogonal_astar(
    p0, p1, start_side, end_side, obstacles, existing_segments, bounds, min_sep_centerline, obs_pad=5.0, stub=16.0
):
    """Deterministic grid A* for orthogonal routing between port anchors."""
    dirs = {"E": (1, 0), "W": (-1, 0), "N": (0, -1), "S": (0, 1)}
    dx0, dy0 = dirs[start_side]
    dx1, dy1 = dirs[end_side]
    s0 = (round(p0[0] + dx0 * stub, 1), round(p0[1] + dy0 * stub, 1))
    s1 = (round(p1[0] + dx1 * stub, 1), round(p1[1] + dy1 * stub, 1))
    p0r = (round(p0[0], 1), round(p0[1], 1))
    p1r = (round(p1[0], 1), round(p1[1], 1))

    if (abs(p0r[0] - p1r[0]) < 1e-6 or abs(p0r[1] - p1r[1]) < 1e-6) and (
        (
            abs(p0r[1] - p1r[1]) < 1e-6
            and (
                (start_side == "E" and end_side == "W" and p1r[0] > p0r[0])
                or (start_side == "W" and end_side == "E" and p1r[0] < p0r[0])
            )
        )
        or (
            abs(p0r[0] - p1r[0]) < 1e-6
            and (
                (start_side == "S" and end_side == "N" and p1r[1] > p0r[1])
                or (start_side == "N" and end_side == "S" and p1r[1] < p0r[1])
            )
        )
    ):
        if not any(_seg_hits_box(p0r, p1r, box, pad=obs_pad) for box in obstacles):
            ok_sep = True
            for ea, eb in existing_segments:
                pg = _parallel_gap(p0r, p1r, ea, eb)
                if pg is not None and (pg[0] > 1e-6 or pg[1] > 1e-6) and pg[0] < min_sep_centerline:
                    ok_sep = False
                    break
            if ok_sep:
                return [list(p0r), list(p1r)]

    min_x, min_y, max_x, max_y = bounds
    xs = {s0[0], s1[0], round((s0[0] + s1[0]) / 2, 1)}
    ys = {s0[1], s1[1], round((s0[1] + s1[1]) / 2, 1)}
    for bx, by, bw, bh in obstacles:
        for pad in (12.0, 24.0):
            if min_x <= bx - pad <= max_x:
                xs.add(round(bx - pad, 1))
            if min_x <= bx + bw + pad <= max_x:
                xs.add(round(bx + bw + pad, 1))
            if min_y <= by - pad <= max_y:
                ys.add(round(by - pad, 1))
            if min_y <= by + bh + pad <= max_y:
                ys.add(round(by + bh + pad, 1))
    for ea, eb in existing_segments:
        if abs(ea[0] - eb[0]) < 1e-6:
            for off in (-min_sep_centerline - 2, min_sep_centerline + 2):
                nx_val = round(ea[0] + off, 1)
                if min_x <= nx_val <= max_x:
                    xs.add(nx_val)
        if abs(ea[1] - eb[1]) < 1e-6:
            for off in (-min_sep_centerline - 2, min_sep_centerline + 2):
                ny_val = round(ea[1] + off, 1)
                if min_y <= ny_val <= max_y:
                    ys.add(ny_val)

    def _dedup_grid(vals, must_keep):
        out = []
        for v in sorted(vals):
            if v in must_keep or not out or abs(v - out[-1]) >= 5.0:
                out.append(v)
        return sorted(set(out) | must_keep)

    xs_base = _dedup_grid(xs, {s0[0], s1[0]})
    ys_base = _dedup_grid(ys, {s0[1], s1[1]})
    for a, b in zip(xs_base, xs_base[1:]):
        if b - a > 32.0:
            xs.add(round((a + b) / 2, 1))
    for a, b in zip(ys_base, ys_base[1:]):
        if b - a > 32.0:
            ys.add(round((a + b) / 2, 1))
    xs = _dedup_grid(xs, {s0[0], s1[0]})
    ys = _dedup_grid(ys, {s0[1], s1[1]})
    x_idx = {v: i for i, v in enumerate(xs)}
    y_idx = {v: i for i, v in enumerate(ys)}
    start_ij = (x_idx[s0[0]], y_idx[s0[1]])
    goal_ij = (x_idx[s1[0]], y_idx[s1[1]])

    pq = [(abs(s0[0] - s1[0]) + abs(s0[1] - s1[1]), 0.0, start_ij[0], start_ij[1], -1, [s0])]
    best = {}
    pops = 0

    while pq and pops < 15000:
        pops += 1
        _, g_cost, i, j, last_ax, path = heapq.heappop(pq)
        state = (i, j, last_ax)
        if state in best and best[state] <= g_cost:
            continue
        best[state] = g_cost
        if (i, j) == goal_ij:
            return _simplify_polyline([list(p0r), *[list(pt) for pt in path], list(p1r)])

        cur = (xs[i], ys[j])
        neighbors = []
        if i > 0:
            neighbors.append((i - 1, j, 0))
        if i + 1 < len(xs):
            neighbors.append((i + 1, j, 0))
        if j > 0:
            neighbors.append((i, j - 1, 1))
        if j + 1 < len(ys):
            neighbors.append((i, j + 1, 1))

        for ni, nj, ax in neighbors:
            nxt = (xs[ni], ys[nj])
            if any(_seg_hits_box(cur, nxt, box, pad=obs_pad) for box in obstacles):
                continue
            seg_len = abs(nxt[0] - cur[0]) + abs(nxt[1] - cur[1])
            penalty = 0.0
            bad_parallel = False
            for ea, eb in existing_segments:
                pg = _parallel_gap(cur, nxt, ea, eb)
                if pg is not None and (pg[0] > 1e-6 or pg[1] > 1e-6) and pg[0] < min_sep_centerline:
                    bad_parallel = True
                    break
                if ax == 0 and abs(ea[0] - eb[0]) < 1e-6:
                    if min(cur[0], nxt[0]) < ea[0] < max(cur[0], nxt[0]) and min(ea[1], eb[1]) < cur[1] < max(ea[1], eb[1]):
                        penalty += 35.0
                elif ax == 1 and abs(ea[1] - eb[1]) < 1e-6:
                    if min(cur[1], nxt[1]) < ea[1] < max(cur[1], nxt[1]) and min(ea[0], eb[0]) < cur[0] < max(ea[0], eb[0]):
                        penalty += 35.0
            if bad_parallel:
                continue
            for k in range(len(path) - 2):
                pg = _parallel_gap(cur, nxt, path[k], path[k + 1])
                if pg is not None and pg[0] < min_sep_centerline:
                    bad_parallel = True
                    break
            if bad_parallel:
                continue
            bend_cost = 45.0 if (last_ax != -1 and last_ax != ax) else 0.0
            ng = g_cost + seg_len + bend_cost + penalty
            nstate = (ni, nj, ax)
            if nstate in best and best[nstate] <= ng:
                continue
            h = abs(nxt[0] - s1[0]) + abs(nxt[1] - s1[1])
            heapq.heappush(pq, (ng + h, ng, ni, nj, ax, path + [nxt]))

    mid_x = round((s0[0] + s1[0]) / 2, 1)
    return _simplify_polyline([list(p0r), list(s0), [mid_x, s0[1]], [mid_x, s1[1]], list(s1), list(p1r)])


def _arrow_bbox(pos, angle):
    cx, cy = pos
    if abs(angle) < 1.0 or abs(abs(angle) - 180.0) < 1.0:
        hw, hh = ARROW_HALF_LEN, ARROW_HALF_W
    else:
        hw, hh = ARROW_HALF_W, ARROW_HALF_LEN
    return [cx - hw, cy - hh, 2 * hw, 2 * hh]


def _arrow_is_valid(center, angle, edge, all_edges, nodes_by_id, jumps, clear_vb):
    abox = _arrow_bbox(center, angle)
    for n in nodes_by_id.values():
        if n["type"] == "junction":
            jbox = [
                n["center"][0] - JUNCTION_RADIUS,
                n["center"][1] - JUNCTION_RADIUS,
                2 * JUNCTION_RADIUS,
                2 * JUNCTION_RADIUS,
            ]
            if _boxes_overlap(abox, jbox, pad=clear_vb):
                return False
        else:
            if _boxes_overlap(abox, n["bbox"], pad=clear_vb):
                return False
        if "label_bbox" in n and _boxes_overlap(abox, n["label_bbox"], pad=clear_vb):
            return False

    for j in jumps:
        jx, jy = j["position"]
        r = j.get("radius", HOP_RADIUS)
        hbox = [jx - HOP_GAP_HALF, jy - r - 2.0, 2 * HOP_GAP_HALF, 2 * r + 4.0]
        if _boxes_overlap(abox, hbox, pad=clear_vb):
            return False

    pts = edge["polyline"]
    for pt in pts:
        if math.dist(center, pt) < ARROW_HALF_LEN + clear_vb:
            return False
    for oe in all_edges:
        if oe["id"] == edge["id"]:
            continue
        sw = _edge_stroke(oe["type"]) / 2.0
        for a, b in zip(oe["polyline"], oe["polyline"][1:]):
            if _seg_hits_box(a, b, abox, pad=clear_vb + sw):
                return False
    return True


def _compute_arrow(edge, jumps, nodes_by_id, all_edges, clear_vb):
    points = edge["polyline"]
    segments = list(zip(points, points[1:]))
    candidates = []
    min_run = 2 * ARROW_HALF_LEN + 2 * clear_vb

    for seg_idx, (a, b) in enumerate(segments):
        axis = int(abs(a[0] - b[0]) < 1e-6)
        lo, hi = sorted((a[axis], b[axis]))
        cuts = sorted(
            j["position"][axis]
            for j in jumps
            if edge["id"] in j["edges"]
            and abs(j["position"][1 - axis] - a[1 - axis]) < 1e-6
            and lo < j["position"][axis] < hi
        )
        pts = [lo, *cuts, hi]
        angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        for l, r in zip(pts, pts[1:]):
            if r - l < min_run:
                continue
            for frac in (0.5, 0.35, 0.65):
                center = list(a)
                center[axis] = l + (r - l) * frac
                if _arrow_is_valid(center, angle, edge, all_edges, nodes_by_id, jumps, clear_vb):
                    score = (r - l) + (12.0 if axis == 0 else 0.0) - abs(frac - 0.5) * 10.0
                    candidates.append((score, center, angle, seg_idx))

    if not candidates:
        raise LayoutValidationError(f"No valid unobstructed arrow placement on edge {edge['id']}")
    _, (u, v), angle, seg_idx = max(candidates, key=lambda item: item[0])
    edge["arrow"] = dict(
        position=[round(u, 2), round(v, 2)],
        rotation=round(angle, 2),
        segment_index=seg_idx,
    )


def layout(
    nodes,
    edges,
    positions,
    routes,
    instances,
    composition_meta,
    col_pitch=108.0,
    lane_pitch=108.0,
    font_size=22.5,
):
    if nodes.keys() != positions.keys() or {e["id"] for e in edges} != routes.keys():
        raise LayoutValidationError("DEXPI objects and layout hints do not match")

    cols = [p["col"] for p in positions.values()]
    lanes = [p["lane"] for p in positions.values()]
    min_col, max_col = min(cols), max(cols)
    min_lane, max_lane = min(lanes), max(lanes)

    used_types = {n["type"] for n in nodes.values() if n["type"] != "junction"}
    top_pad = HEADER_HEIGHT + MARGIN_TOP + 34.0
    width = max(1450.0, round((max_col - min_col) * col_pitch + 2 * MARGIN_X + 120.0, 1))
    legend_spec = compute_legend_layout(width, font_size, used_node_types=used_types)

    drawing_height = round((max_lane - min_lane) * lane_pitch + 150.0, 1)
    legend_y = HEADER_HEIGHT + MARGIN_TOP + drawing_height
    height = round(legend_y + legend_spec["legend_total_height"] + MARGIN_BOTTOM, 1)

    for n in nodes.values():
        pos = positions[n["id"]]
        kind = n["type"]
        if kind not in SYMBOL_SPECS:
            raise LayoutValidationError(f"Unsupported node symbol kind: {kind}")
        ox, oy, w, h = SYMBOL_SPECS[kind]["offset"]
        cx = round(MARGIN_X + 50.0 + (pos["col"] - min_col) * col_pitch, 1)
        cy = round(top_pad + (pos["lane"] - min_lane) * lane_pitch, 1)
        n.update(
            motif_instance_id=pos["motif_id"],
            role=pos.get("role", ""),
            center=[cx, cy],
            bbox=[round(cx + ox, 1), round(cy + oy, 1), w, h],
            ports={},
        )

    node_ports = {nid: set() for nid in nodes}
    for edge in edges:
        r = routes[edge["id"]]
        node_ports[edge["source"]].add(r["start"])
        node_ports[edge["target"]].add(r["end"])

    ref_scale = REF_LONG_SIDE / max(width, height)
    min_sep_centerline = (MIN_STROKE_SEP_REF_PX / ref_scale) + STROKE_PROCESS
    label_pad_vb = MIN_LABEL_CLEAR_REF_PX / ref_scale
    bounds = (12.0, HEADER_HEIGHT + 8.0, width - 12.0, legend_y - 8.0)

    all_node_bboxes = [n["bbox"] for n in nodes.values() if n["type"] != "junction"]
    used_label_bboxes = []
    for n in nodes.values():
        if n["type"] != "junction":
            lb = _place_label(
                n, all_node_bboxes, used_label_bboxes, font_size, node_ports[n["id"]], label_pad_vb, bounds
            )
            n["label_bbox"] = [round(v, 1) for v in lb]
            used_label_bboxes.append(n["label_bbox"])

    def _edge_priority(e):
        r = routes[e["id"]]
        a, b = nodes[e["source"]], nodes[e["target"]]
        pa, pb = anchor(a, r["start"]), anchor(b, r["end"])
        aligned = (abs(pa[0] - pb[0]) < 1e-3) or (abs(pa[1] - pb[1]) < 1e-3)
        return (1 if e["type"] == "SIGNAL_LINE" else 0, 0 if aligned else 1, e["id"])

    existing_segments = []
    process = nx.DiGraph()

    for edge in sorted(edges, key=_edge_priority):
        r = routes[edge["id"]]
        start, end = r["start"], r["end"]
        a, b = nodes[edge["source"]], nodes[edge["target"]]
        for n, side, role in [(a, start, "output"), (b, end, "input")]:
            if side in n["ports"]:
                raise LayoutValidationError(f"Port already occupied: {n['tag']}:{side}")
            n["ports"][side] = dict(type=edge["type"], role=role, position=anchor(n, side))

        obstacles = [
            n["bbox"]
            for n in nodes.values()
            if n["type"] != "junction" and n["id"] not in (a["id"], b["id"])
        ] + [n["label_bbox"] for n in nodes.values() if "label_bbox" in n]

        poly = _route_orthogonal_astar(
            anchor(a, start),
            anchor(b, end),
            start,
            end,
            obstacles,
            existing_segments,
            bounds,
            min_sep_centerline=min_sep_centerline,
            obs_pad=label_pad_vb + _edge_stroke(edge["type"]) / 2.0 + 1.0,
            stub=16.0,
        )
        edge.update(
            source_port=start,
            target_port=end,
            direction="source_to_target",
            role=r.get("role", ""),
            polyline=poly,
        )
        for p, q in zip(poly, poly[1:]):
            existing_segments.append((tuple(p), tuple(q)))

        if edge["type"] == "PROCESS_PIPE":
            if (edge["source_node"], edge["target_node"]) != (
                f"{a['id']}-port-{start}",
                f"{b['id']}-port-{end}",
            ):
                raise LayoutValidationError(f"Layout port differs from DEXPI on {edge['id']}")
            process.add_edge(a["id"], b["id"])
            if a["type"] == "check":
                if start not in ORIENTATION_ANGLES:
                    raise LayoutValidationError(f"Unsupported check orientation {start} on {a['id']}")
                a["orientation"] = start

    declared_sources = sorted(n["id"] for n in nodes.values() if n.get("boundary") == "source")
    declared_sinks = sorted(n["id"] for n in nodes.values() if n.get("boundary") == "sink")

    graph = dict(
        schema_version=4,
        nodes=list(nodes.values()),
        edges=sorted(edges, key=lambda e: e["id"]),
        source=declared_sources[0] if declared_sources else None,
        sources=declared_sources,
        sinks=declared_sinks,
        viewBox=[0, 0, width, height],
        drawing_height=drawing_height,
        legend_y=legend_y,
        legend_spec=legend_spec,
        font_size=font_size,
        composition=composition_meta,
        junctions=[],
        jumps=[],
    )
    metrics = audit(graph, nodes)
    graph["visual_metrics"] = metrics
    return graph


def _segments_cross_perpendicular(a, b, c, d):
    """If orthogonal segments ab and cd intersect perpendicularly, return (hx0, hx1, hy, vx, vy0, vy1, he_is_ab)."""
    if abs(a[1] - b[1]) < 1e-6 and abs(c[0] - d[0]) < 1e-6:
        hx0, hx1, hy = min(a[0], b[0]), max(a[0], b[0]), a[1]
        vx, vy0, vy1 = c[0], min(c[1], d[1]), max(c[1], d[1])
        if hx0 - 1e-6 <= vx <= hx1 + 1e-6 and vy0 - 1e-6 <= hy <= vy1 + 1e-6:
            return hx0, hx1, hy, vx, vy0, vy1, True
    elif abs(a[0] - b[0]) < 1e-6 and abs(c[1] - d[1]) < 1e-6:
        hx0, hx1, hy = min(c[0], d[0]), max(c[0], d[0]), c[1]
        vx, vy0, vy1 = a[0], min(a[1], b[1]), max(a[1], b[1])
        if hx0 - 1e-6 <= vx <= hx1 + 1e-6 and vy0 - 1e-6 <= hy <= vy1 + 1e-6:
            return hx0, hx1, hy, vx, vy0, vy1, False
    return None


def audit(g, nodes_by_id=None):
    """Strict structural, semantic-boundary, and stroke-aware reference-scale visual acceptance gate."""
    if nodes_by_id is None:
        nodes_by_id = {n["id"]: n for n in g["nodes"]}

    process = nx.DiGraph()
    for e in g["edges"]:
        if e["type"] == "PROCESS_PIPE":
            process.add_edge(e["source"], e["target"])

    declared_sources = set(g.get("sources") or [])
    declared_sinks = set(g.get("sinks") or [])
    if not declared_sources or not declared_sinks:
        raise LayoutValidationError("Diagram must declare explicit semantic sources and sinks")
    if not nx.is_directed_acyclic_graph(process):
        raise LayoutValidationError("Process graph contains a cycle")

    inferred_sources = {n for n in process if process.in_degree(n) == 0}
    inferred_sinks = {n for n in process if process.out_degree(n) == 0}
    if inferred_sources != declared_sources:
        raise LayoutValidationError(
            f"Declared sources {sorted(declared_sources)} != graph zero-indegree {sorted(inferred_sources)}"
        )
    if inferred_sinks != declared_sinks:
        raise LayoutValidationError(
            f"Declared sinks {sorted(declared_sinks)} != graph zero-outdegree {sorted(inferred_sinks)}"
        )

    for n in nodes_by_id.values():
        if n["type"] not in ("level", "flow", "temperature", "pressure", "controller"):
            if n["id"] not in process:
                raise LayoutValidationError(f"Process node {n['id']} is disconnected from process network")

    for n in process:
        if not any(nx.has_path(process, s, n) for s in declared_sources):
            raise LayoutValidationError(f"Node {n} is not reachable from any declared source")
        if not any(nx.has_path(process, n, t) for t in declared_sinks):
            raise LayoutValidationError(f"Node {n} cannot reach any declared sink")

    g["junctions"] = []
    for n in g["nodes"]:
        nid = n["id"]
        if n["type"] == "pump":
            if process.in_degree(nid) != 1 or process.out_degree(nid) != 1:
                raise LayoutValidationError(f"Pump {nid} must have 1 suction and 1 discharge")
        if n["type"] == "control":
            has_ctrl = any(
                e["target"] == nid
                and nodes_by_id[e["source"]]["type"] == "controller"
                and e["type"] == "SIGNAL_LINE"
                for e in g["edges"]
            )
            if not has_ctrl:
                raise LayoutValidationError(f"Control valve {nid} missing controller signal")
        if n["type"] == "relief":
            succ = set(process.successors(nid))
            if not succ:
                raise LayoutValidationError(f"Relief valve {nid} has no discharge outlet")
            if not (succ <= declared_sinks) or not all(nodes_by_id[s]["type"] in ("vent", "tank") for s in succ):
                raise LayoutValidationError(f"Relief valve {nid} must discharge to a declared vent/tank sink")
        if n["type"] in ("level", "flow", "temperature", "pressure", "controller"):
            has_sig = any(e["type"] == "SIGNAL_LINE" and nid in (e["source"], e["target"]) for e in g["edges"])
            if not has_sig:
                raise LayoutValidationError(f"Instrument {nid} is not connected to any signal line")
        if n["type"] == "junction":
            inc = [e["id"] for e in g["edges"] if nid in (e["source"], e["target"])]
            if len(inc) < 3:
                raise LayoutValidationError(f"Junction {nid} has fewer than 3 incident edges")
            g["junctions"].append(dict(node=nid, position=n["center"], radius=JUNCTION_RADIUS, edges=inc))

    w, h = g["viewBox"][2], g["viewBox"][3]
    ref_scale = REF_LONG_SIDE / max(w, h)
    native_scale = NATIVE_LONG_SIDE / max(w, h)

    font_size = g.get("font_size", 22.5)
    _, tag_cap_h, _, font_path, font_hash = measure_text("HX-101", font_size)
    _, inst_cap_h, _, _, _ = measure_text("F", INSTRUMENT_FONT_SIZE)
    legend_spec = g.get("legend_spec") or compute_legend_layout(w, font_size)
    _, leg_cap_h, _, _, _ = measure_text("Process flow", legend_spec["lsize"] - 0.5)
    _, note_cap_h, _, _, _ = measure_text("Note", legend_spec["note_size"])
    _, title_cap_h, _, _, _ = measure_text("VALVECHECK", 23.0)

    min_cap_vb = min(tag_cap_h, inst_cap_h, leg_cap_h, note_cap_h, title_cap_h)
    min_text_ref = min_cap_vb * ref_scale
    min_text_native = min_cap_vb * native_scale
    if min_text_ref < MIN_TEXT_REF_PX:
        raise LayoutValidationError(
            f"Minimum text cap-height {min_text_ref:.2f}px < {MIN_TEXT_REF_PX}px at 1500px scale"
        )
    if min_text_native < MIN_TEXT_NATIVE_PX:
        raise LayoutValidationError(
            f"Minimum text cap-height {min_text_native:.2f}px < {MIN_TEXT_NATIVE_PX}px at native scale"
        )

    for row in legend_spec["r1_rows"]:
        row_need = sum(iw + tw + 16.0 for _, _, iw, tw in row)
        if row_need > legend_spec["panel_w"] - 16.0:
            raise LayoutValidationError("Legend convention row exceeds panel width")

    segments = []
    for e in g["edges"]:
        pts = e["polyline"]
        if len(pts) < 2:
            raise LayoutValidationError(f"Edge {e['id']} has fewer than 2 points")
        exp_start = anchor(nodes_by_id[e["source"]], e["source_port"])
        exp_end = anchor(nodes_by_id[e["target"]], e["target_port"])
        if math.dist(pts[0], exp_start) > 1.0 or math.dist(pts[-1], exp_end) > 1.0:
            raise LayoutValidationError(f"Edge {e['id']} not anchored at declared ports")
        for idx, (a, b) in enumerate(zip(pts, pts[1:])):
            if (abs(a[0] - b[0]) < 1e-6) == (abs(a[1] - b[1]) < 1e-6):
                raise LayoutValidationError(f"Non-orthogonal or zero-length segment on {e['id']}")
            for pt in (a, b):
                if not (4.0 <= pt[0] <= w - 4.0 and HEADER_HEIGHT <= pt[1] <= g["legend_y"]):
                    raise LayoutValidationError(f"Edge {e['id']} clipped outside drawing area: {pt}")
            segments.append((e, idx, len(pts) - 1, a, b))

    non_junc = [n for n in g["nodes"] if n["type"] != "junction"]
    for n in non_junc:
        nx0, ny0, nw, nh = n["bbox"]
        if nx0 < 4 or ny0 < HEADER_HEIGHT or nx0 + nw > w - 4 or ny0 + nh > g["legend_y"]:
            raise LayoutValidationError(f"Symbol {n['id']} clipped outside drawing area")
    for n1, n2 in combinations(non_junc, 2):
        if _boxes_overlap(n1["bbox"], n2["bbox"], pad=4.0):
            raise LayoutValidationError(f"Symbol overlap between {n1['id']} and {n2['id']}")

    attachment_issues = []
    for e, idx, nsegs, a, b in segments:
        sw = _edge_stroke(e["type"]) / 2.0
        for n in non_junc:
            is_src_seg = idx == 0 and n["id"] == e["source"]
            is_dst_seg = idx == nsegs - 1 and n["id"] == e["target"]
            if is_src_seg or is_dst_seg:
                side = e["source_port"] if is_src_seg else e["target_port"]
                port_point, outside = (a, b) if is_src_seg else (b, a)
                dx, dy = outside[0] - port_point[0], outside[1] - port_point[1]
                outward = {
                    "E": dx > 0 and abs(dy) < 1e-6,
                    "W": dx < 0 and abs(dy) < 1e-6,
                    "N": dy < 0 and abs(dx) < 1e-6,
                    "S": dy > 0 and abs(dx) < 1e-6,
                }[side]
                if not outward:
                    attachment_issues.append(f"Edge {e['id']} violates endpoint attachment corridor")
                continue
            if _seg_hits_box(a, b, n["bbox"], pad=sw + 1.5):
                raise LayoutValidationError(f"Edge {e['id']} passes through or re-enters symbol {n['id']}")

    g["jumps"] = []
    min_stroke_sep_vb = float("inf")
    req_stroke_sep_vb = MIN_STROKE_SEP_REF_PX / ref_scale

    for (e, ei, _, a, b), (f, fi, _, c, d) in combinations(segments, 2):
        if e["id"] == f["id"]:
            if abs(ei - fi) == 1:
                pg = _parallel_gap(a, b, c, d)
                if pg is not None and pg[1] > 1e-6:
                    raise LayoutValidationError(f"Self-retracing on edge {e['id']}")
            else:
                pg = _parallel_gap(a, b, c, d)
                if pg is not None:
                    stroke_sep = pg[0] - _edge_stroke(e["type"])
                    if stroke_sep < req_stroke_sep_vb:
                        raise LayoutValidationError(f"Self-parallel stroke clearance < 6px on {e['id']}")
                cross = _segments_cross_perpendicular(a, b, c, d)
                if cross is not None:
                    raise LayoutValidationError(f"Self-crossing polyline on edge {e['id']}")
            continue

        sw_sum = (_edge_stroke(e["type"]) + _edge_stroke(f["type"])) / 2.0
        pg = _parallel_gap(a, b, c, d)
        if pg is not None:
            gap, ov = pg
            if gap < 1e-6:
                if ov > 1e-6:
                    raise LayoutValidationError(f"Collinear overlap between {e['id']} and {f['id']}")
                shared_junc = [
                    nid
                    for nid in ({e["source"], e["target"]} & {f["source"], f["target"]})
                    if nodes_by_id[nid]["type"] == "junction"
                ]
                touch_pt = None
                for pa in (a, b):
                    for pb in (c, d):
                        if math.dist(pa, pb) < 1e-3:
                            touch_pt = pa
                if (
                    not shared_junc
                    or touch_pt is None
                    or math.dist(touch_pt, nodes_by_id[shared_junc[0]]["center"]) > 1e-3
                ):
                    raise LayoutValidationError(f"Invalid collinear endpoint touch between {e['id']} and {f['id']}")
                continue
            stroke_sep = gap - sw_sum
            min_stroke_sep_vb = min(min_stroke_sep_vb, stroke_sep)
            if stroke_sep < req_stroke_sep_vb:
                raise LayoutValidationError(
                    f"Parallel stroke separation {stroke_sep * ref_scale:.2f}px < {MIN_STROKE_SEP_REF_PX}px between {e['id']} and {f['id']}"
                )
            continue

        cross = _segments_cross_perpendicular(a, b, c, d)
        if cross is not None:
            hx0, hx1, hy, vx, vy0, vy1, he_is_e = cross
            he = e if he_is_e else f
            ve = f if he_is_e else e
            shared_junc = [
                nid
                for nid in ({he["source"], he["target"]} & {ve["source"], ve["target"]})
                if nodes_by_id[nid]["type"] == "junction"
            ]
            is_exact_junc = False
            for jid in shared_junc:
                jx, jy = nodes_by_id[jid]["center"]
                if math.dist([vx, hy], [jx, jy]) < 1e-3:
                    he_end = any(math.dist(pt, [jx, jy]) < 1e-3 for pt in (a, b))
                    ve_end = any(math.dist(pt, [jx, jy]) < 1e-3 for pt in (c, d))
                    if he_end and ve_end:
                        is_exact_junc = True
                        break
            if is_exact_junc:
                continue

            req_h = HOP_GAP_HALF + 4.0
            req_v = HOP_RADIUS + 4.0
            if not (hx0 + req_h <= vx <= hx1 - req_h and vy0 + req_v <= hy <= vy1 - req_v):
                raise LayoutValidationError(
                    f"Ambiguous tangency/near-bend crossing between {he['id']} and {ve['id']} at ({vx},{hy})"
                )
            g["jumps"].append(
                dict(
                    id=f"J{len(g['jumps']) + 1:03}",
                    position=[round(vx, 1), round(hy, 1)],
                    edges=[he["id"], ve["id"]],
                    jumping_edge=ve["id"],
                    orientation="vertical",
                    radius=HOP_RADIUS,
                    gap_half=HOP_GAP_HALF,
                )
            )

    if attachment_issues:
        raise LayoutValidationError("; ".join(attachment_issues))
    for j1, j2 in combinations(g["jumps"], 2):
        if math.dist(j1["position"], j2["position"]) < 2 * HOP_GAP_HALF + 4.0:
            raise LayoutValidationError(f"Hops {j1['id']} and {j2['id']} are too close")
    for j in g["jumps"]:
        jx, jy = j["position"]
        hbox = [jx - HOP_GAP_HALF, jy - HOP_RADIUS - 2.0, 2 * HOP_GAP_HALF, 2 * HOP_RADIUS + 4.0]
        for e, _, _, a, b in segments:
            if e["id"] in j["edges"]:
                continue
            if _seg_hits_box(a, b, hbox, pad=_edge_stroke(e["type"]) / 2.0 + 2.0):
                raise LayoutValidationError(f"Hop {j['id']} collides with unrelated edge {e['id']}")
        for n in non_junc:
            if _boxes_overlap(hbox, n["bbox"], pad=4.0 / ref_scale):
                raise LayoutValidationError(f"Hop {j['id']} collides with symbol {n['id']}")

    arrow_clear_vb = MIN_ARROW_CLEAR_REF_PX / ref_scale
    for e in g["edges"]:
        _compute_arrow(e, g["jumps"], nodes_by_id, g["edges"], arrow_clear_vb)
    for e1, e2 in combinations(g["edges"], 2):
        b1 = _arrow_bbox(e1["arrow"]["position"], e1["arrow"]["rotation"])
        b2 = _arrow_bbox(e2["arrow"]["position"], e2["arrow"]["rotation"])
        if _boxes_overlap(b1, b2, pad=arrow_clear_vb):
            raise LayoutValidationError(f"Arrow overlap between {e1['id']} and {e2['id']}")

    label_pad_vb = MIN_LABEL_CLEAR_REF_PX / ref_scale
    min_label_clear_vb = float("inf")
    labels = [(n["id"], n["label_bbox"]) for n in non_junc if "label_bbox" in n]
    for nid, lb in labels:
        lx, ly, lw, lh = lb
        if lx < 4 or ly < HEADER_HEIGHT or lx + lw > w - 4 or ly + lh > g["legend_y"]:
            raise LayoutValidationError(f"Label on {nid} clipped outside drawing area")
        for n in non_junc:
            gap = _box_gap(lb, n["bbox"])
            min_label_clear_vb = min(min_label_clear_vb, gap)
            if gap < label_pad_vb:
                raise LayoutValidationError(f"Label on {nid} collides with symbol {n['id']}")
        for junction in g["junctions"]:
            jx, jy = junction["position"]
            radius = junction["radius"]
            dot_box = [jx - radius, jy - radius, 2 * radius, 2 * radius]
            gap = _box_gap(lb, dot_box)
            min_label_clear_vb = min(min_label_clear_vb, gap)
            if gap < label_pad_vb:
                raise LayoutValidationError(f"Label on {nid} collides with junction {junction['node']}")
        for e, _, _, a, b in segments:
            sw = _edge_stroke(e["type"]) / 2.0
            gap = _seg_box_gap(a, b, lb) - sw
            min_label_clear_vb = min(min_label_clear_vb, gap)
            if gap < label_pad_vb:
                raise LayoutValidationError(f"Label on {nid} collides with edge {e['id']}")
        for j in g["jumps"]:
            jx, jy = j["position"]
            hbox = [jx - 2.0, jy - HOP_RADIUS - 2.0, HOP_RADIUS + 4.0, 2 * HOP_RADIUS + 4.0]
            gap = _box_gap(lb, hbox)
            min_label_clear_vb = min(min_label_clear_vb, gap)
            if gap < label_pad_vb:
                raise LayoutValidationError(f"Label on {nid} collides with hop {j['id']}")
        for e in g["edges"]:
            abox = _arrow_bbox(e["arrow"]["position"], e["arrow"]["rotation"])
            gap = _box_gap(lb, abox)
            min_label_clear_vb = min(min_label_clear_vb, gap)
            if gap < label_pad_vb:
                raise LayoutValidationError(f"Label on {nid} collides with arrow on {e['id']}")
    for (n1, lb1), (n2, lb2) in combinations(labels, 2):
        gap = _box_gap(lb1, lb2)
        min_label_clear_vb = min(min_label_clear_vb, gap)
        if gap < label_pad_vb:
            raise LayoutValidationError(f"Label overlap between {n1} and {n2}")

    return dict(
        ref_long_side=REF_LONG_SIDE,
        native_long_side=NATIVE_LONG_SIDE,
        ref_scale=round(ref_scale, 4),
        native_scale=round(native_scale, 4),
        font_identity=font_path,
        font_sha256=font_hash,
        required_thresholds_ref_px=dict(
            min_text_cap_height_ref_px=MIN_TEXT_REF_PX,
            min_text_cap_height_native_px=MIN_TEXT_NATIVE_PX,
            min_stroke_sep_ref_px=MIN_STROKE_SEP_REF_PX,
            min_label_clearance_ref_px=MIN_LABEL_CLEAR_REF_PX,
            min_arrow_clearance_ref_px=MIN_ARROW_CLEAR_REF_PX,
        ),
        measured_metrics=dict(
            tag_cap_height_ref_px=round(tag_cap_h * ref_scale, 2),
            instrument_cap_height_ref_px=round(inst_cap_h * ref_scale, 2),
            legend_cap_height_ref_px=round(leg_cap_h * ref_scale, 2),
            legend_note_cap_height_ref_px=round(note_cap_h * ref_scale, 2),
            title_cap_height_ref_px=round(title_cap_h * ref_scale, 2),
            min_text_cap_height_ref_px=round(min_text_ref, 2),
            min_text_cap_height_native_px=round(min_text_native, 2),
            min_stroke_sep_ref_px=(
                round(min_stroke_sep_vb * ref_scale, 2) if min_stroke_sep_vb < float("inf") else None
            ),
            min_label_clearance_ref_px=(
                round(min_label_clear_vb * ref_scale, 2) if min_label_clear_vb < float("inf") else None
            ),
        ),
    )
