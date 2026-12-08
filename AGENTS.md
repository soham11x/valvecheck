# AGENTS.md — ValveCheck Technical Reference

This document is the authoritative technical reference for AI coding agents and engineers working on **ValveCheck**: a deterministic, graph-first synthetic P&ID visual reasoning benchmark and multi-VLM diagnostic evaluation harness.

> **Scope Disclaimer:** ValveCheck generates structurally plausible synthetic P&IDs designed for unambiguous visual reasoning benchmarks—not engineering-correct or HAZOP-valid plant designs.

---

## 1. Core Architectural Invariants

Agents modifying this repository **must preserve** these invariants:

1. **Graph-First, DEXPI-Backed Authority:** Ground truth is always derived deterministically from the validated semantic graph (`*.dexpi.json` -> `*.graph.json`) using `networkx` algorithms—never from OCR, image analysis, or LLM-as-a-judge.
2. **DEXPI 2.0.1 Round-Trip Validation:** `dexpi/semantic.py` validates every `EngineeringModel` with `pydexpi.validation.default_validator.validate` both *before* serialization and *after* JSON round-trip reload. Topology projection (`project()`) reads strictly from the reloaded model; layout hints `(col, lane)` never create connectivity.
3. **Strict Geometry & Visible-SVG Audits:** No diagram is published unless it passes both `renderer/layout.py:audit()` (clearances, crossings, arrows, labels, TrueType cap-heights) and `renderer/render.py:verify_svg_agreement()` (exact DOM geometry, fills, dasharrays, transforms, tags, dots, hops).
4. **Font-Locked Rasterization:** `resvg-py` renders with `skip_system_fonts=True` using the exact TrueType font measured by Pillow (`resolve_font()`) and base64-embedded in the SVG `<defs>`.
5. **Atomic Hash-Verified Publication:** `renderer/render.py:publish()` stages all bundle files in a temporary directory, verifies SHA-256 hashes, and atomically moves them into place.
6. **Strict YAML Configuration:** `config.py` has no hidden CLI fallback defaults for missing config keys. Required settings must exist in the YAML config (default: `configs/default_config.yaml`) or be overridden via CLI options.
7. **Deterministic Reproducibility:** All composition, tag allocation, layout retries, task building, and counterfactual mutations are deterministically seeded (`{seed}/{tier}/composition`, `{seed}/{tier}/tags`).

---

## 2. Repository Structure & Module Map

