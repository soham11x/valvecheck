"""Custom ISA/ISO-inspired SVG symbol library and shared visible-geometry contract."""
from __future__ import annotations

SYMBOL_LIBRARY_VERSION = "4.0.0"
RENDERER_LONG_SIDE_PX = 1500
RENDERER_BACKEND = "resvg-py"

PIPE = "#172e38"
BLUE = "#215e79"
PAPER = "#ffffff"

# Shared stroke & marker dimensions in viewBox units
STROKE_PROCESS = 2.6
STROKE_SIGNAL = 2.4
STROKE_SYMBOL = 2.0
JUNCTION_RADIUS = 4.8
HOP_RADIUS = 7.0
HOP_GAP_HALF = 14.0  # > HOP_RADIUS + STROKE_PROCESS/2 + STROKE_PROCESS/2 + readability margin
ARROW_HALF_LEN = 5.0
ARROW_HALF_W = 4.0
ARROW_PATH_D = "M-5 -4 L5 0 -5 4 Z"

ORIENTATION_ANGLES = {"E": 0.0, "S": 90.0, "W": 180.0, "N": -90.0}

# Shared visible bounding-box offsets (dx, dy, width, height) relative to node center (0, 0).
# Derived directly from the SVG path/shape extents below.
SYMBOL_SPECS = {
    "tank": dict(
        offset=(-18.0, -23.0, 36.0, 46.0),
        ports={"E": (18, 0), "W": (-18, 0), "N": (0, -22.5), "S": (0, 22.5)},
    ),
    "vessel": dict(
        offset=(-17.0, -23.0, 34.0, 46.0),
        ports={"E": (17, 0), "W": (-17, 0), "N": (0, -23), "S": (0, 23)},
    ),
    "pump": dict(
        offset=(-19.0, -17.0, 38.0, 34.0),
        ports={"E": (19, 0), "W": (-19, 0), "N": (0, -17), "S": (0, 17)},
    ),
    "exchanger": dict(
        offset=(-21.0, -19.0, 42.0, 38.0),
        ports={"E": (21, 0), "W": (-21, 0), "N": (0, -19), "S": (0, 19)},
    ),
    "gate": dict(
        offset=(-15.0, -9.0, 30.0, 18.0),
        ports={"E": (15, 0), "W": (-15, 0), "N": (0, -9), "S": (0, 9)},
    ),
    "ball": dict(
        offset=(-15.0, -9.0, 30.0, 18.0),
        ports={"E": (15, 0), "W": (-15, 0), "N": (0, -9), "S": (0, 9)},
    ),
    "check": dict(
        offset=(-15.0, -10.0, 30.0, 20.0),
        ports={"E": (15, 0), "W": (-15, 0), "N": (0, -10), "S": (0, 10)},
    ),
    "control": dict(
        offset=(-16.0, -18.0, 32.0, 27.0),
        ports={"E": (16, 0), "W": (-16, 0), "N": (0, -18), "S": (0, 9)},
    ),
    "relief": dict(
        offset=(-16.0, -18.0, 32.0, 27.0),
        ports={"E": (16, 0), "W": (-16, 0), "N": (0, -18), "S": (0, 9)},
    ),
    "level": dict(
        offset=(-17.0, -17.0, 34.0, 34.0),
        ports={"E": (17, 0), "W": (-17, 0), "N": (0, -17), "S": (0, 17)},
    ),
    "flow": dict(
        offset=(-17.0, -17.0, 34.0, 34.0),
        ports={"E": (17, 0), "W": (-17, 0), "N": (0, -17), "S": (0, 17)},
    ),
    "temperature": dict(
        offset=(-17.0, -17.0, 34.0, 34.0),
        ports={"E": (17, 0), "W": (-17, 0), "N": (0, -17), "S": (0, 17)},
    ),
    "pressure": dict(
        offset=(-17.0, -17.0, 34.0, 34.0),
        ports={"E": (17, 0), "W": (-17, 0), "N": (0, -17), "S": (0, 17)},
    ),
    "controller": dict(
        offset=(-17.0, -17.0, 34.0, 34.0),
        ports={"E": (17, 0), "W": (-17, 0), "N": (0, -17), "S": (0, 17)},
    ),
    "junction": dict(
        offset=(0.0, 0.0, 0.0, 0.0),
        ports={"E": (0, 0), "W": (0, 0), "N": (0, 0), "S": (0, 0)},
    ),
    "vent": dict(
        offset=(-20.0, -14.0, 40.0, 14.0),
        ports={"E": (0, 0), "W": (-20, 0), "N": (0, -14), "S": (0, 0)},
    ),
}

INSTRUMENT_FONT_SIZE = 22.0


