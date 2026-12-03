# ValveCheck

Deterministic synthetic P&ID visual reasoning benchmark and multi-VLM diagnostic evaluation harness.

> **Disclaimer:** ValveCheck generates a synthetic proxy for real P&IDs. Diagrams are structurally plausible reasoning benchmarks, not engineering-correct or HAZOP-valid designs.

See [SPEC.md](SPEC.md) for the complete engineering specification, graph/manifest contracts, solver semantics, and evaluation methodology.

## Architecture Overview

ValveCheck uses a **Graph-First, DEXPI-Backed Architecture**:

```text
seed + config
  -> parameterized motif composition (generator/motifs.py, generator/compose.py)
  -> DEXPI 2.0.1 EngineeringModel construction & validation (dexpi/semantic.py)
  -> round-trip reload & graph projection (dexpi/semantic.py)
  -> constrained grid placement, A* orthogonal routing & geometry audit (renderer/layout.py)
  -> custom SVG assembly & visible-content DOM audit (renderer/render.py, renderer/symbols.py)
  -> font-locked rasterization at 2700px native & 1500px reference (resvg-py)
  -> atomic hash-verified bundle publication + deterministic task generation (generator/pipeline.py)
```

Ground truth is derived strictly from the validated semantic graph via deterministic `networkx` algorithms (`solver/flow_engine.py`, `solver/fault_engine.py`, `solver/signal_engine.py`), never from OCR or image analysis.

## Quickstart

```bash
pip install -r requirements.txt
pip install -e .
valvecheck --help
```

### Generate a Dataset

```bash
# Generate using the default benchmark config (easy, medium, hard)
valvecheck generate --config configs/default_benchmark.yaml --seed 42

# Generate a specific tier, count, or topology family
valvecheck generate --tier medium --seed 42 --count 3 --output outputs/dataset
valvecheck generate --tier hard --seed 42 --family nested_branch --output outputs/dataset

# Refuse overwriting existing accepted bundles
valvecheck generate --tier easy --seed 42 --no-overwrite
```

### Validate a Dataset

```bash
valvecheck validate --dataset outputs/dataset/manifest.json
```

`validate` verifies every bundle's SHA-256 artifact hashes, re-runs the full structural and geometry audit (`layout.audit`), and re-verifies visible SVG DOM agreement (`render.verify_svg_agreement`).

### Run the Test Suite

```bash
pytest -v
```

## Difficulty Tiers & Composition Families

Equipment count includes tanks, vessels, pumps, and heat exchangers (excluding valves, instruments, junctions, and vents).

| Tier | Equipment Budget | Target Crossings | Implemented Families |
| --- | --- | --- | --- |
| `easy` | 5–7 | 0–1 | `series_bypass` |
| `medium` | 8–11 | 2–4 | `parallel_branches`, `parallel_pumps_branches`, `multi_source_train` |
| `hard` | 12–15 | 5–7 | `nested_branch`, `multi_source_nested` |

## Visual Conventions

Every diagram includes a reserved, bordered, content-filtered **LEGEND** explaining every symbol and convention used:

- **Process pipes:** Solid dark lines (`#172e38`) with arrowheads indicating nominal flow direction (even when a closed valve blocks passage).
- **Instrument signals:** Dashed blue lines (`#215e79`) carrying no fluid.
- **Joined pipes (tees):** Filled circular dots placed strictly at declared graph junction nodes.
- **Non-connected crossings:** Shared hop-arc and underpass-gap primitive whose gap exceeds the arc and stroke footprint so unrelated strokes never touch. Signal crossings render a continuous blue hop arc flanked by dashed segments.
- **Valve states:** Open manual/control/relief valves render hollow (white fill); closed valves render solid filled (`#172e38`). Check valves render explicit directional orientation (`E`, `W`, `N`, `S`).

## Output Artifacts & Schemas

Each accepted diagram publishes an atomic, hash-verified bundle under `outputs/dataset/diagrams/` with stem `pid_{tier}_{seed}_{family}`:

- `*.svg` — Custom vector schematic with semantic `data-*` attributes and embedded TrueType font.
- `*.png` — High-resolution native raster (`2700` px long side).
- `*_1500.png` — Reference inspection raster (`1500` px long side).
- `*.graph.json` (`schema_version: 4`) — Canonical directed topology, explicit valve nodes, typed ports, routed polylines, junctions, jumps, and measured visual metrics.
- `*.dexpi.json` — Validated DEXPI 2.0.1 `EngineeringModel` semantic source (`pydexpi.validation.default_validator.validate` runs before serialization and after reload).
- `*.manifest.json` (`schema_version: 4`) — Provenance, resolved configuration, motif interface bindings, requested vs. achieved knobs, retry history, audit statuses, font identity/hash, and artifact SHA-256 hashes.

A dataset-level `outputs/dataset/manifest.json` indexes all diagram bundles and graph-derived tasks across the five reasoning types (`FLOW_REACHABILITY`, `ISOLATION_VALVE_ID`, `VALVE_FAULT_IMPACT`, `SIGNAL_VS_FLUID_DISCRIMINATION`, `DIRECTED_PATH_AUDIT`).

## Readability & Rendering Guarantees

- **TrueType metric lock:** Tag, instrument, legend, note, and title cap-heights are measured directly from the TrueType font file (`>= 12 px` at `1500 px` reference scale, `>= 15 px` at native `2700 px`).
- **Font-locked rasterization:** `resvg-py` renders with `skip_system_fonts=True` using the exact measured TrueType font embedded in the SVG.
- **Clearance gates:** Stroke-aware parallel line separation (`>= 6 px` at `1500 px`), label clearance (`>= 4 px` at `1500 px`), unobstructed arrow placement, and strict outward port attachment corridors.

## Docker

```bash
docker build -t valvecheck .
docker run --rm valvecheck --help
```
