# ValveCheck

Deterministic synthetic P&ID visual reasoning benchmark and multi-VLM diagnostic evaluation harness.

> **Disclaimer:** ValveCheck generates a synthetic proxy for real P&IDs. Diagrams are structurally plausible reasoning benchmarks, not engineering-correct or HAZOP-valid designs.

## Demo Video

[![ValveCheck Demo Video](https://img.youtube.com/vi/LCmLw-4N2XE/maxresdefault.jpg)](https://youtu.be/LCmLw-4N2XE)

Click the thumbnail above to watch the demo on YouTube: [https://youtu.be/LCmLw-4N2XE](https://youtu.be/LCmLw-4N2XE).

See [AGENTS.md](AGENTS.md) for the complete technical reference covering architecture invariants, module boundaries, DEXPI 2.0.1 mapping, canonical v4 schemas, solver/grader semantics, and extension guidelines.

## Architecture Overview

ValveCheck uses a **Graph-First, DEXPI-Backed Architecture**:

```text
seed + YAML config (configs/default_config.yaml)
  -> parameterized motif composition (generator/motifs.py, generator/compose.py)
  -> DEXPI 2.0.1 EngineeringModel construction, validation & reload projection (dexpi/semantic.py)
  -> constrained grid placement, A* orthogonal routing & geometry audit (renderer/layout.py)
  -> custom SVG assembly & visible-content DOM audit (renderer/render.py, renderer/symbols.py)
  -> font-locked rasterization via resvg-py (1500 px long side)
  -> atomic hash-verified bundle publication + counterfactual pairs + graph-derived tasks (generator/pipeline.py)
  -> cached multi-VLM evaluation & diagnostic reporting (eval/, report/)
```

Ground truth is derived strictly from the validated semantic graph via deterministic `networkx` algorithms (`solver/flow_engine.py`, `solver/fault_engine.py`, `solver/signal_engine.py`)—never from OCR, image analysis, or LLM-as-a-judge.

## Quickstart

```bash
pip install -r requirements.txt
pip install -e .
valvecheck --help
```

Copy `.env.example` to `.env` and set API keys (`OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`), and copy `configs/default_config.example.yaml` to `configs/default_config.yaml` to configure any models you want enabled.

### Generate a Dataset

```bash
# Generate using configs/default_config.yaml (default: all tiers, seed 42)
valvecheck generate

# Generate a specific tier or multiple seeds
valvecheck generate --tier medium --seed 42 43 44 --output outputs/diagrams
valvecheck generate --tier all --seed 42 --output outputs/diagrams
```

### Validate a Dataset

```bash
valvecheck validate --dataset outputs/diagrams
```

`validate` verifies every bundle's SHA-256 artifact hashes, re-runs the full structural and geometry audit (`layout.audit`), and re-verifies visible SVG DOM agreement (`render.verify_svg_agreement`).

### Evaluate VLMs & Generate Diagnostic Reports

```bash
# Evaluate enabled models in configs/default_config.yaml and build reports/charts
valvecheck evaluate --dataset outputs/diagrams

# Cap uncached API calls or adjust rate limiting
valvecheck evaluate --dataset outputs/diagrams --rpm 14 --max-calls 14 --retry false
```

### Launch the Web UI

```bash
# Serve the local Web UI (Generate, Validate, Evaluate, and Results viewer)
valvecheck viewer --port 8765
```

### Run End-to-End Pipeline

```bash
valvecheck run-all --seed 42 --tier all
```

### Run the Test Suite

```bash
pytest -v
```

## Difficulty Tiers & Composition Families

Equipment count includes tanks, vessels, pumps, and heat exchangers (excluding valves, instruments, junctions, and vents).

| Tier | Equipment Budget | Target Crossings | Implemented Families |
| --- | --- | --- | --- |
| `easy` | 5–7 | 0–1 | `series_bypass`, `series_relief_train`, `split_bypass_pump` |
| `medium` | 8–11 | 2–4 | `parallel_branches`, `parallel_pumps_branches`, `multi_source_train` |
| `hard` | 12–15 | 5–7 | `nested_branch`, `multi_source_nested`, `dual_stage_nested` |

## Visual Conventions

Every diagram includes a reserved, bordered, content-filtered **LEGEND** explaining every symbol and convention used:

- **Process pipes:** Solid dark lines (`#172e38`) with arrowheads indicating nominal flow direction (even when a closed valve blocks passage).
- **Instrument signals:** Dashed blue lines (`#215e79`) carrying no fluid.
- **Joined pipes (tees):** Filled circular dots placed strictly at declared graph junction nodes.
- **Non-connected crossings:** Shared hop-arc and underpass-gap primitive whose gap exceeds the arc and stroke footprint so unrelated strokes never touch. Signal crossings render a continuous blue hop arc flanked by dashed segments.
- **Valve states:** Open manual/control/relief valves render hollow (white fill); closed valves render solid filled (`#172e38`). Check valves render explicit directional orientation (`E`, `W`, `N`, `S`).

## Output Artifacts

### Dataset Bundles (`outputs/diagrams/pid_<tier>_<seed>/`)

Each generation run writes a per-seed folder containing a dataset-level `manifest.json` (`schema_version: 4`), `base/` diagrams, and `edit/` counterfactual pairs (e.g., `VALVE_STATE_FLIP` with frozen layout geometry). Each diagram bundle contains:

- `<diagram_id>.png` — Font-locked raster PNG sized to `RENDERER_LONG_SIDE_PX` (`1500` px).
- `<diagram_id>.manifest.json` — Provenance, resolved configuration, motif interface bindings, requested vs. achieved knobs, retry history, audit statuses, font identity/hash, and artifact SHA-256 hashes.
- `artifacts/<diagram_id>.svg` — Custom vector schematic with semantic `data-*` attributes and embedded TrueType font.
- `artifacts/<diagram_id>.graph.json` (`schema_version: 4`) — Canonical directed topology, explicit valve nodes, typed ports, routed polylines, junctions, jumps, and measured visual metrics.
- `artifacts/<diagram_id>.dexpi.json` — Validated DEXPI 2.0.1 `EngineeringModel` semantic source (`pydexpi.validation.default_validator.validate` runs before serialization and after reload).

Dataset manifests index all diagram bundles and graph-derived tasks across the five reasoning types (`FLOW_REACHABILITY`, `ISOLATION_VALVE_ID`, `VALVE_FAULT_IMPACT`, `SIGNAL_VS_FLUID_DISCRIMINATION`, `DIRECTED_PATH_AUDIT`) plus counterfactual pairs.

### Evaluation & Reports (`outputs/results/pid_<tier>_<seed>_results/`)

- `eval_results.jsonl` — Graded predictions with deterministic 5-tier error classification.
- `diagnostic_report.md`, `failure_gallery.md`, `task_gallery.md` — Leaderboard (accuracy, CFS, stubbornness, blind baseline, visual gain, JSON compliance), error breakdown, and per-task inspection galleries.
- `charts/` — `fig1_accuracy_by_difficulty.png`, `fig2_counterfactual_sensitivity.png`, `fig3_accuracy_vs_crossings.png`, `fig4_multimodal_vs_blind.png`.
- `outputs/database.sqlite` — Persistent SQLite response cache and timestamped request/reasoning audit log.

## Readability & Rendering Guarantees

- **TrueType metric lock:** Tag, instrument, legend, note, and title cap-heights are measured directly from the TrueType font file (`>= 12 px` at the configured render scale).
- **Font-locked rasterization:** `resvg-py` renders with `skip_system_fonts=True` using the exact measured TrueType font embedded in the SVG.
- **Clearance gates:** Stroke-aware parallel line separation (`>= 6 px`), label clearance (`>= 4 px`), unobstructed arrow placement (`>= 4 px`), and strict outward port attachment corridors.

## Docker

```bash
docker build -t valvecheck .
# Launch the Web UI on http://localhost:7860
docker run --rm -p 7860:7860 valvecheck
# Or invoke any CLI command inside the container
docker run --rm valvecheck valvecheck --help
# Or via Docker Compose (mounts ./outputs and ./configs, loads .env, exposes port 7860)
docker compose up
```