def hop_arc_command(k, sign, radius=HOP_RADIUS):
    """Return SVG path fragment for a vertical hop centered at y=k."""
    return f" V{k - radius * sign} a{radius},{radius} 0 0,{int(sign > 0)} 0,{2 * radius * sign}"


def hop_underpass_break(cx, cy, sign_x, gap_half=HOP_GAP_HALF):
    """Return SVG path fragment for a horizontal underpass gap centered at x=cx."""
    step = gap_half * sign_x
    return f" H{cx - step} M{cx + step},{cy}"


def hop_legend_svg(cx, cy, radius=HOP_RADIUS, gap_half=HOP_GAP_HALF, signal=False):
    """Render the canonical crossing primitive for the legend using shared constants."""
    x0, x1 = cx - gap_half - 10, cx + gap_half + 10
    y0, y1 = cy - radius - 8, cy + radius + 8
    under_d = f"M{x0},{cy}" + hop_underpass_break(cx, cy, 1, gap_half=gap_half) + f" H{x1}"
    if not signal:
        d = under_d + f" M{cx},{y0}" + hop_arc_command(cy, 1, radius=radius) + f" V{y1}"
        return f'<path d="{d}" stroke="{PIPE}" stroke-width="{STROKE_PROCESS}" fill="none"/>'
    # Signal hop: solid process underpass, dashed signal approach/exit, continuous blue hop arc
    sig_dash = f"M{cx},{y0} V{cy - radius} M{cx},{cy + radius} V{y1}"
    arc_d = f"M{cx},{cy - radius} a{radius},{radius} 0 0,1 0,{2 * radius}"
    return (
        f'<path d="{under_d}" stroke="{PIPE}" stroke-width="{STROKE_PROCESS}" fill="none"/>'
        f'<path d="{sig_dash}" stroke="{BLUE}" stroke-width="{STROKE_SIGNAL}" stroke-dasharray="7 4" fill="none"/>'
        f'<path d="{arc_d}" stroke="{BLUE}" stroke-width="{STROKE_SIGNAL}" fill="none"/>'
    )


def path(d, fill="none"):
    return f'<path d="{d}" fill="{fill}"/>'


def glyph(kind, state="open", variant="standard", orientation="E"):
    fill = "#e8f1f2" if variant == "tinted" else PAPER
    if kind == "tank":
        return (
            path("M-18 -16 Q0 -29 18 -16 V16 Q0 29 -18 16 Z", fill)
            + path("M-18 -16 Q0 -4 18 -16 M-12 5 H12")
        )
    if kind == "vessel":
        return f'<rect x="-17" y="-23" width="34" height="46" rx="13" fill="{fill}"/>'
    if kind == "pump":
        return (
            f'<circle r="17" fill="{fill}"/>'
            + path("M-19 0 H-17 M17 0 H19 M-7 -10 L10 0 -7 10 Z", PIPE)
        )
    if kind == "exchanger":
        return (
            f'<ellipse rx="21" ry="19" fill="{fill}"/>'
            + path("M-17 6 L-8 -7 0 7 8 -7 17 5")
        )
    if kind in ("level", "flow", "temperature", "pressure", "controller"):
        letters = {
            "level": "L",
            "flow": "F",
            "temperature": "T",
            "pressure": "P",
            "controller": "C",
        }[kind]
        return (
            f'<circle r="17" fill="{PAPER}" stroke="{BLUE}"/>'
            f'<text y="8" text-anchor="middle" font-size="{int(INSTRUMENT_FONT_SIZE)}" stroke="none" fill="{BLUE}">{letters}</text>'
        )
    if kind == "check":
        if orientation not in ORIENTATION_ANGLES:
            raise ValueError(f"Unsupported check-valve orientation: {orientation}")
        angle = ORIENTATION_ANGLES[orientation]
        inner = path("M-15 0 H-11 M-11 -10 L9 0 -11 10 Z M10 -10 V10 M10 0 H15", PIPE)
        return f'<g transform="rotate({angle})" data-glyph-role="check" data-angle="{angle}">{inner}</g>'
    if kind == "vent":
        return path("M-20 0 H0 V-10 M-8 -10 H8 M-5 -14 H5")
    if kind == "junction":
        return f'<circle r="{JUNCTION_RADIUS}" fill="{PIPE}"/>'
    width = 16 if kind in ("control", "relief") else 15
    body_fill = PIPE if state == "closed" else PAPER
    body = path(f"M-{width} -9 L{width} 9 V-9 L-{width} 9 Z", body_fill)
    if kind == "ball":
        body += '<circle r="3.8" fill="white"/>'
    if kind == "control":
        body += path("M0 0 V-12 M-8 -12 Q0 -24 8 -12 Z", PAPER)
    if kind == "relief":
        body += path("M0 0 V-5 L-4 -7 4 -10 -4 -13 4 -16 0 -18")
    return body