```text
valvecheck/
├── configs/
│   └── default_config.yaml      # Strict YAML config for generate, validate, evaluate, run-all
├── outputs/                        # Runtime outputs (gitignored except .gitkeep)
│   ├── database.sqlite             # SQLite response cache + timestamped request/thinking audit logs
│   ├── diagrams/                   # Per-run datasets: pid_<tier>_<seed>/
│   └── results/                    # Per-run eval outputs: pid_<tier>_<seed>_results/
├── src/valvecheck/
│   ├── __init__.py
│   ├── cli.py                      # Typer + Rich CLI (`generate`, `validate`, `evaluate`, `run-all`, `viewer`)
│   ├── config.py                   # Strict YAML loader (`load_config`, `require_config`, `get_config_optional`)
│   ├── paths.py                    # Cross-platform manifest asset path resolution (`resolve_manifest_asset`)
│   ├── schemas.py                  # Pydantic v4 contracts (nodes, edges, graph, manifest, tasks, eval, audit)
│   ├── dexpi/
│   │   └── semantic.py             # DEXPI 2.0.1 construction, round-trip validation, projection, interface binding
│   ├── generator/
│   │   ├── motifs.py               # Parameterized P&ID motif library (v3.0.0) & DEXPI class mappings
│   │   ├── compose.py              # Tier budgets & 9 seeded topology family builders
│   │   ├── tagger.py               # Seeded diagram-local ISA tag allocator (`TagAllocator`)
│   │   ├── pipeline.py             # Retry orchestration (`generate_one`) & dataset builder (`generate_dataset`)
│   │   ├── mutator.py              # Counterfactual minimal-edit engine (`CounterfactualMutator`)
│   │   └── task_builder.py         # Graph-derived task generator across all 5 task types (`TaskBuilder`)
│   ├── renderer/
│   │   ├── symbols.py              # Custom ISA/ISO-inspired SVG symbol library (v4.0.0) & hop primitives
│   │   ├── layout.py               # Grid placement, A* orthogonal routing, label/legend layout, `audit()`
│   │   └── render.py               # SVG assembly, `verify_svg_agreement()`, `resvg-py` rasterization, `publish()`
│   ├── solver/
│   │   ├── flow_engine.py          # Directed process-flow traversal (`FlowEngine`)
│   │   ├── fault_engine.py         # Cut-set isolation & stuck-closed fault simulation (`FaultEngine`)
│   │   └── signal_engine.py        # Direct process vs. signal neighbor discrimination (`SignalEngine`)
│   ├── validation/
│   │   └── svg_auditor.py          # Independent bundle hash, layout, SVG DOM & pixel-locality auditor (`SVGAuditor`)
│   ├── eval/
│   │   ├── cache.py                # SQLite `ResponseCache` (`cache` + `request_logs` tables)
│   │   ├── providers.py            # `GeminiProvider` (`google-genai`) & `OpenAICompatibleProvider` (`openai`)
│   │   ├── grader.py               # `DeterministicGrader` (JSON parsing, coercion, F1/exact scoring, 5-tier errors)
│   │   └── runner.py               # `EvalRunner` (RPM throttling, retries, streaming reasoning, blind baseline)
│   ├── report/
│   │   ├── metrics.py              # `MetricsAggregator` (accuracy, CFS, stubbornness, visual gain, crossings)
│   │   ├── charts.py               # `ChartBuilder` (4 Matplotlib PNG charts)
│   │   └── generator.py            # `ReportGenerator` (`diagnostic_report.md`, `failure_gallery.md`, `task_gallery.md`)
│   └── viewer/
│       ├── server.py               # Stdlib HTTP server, JSON API & background JobManager (`ViewerDataStore`, `JobManager`, `dispatch_request`, `dispatch_post_request`)
│       └── static/                 # Vanilla HTML/CSS/JS Web UI (`index.html`, `styles.css`, `app.js`)
├── tests/                          # Pytest suite across 7 test modules
├── Dockerfile                      # python:3.12-slim + fonts-dejavu-core + editable install
├── docker-compose.yml              # Mounts ./outputs and ./configs, loads .env
├── pyproject.toml                  # Package metadata, dependencies, `valvecheck` entry point, pytest config
└── requirements.txt
```

---

## 3. End-to-End Pipeline Architecture

```text
seed + YAML config
  1. Motif Composition       (generator/compose.py, generator/motifs.py)
  2. DEXPI Construction      (dexpi/semantic.py: construct -> validated_snapshot -> project -> bind_and_validate_motif_interfaces)
  3. Orthogonal Layout       (renderer/layout.py: constrained grid placement -> A* routing -> arrow/label/legend -> audit)
  4. SVG & Rasterization     (renderer/render.py: assemble_svg_and_rasterize -> verify_svg_agreement -> resvg-py PNG)
  5. Atomic Publication      (renderer/render.py: publish -> SHA-256 verified bundle)
  6. Task & Pair Synthesis   (generator/task_builder.py, generator/mutator.py -> solver/*)
  7. Dataset Validation      (validation/svg_auditor.py: hashes + layout.audit + verify_svg_agreement)
  8. Cached VLM Evaluation   (eval/runner.py -> eval/providers.py -> eval/cache.py -> eval/grader.py)
  9. Diagnostic Reporting    (report/metrics.py -> report/charts.py -> report/generator.py)
```

### Bounded Deterministic Retries (`generator/pipeline.py`)
`generate_one()` runs up to 4 layout/font parameter presets (`RETRY_ATTEMPTS`, increasing `col_pitch` from `104.0` to `116.0`, `lane_pitch` from `108.0` to `126.0`, `font_size` from `22.5` to `24.0`). If `family` is `None`, it rotates through all families in `FAMILIES_BY_TIER[tier]`; if `family` is explicitly requested, it retries only that family. Failures in `layout`, `tier_budget`, or `render_agreement` are recorded in `manifest["retry_history"]`.

---

## 4. Domain Model, Tiers & Motif Composition

### Node & Edge Types (`schemas.py`, `generator/motifs.py`)
- **Equipment (`EQUIPMENT_NODE_TYPES`):** `tank` (`TK`), `vessel` (`VES`), `pump` (`P`), `exchanger` (`HX`). Only these count toward tier equipment budgets.
- **Manual Valves (`MANUAL_VALVE_TYPES`):** `gate` (`V`), `ball` (`V`) — stateful (`open` / `closed`).
- **Other Valves:** `control` (`FCV`/`TCV`/`PCV`, stateful), `relief` (`PSV`, stateful, default `open`), `check` (`CV`, directional `orientation` in `E/W/N/S`, stateless).
- **Instruments (`INSTRUMENT_NODE_TYPES`):** `level` (`LT`), `flow` (`FT`), `temperature` (`TT`), `pressure` (`PT`), `controller` (`FIC`/`TIC`/`PIC`).
- **Topology / Boundary:** `junction` (`J`, DEXPI `PipeTee`), `vent` (`VENT`, DEXPI `FlowOutPipeOffPageConnector`, `boundary="sink"`).
- **Edges (`EdgeType`):** `PROCESS_PIPE` (directed fluid transport) and `SIGNAL_LINE` (dashed instrumentation sensing/measurement/actuation; carries no fluid).

### Difficulty Tiers & 9 Topology Families (`generator/compose.py`)

| Tier | Equipment Budget | Crossing Budget | Families |
| --- | --- | --- | --- |
| `easy` | 5–7 | 0–1 | `series_bypass`, `series_relief_train`, `split_bypass_pump` |
| `medium` | 8–11 | 2–4 | `parallel_branches`, `parallel_pumps_branches`, `multi_source_train` |
| `hard` | 12–15 | 5–7 | `nested_branch`, `multi_source_nested`, `dual_stage_nested` |

- `hard` tier renders with `symbol_style_variant="tinted"`; `easy` and `medium` use `"standard"`.
- **Motif Library (`generator/motifs.py`, v3.0.0):** `add_tank_level`, `add_pump_train`, `add_control_loop`, `add_control_loop_on_unit`, `add_exchanger_bypass`, `add_exchanger_train`, `add_parallel_pumps`, `add_relief_discharge`, `add_vessel_transfer`, plus `splitter`/`mixer` junctions and `exchanger_unit` blocks.
- **Tag Allocation (`generator/tagger.py`):** Seeded stream `{seed}/{tier}/tags` assigns randomized starting offsets in `[101, 700)` per prefix and increments monotonically, guaranteeing diagram-local uniqueness.

### DEXPI 2.0.1 Semantic Mapping (`dexpi/semantic.py`, v4.0.0)
- Equipment inherits `TaggedPlantItem` / `NozzleOwner`; process connections attach via `Nozzle` + `PipingNode` inside `PipingNetworkSegment` -> `Pipe`.
- Signals attach via `InstrumentNozzle` + `ProcessSignalGeneratingFunction` (sensing), `SignalLineFunction` (transmitter -> controller), and `OperatedValveReference` + `ActuatingSystem` + `ActuatingFunction` (controller -> control valve).
- Valve displayed state (`open`/`closed`) and process boundaries (`source`/`sink`) are encoded as DEXPI `Note` objects (`STATE_NOTE = "ValveCheck displayed valve state"`, `BOUNDARY_NOTE = "ValveCheck boundary role"`).
- `bind_and_validate_motif_interfaces()` verifies non-overlapping node ownership and exact inlet/outlet agreement between motif declarations and the reloaded DEXPI graph.

---

## 5. Rendering, Visual Conventions & Audit Gates

### Shared Visual Constants (`renderer/symbols.py`, v4.0.0)
- **Colors:** Process pipes & symbols `#172e38` (`PIPE`), instrument signals `#215e79` (`BLUE`), open valve fill `#ffffff` (`PAPER`).
- **Strokes & Primitives (viewBox units):** `STROKE_PROCESS = 2.6`, `STROKE_SIGNAL = 2.4` (`stroke-dasharray="7 4"`), `STROKE_SYMBOL = 2.0`, `JUNCTION_RADIUS = 4.8`, `HOP_RADIUS = 7.0`, `HOP_GAP_HALF = 14.0`, `ARROW_PATH_D = "M-5 -4 L5 0 -5 4 Z"`.
- **Crossings:** Vertical edge hops over horizontal edge; horizontal edge breaks with an underpass gap (`2 * HOP_GAP_HALF = 28.0`) exceeding arc + stroke widths so unrelated strokes never touch. Signal crossings render a continuous blue `<path data-role="signal-hop-arc">` flanked by dashed segments.
- **Legend:** Content-filtered `<g id="legend" data-role="legend-only">` placed in a reserved bottom band (`legend_y`) sized dynamically from actual TrueType font metrics.

### Geometry Audit Thresholds (`renderer/layout.py`)
All pixel thresholds are evaluated at `RENDERER_LONG_SIDE_PX = 1500` px (`renderer/symbols.py`, `RENDERER_BACKEND = "resvg-py"`):
- `MIN_TEXT_PX = 12.0` (cap-height of tags, instruments, legend, note, and title measured directly from the resolved TrueType font: `arial.ttf` or `DejaVuSans.ttf`).
- `MIN_STROKE_SEP_PX = 6.0` (stroke-aware clearance between parallel segments).
- `MIN_LABEL_CLEAR_PX = 4.0` (clearance from every label to symbols, junction dots, edges, hops, arrows, and other labels).
- `MIN_ARROW_CLEAR_PX = 4.0` (arrow-to-arrow and arrow-to-obstacle clearance).
- Rejects self-retracing, self-crossings, collinear overlaps, ambiguous near-bend crossings, closely spaced hops (`< 2 * HOP_GAP_HALF + 4.0`), reversed port attachment segments, and clipped labels.

### Visible-Content SVG Audit (`renderer/render.py:verify_svg_agreement`)
Parses the final SVG XML and rejects:
- Any `style`, `opacity`, `display`, `visibility`, `clip-path`, or `mask` attribute overrides.
- Missing/extra/duplicate semantic node or edge IDs (excluding `legend-only`).
- Mismatched symbol transforms, junction dots, valve open/closed fills, check-valve rotations, label text, stroke colors/widths/dasharrays, hop arcs, underpass breaks, full path `d` strings, or arrow transforms.

---

## 6. Solvers, Tasks & Counterfactual Mutations

### Deterministic Solvers (`solver/`)
- **`FlowEngine` (`flow_engine.py`):** Builds a `nx.MultiDiGraph` containing only `PROCESS_PIPE` edges and non-instrument nodes, excluding any stateful valve (`gate`, `ball`, `control`, `relief`) whose `state == "closed"` or tag is in `forced_closed_tags`. Methods: `build_fluid_graph()`, `is_reachable()`, `shortest_valid_path()`, `audit_directed_path()`.
- **`FaultEngine` (`fault_engine.py`):**
  - `find_isolation_valves(graph, src, dst)`: Tests every currently `open` manual valve (`gate`/`ball`) individually and returns sorted tags whose closure disconnects `src -> dst` (empty list if already unreachable).
  - `simulate_valve_stuck_closed(graph, src, fault_valve, target_equipment_tags)`: Forces `fault_valve` closed and returns sorted reachable equipment tags.
- **`SignalEngine` (`signal_engine.py`):** `direct_process_neighbors()` (undirected 1-hop `PROCESS_PIPE`, ignoring valve state) and `direct_signal_neighbors()` (undirected 1-hop `SIGNAL_LINE`).

### Five Reasoning Tasks (`generator/task_builder.py`)

| `TaskType` | Expected JSON Schema | Scoring (`primary`, `secondary`) |
| --- | --- | --- |
| `FLOW_REACHABILITY` | `{"reachable": "boolean"}` | Exact match (`0.0`/`1.0`), `None` |
| `ISOLATION_VALVE_ID` | `{"critical_valves": "sorted list of strings"}` | Set F1, Exact match |
| `VALVE_FAULT_IMPACT` | `{"reachable_vessels": "sorted list of strings"}` | Set F1, Exact match |
| `SIGNAL_VS_FLUID_DISCRIMINATION` | `{"pipe_connected_tags": "sorted list of strings"}` | Set F1, Exact match |
| `DIRECTED_PATH_AUDIT` | `{"path_valid": "boolean"}` | Exact match (`0.0`/`1.0`), `None` |

### Counterfactual Minimal-Edit Pairing (`generator/mutator.py`, `generator/pipeline.py`)
- **`VALVE_STATE_FLIP` (implemented):** Iterates over manual valves (`gate`/`ball`) sorted by tag, flips `open <-> closed`, and selects the first valve that inverts `FLOW_REACHABILITY` between primary source and primary non-vent sink.
- Layout geometry (`viewBox`, node `center`/`bbox`/`label_bbox`, edge `polyline`, `jumps`, `junctions`) is frozen; only the valve's `state` and its corresponding DEXPI `Note` in `*.dexpi.json` are updated.
- Generates paired `FLOW_REACHABILITY` tasks with shared `pair_id` (`<diagram_id>__pair_valve_state_flip`) and `pair_role` (`base` / `edit`).

---

## 7. Artifact & Directory Layout

### Dataset Directory (`outputs/diagrams/pid_<tier>_<seed>/`)
```text
outputs/diagrams/pid_<tier>_<seed>/
├── manifest.json                                   # DatasetManifest (schema_version=4, version="4.0.0")
├── base/
│   ├── pid_<tier>_<seed>.png                       # Rasterized PNG (long side = RENDERER_LONG_SIDE_PX)
│   ├── pid_<tier>_<seed>.manifest.json             # Per-diagram manifest with SHA-256 artifact hashes
│   └── artifacts/
│       ├── pid_<tier>_<seed>.svg                   # Custom SVG with embedded TTF and data-* attributes
│       ├── pid_<tier>_<seed>.graph.json            # CanonicalGraph (schema_version=4)
│       └── pid_<tier>_<seed>.dexpi.json            # Validated DEXPI 2.0.1 EngineeringModel JSON
└── edit/
    ├── pid_<tier>_<seed>__cf_valve_state_flip.png
    ├── pid_<tier>_<seed>__cf_valve_state_flip.manifest.json
    └── artifacts/
        ├── pid_<tier>_<seed>__cf_valve_state_flip.svg
        ├── pid_<tier>_<seed>__cf_valve_state_flip.graph.json
        └── pid_<tier>_<seed>__cf_valve_state_flip.dexpi.json
```
*(Note: When `tier=all`, `pid_all_<seed>/base/` contains `pid_easy_<seed>.*`, `pid_medium_<seed>.*`, and `pid_hard_<seed>.*`.)*

### Evaluation Results Directory (`outputs/results/pid_<tier>_<seed>_results/`)
- `eval_results.jsonl` — Line-delimited `EvalResult` JSON records.
- `diagnostic_report.md` — Executive leaderboard, per-task-type table, counterfactual vulnerability table, error taxonomy breakdown, and embedded chart links.
- `failure_gallery.md` — Categorized failure inspection gallery with base/edit comparisons.
- `task_gallery.md` — Full per-task prediction and ground-truth inspection log.
- `charts/` — `fig1_accuracy_by_difficulty.png`, `fig2_counterfactual_sensitivity.png`, `fig3_accuracy_vs_crossings.png`, `fig4_multimodal_vs_blind.png`.

---

## 8. Evaluation Harness, Caching & Grading

### Providers (`eval/providers.py`)
- **`gemini` (`GeminiProvider`):** Uses `google-genai` (`generate_content_stream`) with `response_mime_type="application/json"` and `ThinkingConfig(include_thoughts=True)` (falls back gracefully if a model rejects thinking config). Reads API key from `api_key_env` in `.env` / environment.
- **`openrouter`, `openai`, `local`, `openai_compatible` (`OpenAICompatibleProvider`):** Uses `openai` SDK with streaming (`stream=True`, `stream_options={"include_usage": True}` with fallback). Extracts reasoning deltas from `reasoning`, `reasoning_content`, or `reasoning_details`. Non-`local` providers require `base_url` in config.

### SQLite Cache & Audit Log (`eval/cache.py`)
Located at `<output_dir>/database.sqlite` (default `outputs/database.sqlite`):
- **`cache` table:** Keyed by SHA-256 of `provider | model_id | model_parameters | task_id | image_hash | prompt_mode | prompt_text | schema_version`. Stores cleaned response payload (excluding `reasoning` text).
- **`request_logs` table:** Append-only timestamped log of every `cached`, `live`, and `error` request, storing `request_json`, `response_json`, and separated `thinking_tokens`.

### Grader & 5-Tier Error Precedence (`eval/grader.py`)
`DeterministicGrader` parses raw JSON (stripping optional markdown fences), normalizes types (e.g. `"true"/"false"/"yes"/"no"/1/0` -> `bool`, case-insensitive stripped tag sets), and classifies any prediction with `primary_score < 1.0` in strict precedence order:
1. `JSON_PARSE_ERROR` — unparseable JSON or missing/wrong-typed schema key.
2. `VISUAL_BLINDNESS_VALVE` — paired `VALVE_STATE_FLIP` base and edit predictions are identical.
3. `VISUAL_BLINDNESS_DIRECTION` — incorrect `DIRECTED_PATH_AUDIT`.
4. `SIGNAL_FLUID_CONFUSION` — incorrect `SIGNAL_VS_FLUID_DISCRIMINATION`, or a set-task prediction includes a signal neighbor or signal tag prefix (`LT-`, `FT-`, `TT-`, `PT-`, `FIC-`, `TIC-`, `PIC-`).
5. `MULTI_HOP_REASONING_ERROR` — all remaining reasoning errors.

### Diagnostic Metrics (`report/metrics.py`)
- **Overall / Per-Tier / Per-Task Accuracy:** Mean `primary_score` on `multimodal` results.
- **Blind Baseline & Visual Gain:** Mean `primary_score` on `text_only` results; `visual_gain = overall_acc - blind_acc`.
- **Counterfactual Flip Sensitivity (CFS):** Fraction of multimodal counterfactual pairs where *both* `base` and `edit` achieve `primary_score >= 1.0`.
- **Stubbornness Rate:** Fraction of parseable multimodal pairs where `base.parsed_json == edit.parsed_json`.
- **Accuracy vs. Crossings:** Mean `primary_score` bucketed by `achieved_knobs.crossing_count`.

---

## 9. CLI & Configuration Reference

Entry point: `valvecheck` (`src/valvecheck/cli.py`). Default config: `configs/default_config.yaml`.

| Command | Key Options | Behavior |
| --- | --- | --- |
| `valvecheck generate` | `--config`, `--seed` (repeatable or extra positional ints), `--tier` (`easy`/`medium`/`hard`/`all`), `--output` | Generates per-seed `pid_<tier>_<seed>/` datasets (base + counterfactual pairs + tasks + manifest). |
| `valvecheck validate` | `--config`, `--dataset` (file or dir) | Runs `SVGAuditor` across resolved manifests (hashes, `layout.audit`, `verify_svg_agreement`). Exits non-zero on failure. |
| `valvecheck evaluate` | `--config`, `--dataset`, `--output`, `--rpm`, `--max-calls`, `--retry true\|false` | Runs `EvalRunner` over enabled models (`enabled: true` in YAML), writes `eval_results.jsonl`, and auto-generates reports + charts. |
| `valvecheck run-all` | `--config`, `--seed`, `--tier`, `--max-calls`, `--retry true\|false` | End-to-end `generate` -> `validate` -> `evaluate` (with reports). |
| `valvecheck viewer` | `--config`, `--diagrams`, `--results`, `--host`, `--port`, `--no-open` | Launches the local Web UI (`http://127.0.0.1:8765`) for generating, validating, evaluating, and inspecting runs. |

### YAML Config Schema (`configs/default_config.yaml`)
- Top-level: `seed`, `output_dir`.
- `dataset`: `tier`, `output`, `edit_types`, `task_types`.
- `validate`: `dataset`.
- `evaluation`: `dataset`, `results_dir`, `rpm`, `temperature`, `max_output_tokens`, `include-blind-baseline`, `retry`, `max_calls`, `models` (list of `{enabled: bool, provider, model_id, base_url, api_key_env}`).
- Renderer constants (`RENDERER_LONG_SIDE_PX = 1500`, `RENDERER_BACKEND = "resvg-py"`) live in `src/valvecheck/renderer/symbols.py`.

---

## 10. Development, Testing & Extension Guidelines

### Setup & Test Commands
```bash
pip install -r requirements.txt
pip install -e .
pytest -v
```

### Test Suite Coverage (7 test modules)
- `tests/test_generator_pipeline.py` — DEXPI validation/reload, projection invariants, all 9 composition families, motif interface binding, determinism, layout/crossing/arrow/label/hop audits, visible-SVG mutation rejection, font-locking.
- `tests/test_solver.py` — `FlowEngine`, `FaultEngine`, `SignalEngine` semantics.
- `tests/test_mutator.py` — `VALVE_STATE_FLIP` reachability inversion & pixel-locality verification.
- `tests/test_renderer.py` — Dataset generation, tasks/pairs, `SVGAuditor`, CLI `generate`/`validate`/`evaluate --max-calls 0`.
- `tests/test_grader.py` — `ResponseCache` + `request_logs`, `DeterministicGrader`, `EvalRunner` throttling/caching/blind baseline/reasoning streams, CLI multi-manifest evaluation.
- `tests/test_report.py` — `MetricsAggregator`, `ChartBuilder`, `ReportGenerator`, CLI help/validation UX.
- `tests/test_viewer.py` — `ViewerDataStore`, HTTP GET/POST routing, path-traversal rejection, `JobManager` generate/validate/evaluate/cancel flows.

### Common Extension Checklists
- **Adding a new symbol or node type:** Update `schemas.py` (`NodeType` + type sets), `generator/motifs.py` (`DEXPI_TYPES`, `PREFIX`), `dexpi/semantic.py` (`CLASSES`/`INSTRUMENTS`), `renderer/symbols.py` (`SYMBOL_SPECS`, `glyph()`), `renderer/layout.py` (`LEGEND_SYMBOL_ITEMS`), and `renderer/render.py:verify_svg_agreement()`.
- **Adding a new topology family:** Implement `_build_<name>(spec, rng)` in `generator/compose.py`, register in `BUILDERS` and `FAMILIES_BY_TIER[tier]`, and ensure `test_composition_families_structural_connectivity` and `test_motif_interface_metadata_complete_and_non_overlapping` pass.
- **Adding a new counterfactual edit type:** Implement mutation in `generator/mutator.py`, keep layout geometry frozen (verify pixel locality via `SVGAuditor.audit_counterfactual_locality`), update DEXPI snapshot if semantic state changes, and add tests in `tests/test_mutator.py`.
- **Adding a new VLM provider:** Subclass `VLMProvider` in `eval/providers.py`, register in `create_provider()`, and ensure reasoning chunks stream via `on_reasoning_chunk` if supported.
