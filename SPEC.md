# Engineering Specification: ValveCheck (Track 2 — Visual Task Factory)

**Event:** Innodata AI Hackathon 2026 (Powered by Hack2skill)

**Track:** Track 2 — Visual Problem & Model Evaluation (Visual Task Factory)

**Submission Deadline:** December 6, 2026

**Grand Finale:** December 20, 2026 (New Delhi)

**Version:** 4.0.0 (Graph-First Motif Pipeline Integrated)

## 1. Executive Summary & Problem Framing

### 1.1 Project Overview

**ValveCheck** is a deterministic, end-to-end synthetic data pipeline and diagnostic evaluation framework that generates **Industrial Piping & Instrumentation Diagrams (P&IDs)** alongside mathematically verified visual reasoning tasks to stress-test frontier Vision-Language Models (VLMs).

Instead of relying on AI image generators (which hallucinate geometry) or subjective human/LLM grading, ValveCheck adopts a **Graph-First Architecture**:

1. Procedurally synthesizes a structurally plausible synthetic process topology as a formal `networkx` graph.

2. Computes exact ground-truth answers via deterministic graph algorithms (BFS/DFS, cut-set analysis, directional flow simulation).

3. Renders the graph into crisp, high-resolution, collision-free ISA/ISO-inspired schematics (SVG + PNG) with an embedded visual legend.

4. Generates **Counterfactual Minimal-Edit Pairs** (identical layouts differing by a single micro-visual detail) to isolate genuine visual perception from language-model guessing.

5. Benchmarks multiple frontier VLMs through a cached, schema-enforced evaluation harness and outputs structured diagnostic findings.

**Scope:** Synthetic proxy for real P&IDs, not engineering-correct or HAZOP-valid. Prioritize unambiguity and verifiability over realism. The graph-first motif generator, pyDEXPI 2.0.1 semantic validation/projection, orthogonal A* layout, custom SVG renderer, font-locked `resvg-py` rasterizer, canonical v4 schemas, directed solvers, `VALVE_STATE_FLIP` counterfactual mutator, task builder, and `generate`/`validate` CLI commands are implemented; the multi-VLM evaluation harness (`evaluate`, `report`, `export-spotcheck`, `run-all`), `CROSSING_TYPE_SWAP`, and optional scan degradation remain upcoming.

### 1.2 Real-World Application & Why Errors Matter

P&IDs are the primary engineering blueprints used across oil & gas, chemical processing, pharmaceuticals, power generation, and water treatment facilities. Engineers rely on them daily for:

* **HAZOP (Hazard and Operability) Safety Studies:** Tracing potential overpressure, contamination, or backflow pathways.

* **Lockout/Tagout (LOTO) Isolation:** Identifying which exact manual valves must be closed before maintenance crews open a vessel or pipe.

* **Legacy Blueprint Digitization:** Converting decades of scanned plant drawings into structured digital twins.

**Why Visual Errors Are Critical:** In a P&ID, micro-level visual conventions govern physical plant safety. Misreading a **solid (closed) valve bowtie** as **hollow (open)**, ignoring a **one-way check valve arrow**, confusing a **connected pipe tee dot** with a **non-connected bridge hop**, or mistaking a **dashed instrument signal line** for a **solid process pipe** can cause hazardous chemical exposure, backflow damage, or failed emergency isolation.

### 1.3 Alignment with Hackathon Judging Criteria

| Criterion | Weight | Architectural Guarantee | 
| ----- | ----- | ----- | 
| **Working Implementation** | 25% | Pure Python + Dockerized single-command CLI (`valvecheck run-all`) with deterministic seeding, zero external simulator dependencies, and API response caching. | 
| **Accuracy & Validation** | 25% | Graph-derived ground truth (zero LLM-as-a-judge), automated SVG DOM integrity tests, bounding-box overlap checks, text-only blind baseline, and manual spot-check audit log. | 
| **Meaningful Variation** | 20% | 5 distinct reasoning task types, 3 structural complexity tiers, and 2 initially supported counterfactual mutation classes that flip ground truth without changing layout geometry. |
| **Originality & Engineering** | 15% | Niche industrial domain; custom Manhattan orthogonal pipe router with automated bridge-hop crossing resolution and embedded per-image legends. | 
| **Practical Impact & Clarity** | 15% | Directly grounded in industrial safety (HAZOP/LOTO); automated diagnostic charts (Accuracy vs. Crossings, Counterfactual Flip Sensitivity, Error Taxonomy) and side-by-side failure gallery. | 

## 2. System Architecture

### 2.1 Graph-First, DEXPI-Backed Pipeline

`seed + resolved config -> motif instances (motifs.py / compose.py) -> DEXPI 2.0.1 EngineeringModel (dexpi/semantic.py) -> validated snapshot & projection -> constrained grid layout & A* routing (renderer/layout.py) -> custom SVG & visible-content audit (renderer/render.py) -> font-locked resvg-py PNG (2700px native + 1500px reference) -> atomic hash-verified publication -> dataset manifest + tasks`

* Ground truth comes from construction, never from image analysis, OCR, or visual inference. `*.dexpi.json` is the validated DEXPI 2.0.1 semantic authority; `dexpi/semantic.py` validates before serialization and after reload, and projects only from the reloaded model.
* Use `networkx.MultiDiGraph` / `DiGraph` for graph queries and parallel-edge support only. Do not use NetworkX layouts for drawing.
* Every diagram must be structurally plausible, visually representative of real P&ID challenges, and support questions with one verifiable answer. Engineering correctness, physical simulation, and HAZOP validity are outside scope.
* Enforce structural rules in motif constructors and composition operations. Independent geometry (`layout.audit`) and visible-SVG (`render.verify_svg_agreement`) gates also reject violations before publication.
* Publish only complete, atomically staged, hash-verified diagram bundles. Failed attempts produce deterministic retry records, not benchmark samples.

### 2.2 Semantic Interchange & Rendering Boundary

* **DEXPI 2.0.1 semantic authority:** `src/valvecheck/dexpi/semantic.py` constructs and validates full `EngineeringModel` instances via `pydexpi.validation.default_validator.validate` both before serialization (`*.dexpi.json`) and after round-trip reload. Manual valve states (`open`/`closed`) and process boundary roles (`source`/`sink`) are stored in referenced DEXPI `Note`s.
* **Custom SVG renderer:** `src/valvecheck/renderer/render.py` and `src/valvecheck/renderer/symbols.py` render directly from the projected, routed graph with semantic `data-*` attributes and a compact, content-filtered graphical legend (`data-role="legend-only"`).
* **Font-locked rasterization:** Rasterization uses `resvg-py` with system font discovery disabled (`skip_system_fonts=True`) and the exact measured TrueType font embedded in the SVG and passed explicitly to `resvg-py`, guaranteeing that measured font metrics match rendered pixels.

## 3. Module Boundaries

All paths below are under `src/valvecheck/`:

| Module | Responsibility |
| ----- | ----- |
| `schemas.py` | Versioned v4 canonical graph, node, port, edge, junction, jump, dataset manifest, task, eval, and audit Pydantic contracts. |
| `generator/motifs.py` | Parameterized motif constructors emitting nodes, links, typed external interfaces, and local grid/layout hints. |
| `generator/compose.py` | Seeded tier-aware composition across 6 topology families (`series_bypass`, `parallel_branches`, `parallel_pumps_branches`, `multi_source_train`, `nested_branch`, `multi_source_nested`). |
| `generator/tagger.py` | Globally unique diagram-local ISA-style tags with seeded RNG stream (`{seed}/{tier}/tags`). |
| `generator/pipeline.py` | Deterministic retry orchestration (`generate_one`), family validation (`validate_cli_family`), and multi-tier dataset generation (`generate_dataset`). |
| `dexpi/semantic.py` | pyDEXPI 2.0.1 `EngineeringModel` construction, round-trip validation, graph projection, and motif interface binding verification. |
| `renderer/symbols.py` | Versioned ISA/ISO-inspired SVG symbol library (`SYMBOL_LIBRARY_VERSION`), port anchors, state fills, check-valve rotations, and shared hop/underpass primitives. |
| `renderer/layout.py` | Constrained grid placement, reserved label/legend space, orthogonal A* routing, arrow placement, and strict reference-scale geometry audit (`layout.audit`). |
| `renderer/render.py` | Deterministic SVG assembly, visible-content DOM audit (`verify_svg_agreement`), font-locked `resvg-py` rasterization (`2700px` native + `1500px` reference), and atomic staged publication (`publish`). |
| `generator/mutator.py`, `generator/task_builder.py` | Minimal-edit counterfactual mutations (`VALVE_STATE_FLIP`) and graph-derived task generation across all 5 reasoning task types. |
| `solver/`, `validation/` | Directed flow (`FlowEngine`), isolation/fault (`FaultEngine`), signal discrimination (`SignalEngine`), and independent bundle/manifest/pixel-locality audits (`SVGAuditor`). |
| `cli.py`, `eval/`, `report/` | Tier-aware CLI (`generate`, `validate`, plus evaluation/reporting scaffolding). |

## 4. Canonical Graph and Artifact Contracts

### 4.1 Semantic and Routed Graph

`diagram_id.graph.json` contains:

* `schema_version`, `diagram_id`, canonical canvas dimensions and coordinate units.
* `nodes`: stable `id`, `type`, unique `tag`, `motif_instance_id`, role, typed ports, applicable valve state/orientation, symbol variant, symbol `bbox` and separate label bounding boxes.
* Node types cover tanks, vessels, pumps, heat exchangers, gate/check/control/relief valves, transmitters, controllers, junctions, headers, and explicit source/sink/vent boundaries. Additional demo equipment types require a defined symbol and solver mapping.
* Valves are explicit nodes with process ports, not decorations on edges. A control valve also has a signal-input port. Pump suction and discharge are distinct ports.
* `edges`: stable `id`, `type` (`PROCESS_PIPE` or `SIGNAL_LINE`), source/target node and port IDs, `direction` (`source_to_target`), ordered orthogonal `polyline`, arrow placement, and optional line number. Parallel edges retain separate identities.
* `junctions`: explicit junction-node references, coordinates and incident edge IDs. A real junction splits process edges at a shared node; coordinate coincidence never creates connectivity.
* `jumps`: crossing ID, coordinate, participating edge IDs, jumping edge, arc orientation and radius. A jump has no connectivity.
* Explicit instrument measurement references and roles. A dashed equipment-to-transmitter sensing link is a documented synthetic signal convention, not a fluid connection.
* Source/sink declarations, motif provenance and frozen routed-layout data sufficient to regenerate the vector drawing without solving layout again.

All coordinates use SVG viewBox units with origin at top-left, x rightward and y downward. Bounding boxes use `[x, y, width, height]`; polylines run from source port to target port. Raster dimensions and any degradation transform are recorded separately. Hop arcs are rendering geometry attached to the orthogonal centerline, not extra fluid paths.

### 4.2 Manifest

`diagram_id.manifest.json` contains:

* `schema_version`, `diagram_id`, master seed, per-diagram seed and named random-stream derivation.
* Complete resolved configuration and difficulty tier; requested and achieved equipment count, motif count, crossing count, line density, symbol-style variant, output resolution and scan-noise parameters.
* `motifs_used`: ordered/nested instance IDs, motif names/versions, resolved parameters, interface bindings and tag assignments.
* Generator, renderer, symbol-library, adapter (if used), dependency and font versions; configuration hash and reproducible environment identifier.
* Canvas/PNG dimensions, minimum text size at native and 1500-pixel long-side display, routing clearances, junction/jump counts and label metrics.
* Artifact paths and SHA-256 hashes for SVG, PNG and graph; optional import/interchange artifacts and hashes. No self-referential manifest hash.
* Validation status/results, deterministic retry count, any equipment-count reduction with reason, and degradation seed/transform.
* Optional counterfactual pair references and edit description.

Line density is total routed centerline length in the process drawing area divided by that area's size, normalized to a 1500-pixel long side (units: inverse pixels). Record process and signal contributions separately. Crossing count means non-connected geometric crossings; junctions are counted separately.

### 4.3 Required Outputs and Dataset Integration

For each accepted diagram, write these atomically staged, hash-verified files together under `outputs/dataset/diagrams/` with stem `pid_{tier}_{seed}_{family}`:

* `diagram_id.svg`
* `diagram_id.png` (`2700` px long-side native raster)
* `diagram_id_1500.png` (`1500` px long-side reference inspection raster)
* `diagram_id.graph.json` (`schema_version: 4`)
* `diagram_id.dexpi.json` (validated DEXPI 2.0.1 `EngineeringModel`)
* `diagram_id.manifest.json` (`schema_version: 4`)

A dataset-level `outputs/dataset/manifest.json` indexes per-diagram manifests and task records. Task JSON stores `task_id`, diagram/artifact references, task type, question, expected response schema, graph-derived answer, solver evidence, tier and optional pair metadata. Graphs, manifests and answers are evaluator artifacts; VLM input includes only the image, question and response instructions.

## 5. Motif Composition and Structural Plausibility

### 5.1 Initial Library: Ten Parameterized Motifs

Each function accepts explicit parameters and a seeded RNG and emits a graph fragment, typed external interfaces, local grid/layout hints, and structural constraints.

| Motif | Required contents and bindings |
| ----- | ----- |
| Pump train | Suction isolation valve -> pump -> discharge check valve and isolation valve; one suction and one discharge port on the pump. |
| Control loop | Transmitter -> controller -> control valve via dashed signals; measurement reference to a process node/line and process inlet/outlet on the valve. |
| Exchanger bypass | Split junction, exchanger branch, bypass branch with isolation valve, merge junction. |
| Tank level/outlet | Tank or vessel, level transmitter, outlet isolation valve and explicit feed/outlet interfaces. |
| Relief discharge | Protected process interface -> relief valve -> header, tank or explicit vent sink. |
| Duty/standby pumps | Split/merge junctions and two pump trains with independent isolation and correctly directed checks. |
| Mixer | Two incoming branches with isolation valves merging at an explicit tee. |
| Splitter | One incoming branch splitting at a tee into isolated outgoing branches. |
| Exchanger train | One or more series exchangers with inlet/outlet isolation and optional temperature instrumentation. |
| Vessel transfer | Upstream vessel/tank, transfer pump train and downstream vessel/tank with explicit source/sink roles. |

Nested motifs retain parent/child provenance; flattening must not duplicate components or tags. Vary motif count, compatible ordering, permitted valve types/states, and tag numbers. Never randomly substitute a check or relief valve for an isolation/control role.

### 5.2 Composition Rules

Chain motifs predominantly left-to-right. Nest branches in reserved lanes, connect only compatible interfaces, and allocate additional source/sink boundaries where a motif requires them. Every exported port is bound exactly once or represented by an explicit terminal boundary; unused decorative ports are not exposed.

* Every pump has exactly one incoming suction process connection and one outgoing discharge process connection.
* Check-valve orientation agrees with the directed process path.
* Every control valve has a controller driving its signal port; control-loop motifs include the transmitter-to-controller link.
* Every relief discharge terminates at a declared header, tank or vent. A header must itself be an explicit terminal sink or connect onward to one.
* No dangling ports or unconnected equipment. Instruments belong to a connected measurement/control subsystem.
* Every process edge has one direction. In the structural graph, every process component lies on a directed source-to-sink path; initial motifs form an acyclic process network.
* Structural connectivity is checked ignoring valve closure. The operating graph may have blocked paths, which are legitimate question cases.
* Tags are globally unique within a diagram and use a documented ISA-style prefix map: e.g. `P-101`, `TK-102`, `HX-103`, `V-305`, `CV-306`, `FCV-307`, `PSV-308`, `FT-101`, `PIC-204`. Vessel tags use a separate prefix such as `VES` to avoid confusing manual valves. Internal junctions have unique IDs/tags even if unlabeled.

### 5.3 Difficulty Knobs

Equipment count includes pumps, tanks, vessels and exchangers; excludes valves, instruments, junctions and boundary markers. Record total node count separately.

| Tier | Equipment | Target jumps | Routing density | Presentation |
| ----- | ----- | ----- | ----- | ----- |
| EASY | 5–7 | 0–1 | Low, generous lanes | Clean; canonical symbols; no scan degradation. |
| MEDIUM | 8–11 | 2–4 | Moderate, more branches | Clean; approved style variants permitted. |
| HARD | 12–15 | 5–7 | Higher within clearance limits | Optional title block, line numbers and scan degradation. |

All tiers use 2000–3000-pixel long-side PNGs. Configuration supplies density targets, motif counts, style and resolution independently; tiers are defaults, not permission to violate readability. Record actual achieved knobs. If a candidate is too dense, reroute or reduce equipment/motif count instead of shrinking text. Keep equipment within 5–15; reclassify a sample if reduction changes its tier, or reject it when a fixed-tier request cannot be met.

## 6. Layout, Symbols and Raster Rendering

### 6.1 Constrained Grid Layout

* Place motif blocks and their nodes on a grid with roughly left-to-right process flow, using local hints and reserved branch/instrument lanes.
* Route process and signal centerlines orthogonally using fixed lanes or grid A* with deterministic tie-breaking. No NetworkX drawing layouts.
* Treat symbol bounds, label boxes, legend/title blocks and their clearance margins as routing obstacles. Only declared port entry/exit corridors may intersect their own symbol boundary.
* Reserve label lanes before routing; route labels and lines jointly through deterministic retries. Text inside its own instrument bubble is intentional; other label/symbol and label/line overlap is prohibited.
* At a 1500-pixel long-side reference display, require at least 6 px between unrelated parallel line strokes and at least 4 px label-to-line/symbol clearance. Keep hops, arrows and junction dots clear of bends, labels and symbols, with clearance at least their own footprint plus 4 px.
* Reject coincident unrelated segments, near-touching endpoints, unresolved tangencies and crossings with insufficient room for an unmistakable marker.

### 6.2 Dataset-Wide Visual Contract

* Solid lines are process pipes; dashed lines are signals. Color is optional reinforcement, never the only differentiator.
* Every process edge has a visible arrowhead aligned source-to-target. Arrowheads indicate the allowed direction even when a valve blocks flow; no bidirectional pipe semantics. Signal arrows show sensing/control direction.
* Every non-connected line crossing, including signal/process crossings, has a line jump (hop arc). The jumping straight segment is replaced by an arc; do not draw an intact straight segment through the hop.
* A filled dot denotes a real graph junction only. Process and signal networks never join at a crossing. There are no unmarked crossings.
* Use our own ISA/ISO-inspired symbols for tank, vessel, pump, heat exchanger, gate/check/control/relief valves and instrument bubbles. These are a synthetic convention, not a claim of standards certification.
* Manual open/closed valve state is visibly encoded and explained in the legend. Control/relief valves also expose any solver-relevant state explicitly; do not infer automatic physical behavior or pressure thresholds.
* Style variants may change approved outlines/strokes but never direction, state, connection or line-type meanings. Use a consistent variant within each diagram and record it.
* Every image has a reserved, bordered LEGEND explaining every symbol/state used, arrows, solid/dashed lines, dots and jumps. Symbol recognition is not the tested skill.

### 6.3 Resolution and Readability

Write SVG directly from the routed graph using our symbol library, with stable semantic IDs/attributes for nodes, edges, labels, ports, arrows, junctions and hops, and the measured TrueType font embedded inline. Rasterize using font-locked `resvg-py` (`skip_system_fonts=True`, passing the exact measured TrueType font file) at a `2700` px long-side native resolution plus a `1500` px long-side reference inspection raster; pixel dimensions, not a DPI label alone, determine acceptance.

Tag and legend text must be at least 15 px tall at native output and at least 12 px at a 1500-pixel long-side downsample. Choose native font sizes accordingly and check actual font metrics and rendered readability. Keep labels non-overlapping and all task-relevant marks traceable at that reference size. Increase space or reduce node count rather than shrinking text.

Optional HARD-tier scan effects are seeded blur, noise and slight rotation applied after clean rendering. Keep the SVG and graph in canonical coordinates; record the canonical-to-PNG transform and degradation parameters, pad to prevent clipping, and recheck the final image at 1500 px. Reject degradation that obscures tags, states, arrowheads, dashes, dots or hops. Optional clean PNGs may be retained as audit artifacts.

## 7. Deterministic Questions and Counterfactuals

### 7.1 Solver and Task Semantics

Build the traversable graph from directed process edges only, excluding signal nodes/edges and blocking traversal through closed valves. Open valves permit passage only along the displayed direction. Pumps do not create extra edges or imply reverse flow. Signals never change valve state unless a question explicitly specifies a visible state change.

| Task type | Exact question contract | Response |
| ----- | ----- | ----- |
| `FLOW_REACHABILITY` | Can the named source reach the named target under displayed directions and states? | `reachable: boolean` |
| `ISOLATION_VALVE_ID` | For an initially reachable source/target, return all currently open manual isolation valves whose individual closure alone disconnects them. This is not an unspecified minimum-cut choice. | `critical_valves: sorted tag set` |
| `VALVE_FAULT_IMPACT` | Force one named valve closed; return all reachable members of an explicitly stated target-equipment set from the named source. | `reachable_vessels: sorted tag set` |
| `SIGNAL_VS_FLUID_DISCRIMINATION` | Return tags joined to the named node by one solid process edge, considering either endpoint and ignoring valve state; exclude dashed edges. Inline valves are nodes and therefore may be neighbors. | `pipe_connected_tags: sorted tag set` |
| `DIRECTED_PATH_AUDIT` | Is the supplied ordered node-tag sequence a traversable process path, with a directed process edge between each consecutive pair? | `path_valid: boolean` |

Specify target sets, direction rules, valve-state assumptions and empty-set meaning in templates. Questions must have one deterministic answer; multiple paths are allowed when they lead to the same requested answer. Solver traces are audit metadata, not additional model-output requirements.

### 7.2 Minimal-Edit Pairs

Initially support `VALVE_STATE_FLIP` and `CROSSING_TYPE_SWAP`. Freeze all layout, tags, legend content and random presentation choices across each pair. Include both relevant states/crossing conventions in the shared legend.

* Valve-state flips modify one eligible manual valve's state and its visual mark.
* Crossing swaps apply only to eligible process/process crossings: hop-to-dot inserts a junction and splits both directed edges; dot-to-hop reconnects two explicitly paired through-paths. Preserve existing direction markers and geometry outside the crossing patch.
* Both graphs must still satisfy every plausibility and ambiguity rule, including pump port counts and source-to-sink connectivity. Reject invalid edits or edits that do not change the task answer.
* Require identical image dimensions and pixel differences confined to the declared edit region. For degraded pairs, use identical noise/transforms and account for blur/rotation in that region.
* Reverse-check-valve and process/signal-type swaps are excluded from initial support because arbitrary swaps can violate the new direction/control contracts.

## 8. Acceptance and Reproducibility

### 8.1 Generation-Time Gates

1. **Construction:** Validate motif interfaces, pump degrees, controller links, relief destinations, unique tags and directed source-to-sink structure before routing.
2. **Geometry:** Verify ports, orthogonal routes, all intersections, dot/jump connectivity agreement, non-overlapping labels, lane clearance and unobstructed arrowheads.
3. **Render agreement:** Audit semantic SVG elements against graph IDs, symbols, states, directions and junction/jump records. Legend examples are identified separately from graph elements.
4. **Final-image readability:** Verify dimensions/text metrics, reference-scale clearance and final degradation checks. Use human spot-checks to assess actual legibility; geometry checks alone do not prove it. Image checks can reject artifacts but never create ground truth.
5. **Tasks/pairs:** Independently recompute answers, enforce template preconditions and pair answer changes, and check pixel-diff locality.
6. **Publication:** Verify artifact references/hashes and publish only bundles that pass every applicable gate.

Use bounded deterministic retries, recording rejection reasons and reductions. Exhausted attempts fail explicitly instead of silently relaxing any invariant.

### 8.2 Seed Contract

Same seed plus the same resolved configuration, input graph (if imported), versioned code/assets and pinned environment produces the same diagram and serialized artifacts. The seed alone cannot override changes in configuration or renderer versions.

Derive separate deterministic RNG streams for motif selection, parameters/tags, layout retries, style and degradation from the master seed and stable diagram index. Use stable IDs, sorted serialization and deterministic traversal/tie-breaking; avoid random UUIDs, wall-clock timestamps and filesystem-order dependence in reproducible artifacts. Record operational timestamps outside hashed diagram artifacts.

Pin CairoSVG/Cairo, fonts and dependencies in the canonical Docker environment. Byte-identical PNG reproduction is guaranteed within that environment; cross-backend outputs require separate provenance and are not accepted as canonical substitutes.

### 8.3 Verification Plan

* Hand-verified motif/solver cases for series and parallel paths, blocked valves, directed checks, controller links, relief sinks, hop/dot semantics and signal exclusion.
* Seeded generation across all tiers, all ten motifs and approved variants, including deliberately dense candidates that must be reduced or rejected.
* Graph/manifest schema round trips, semantic SVG agreement, crossing/clearance audits and reproducible artifact hashes.
* Counterfactual answer-change and pixel-locality tests.
* At least 15 human-reviewed diagrams, stratified across tiers and pairs, inspected at a 1500-pixel long side with recorded tag/trace readability and answer agreement.
* A stratified text-only baseline to measure language-only guessing; report observed results without assuming chance performance.

## 9. Multi-VLM Evaluation Harness & Diagnostic Metrics

### 9.1 Model Evaluation Matrix (Budget-Friendly Strategy)

The harness supports pluggable API providers (`src/eval/providers.py`) so it runs smoothly on **hackathon credits or \$0 free tiers**:

1. **Google Gemini Family (Google AI Studio Free Tier / Hackathon Credits):**

   * `gemini-2.5-flash` (or latest available Gemini Flash model on AI Studio)

   * `gemini-2.5-pro` (or Gemini Flash-Lite for size-scaling comparison)

2. **Open-Weight Multimodal Models (OpenRouter Free / Low-Cost Tier):**

   * `qwen/qwen2.5-vl-72b-instruct` (or latest Qwen-VL / Gemma-3/4 vision model available)

   * `meta-llama/llama-3.2-90b-vision-instruct` (or Llama 4 Scout/Maverick Vision)

3. **Optional Frontier Comparison (if credits permit):**

   * Claude / GPT frontier vision model for a 3-family comparison.

*Every model identifier, version, and API provider used is automatically logged into `outputs/report/diagnostic_report.md` for full hackathon transparency.*

### 9.2 Standardized Prompting Protocol

* **System Prompt:**

  > "You are solving a synthetic P&ID visual reasoning task. Follow the directed-flow conventions without inferring physical behavior beyond the legend. Rely strictly on the visual diagram and its embedded legend. Respond ONLY with a valid JSON object matching the requested schema. Do not include markdown fences or commentary outside the JSON."

* **Decoding Parameters:** `temperature = 0.0`, `max_output_tokens = 256` (or `512` if testing optional chain-of-thought reasoning field `"reasoning"` inside JSON).

* **Caching & Resilience:**

  * Every response is cached in `outputs/eval/cache.sqlite` keyed by `sha256(provider + model_id + model_parameters + task_id + image_hash + prompt_mode + prompt_text + schema_version)`.

  * Re-running `evaluate` skips completed calls automatically.

  * Configurable `--rpm` throttle (default `10` requests/min for free tiers) + exponential backoff on HTTP 429/503.

  * Cost & quota guardrails: `--dry-run` (validates prompts and prints estimated API call count without calling any provider) and `--max-calls N` (caps live API requests per invocation).

### 9.3 Deterministic Grading & Mathematical Metrics

**Primary vs. Secondary Score Contract:**

| Task Type | `primary_score` | `secondary_score` |
| ----- | ----- | ----- |
| `FLOW_REACHABILITY` | Binary Exact Match on `reachable` (`0.0` / `1.0`) | `null` |
| `ISOLATION_VALVE_ID` | Set F1 on `critical_valves` (`[0.0, 1.0]`) | Exact Set Match (`0.0` / `1.0`) |
| `VALVE_FAULT_IMPACT` | Set F1 on `reachable_vessels` (`[0.0, 1.0]`) | Exact Set Match (`0.0` / `1.0`) |
| `SIGNAL_VS_FLUID_DISCRIMINATION` | Set F1 on `pipe_connected_tags` (`[0.0, 1.0]`) | Exact Set Match (`0.0` / `1.0`) |
| `DIRECTED_PATH_AUDIT` | Binary Exact Match on `path_valid` (`0.0` / `1.0`) | `null` |

1. **Binary Exact Match (for `FLOW_REACHABILITY` & `DIRECTED_PATH_AUDIT`):**
   

   $$
   \text{Accuracy} = \frac{1}{N} \sum_{i=1}^{N} \mathbb{I}(\hat{y}_i = y_i)
   $$

2. **Set F1 Score (for `ISOLATION_VALVE_ID`, `VALVE_FAULT_IMPACT`, `SIGNAL_VS_FLUID_DISCRIMINATION`):**
   Normalize tags (uppercase, stripped whitespace). Given predicted tag set $\hat{S}$ and ground-truth set $S$:
   

   $$
   \text{Precision} = \frac{|\hat{S} \cap S|}{|\hat{S}|}, \quad \text{Recall} = \frac{|\hat{S} \cap S|}{|S|}, \quad F_1 = \frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}
   $$

   
   (Edge case: if both $\hat{S}$ and $S$ are empty, $F_1 = 1.0$.)

3. **Counterfactual Flip Sensitivity (CFS — Headline Diagnostic Metric):**
   For each minimal-edit pair $p = (x_{\text{base}}, x_{\text{edit}})$ where $y_{\text{base}} \neq y_{\text{edit}}$:
   

   $$
   \text{CFS} = \frac{1}{|P|} \sum_{p \in P} \mathbb{I}(\hat{y}_{\text{base}} = y_{\text{base}} \land \hat{y}_{\text{edit}} = y_{\text{edit}})
   $$

   
   Also compute **Stubbornness Rate** (fraction of pairs where the model predicted the *identical* answer on both images despite the visual edit):
   

   $$
   \text{Stubbornness} = \frac{1}{|P|} \sum_{p \in P} \mathbb{I}(\hat{y}_{\text{base}} = \hat{y}_{\text{edit}})
   $$

4. **Visual Gain over Blind Baseline (**$\Delta_{\text{vis}}$**):**
   

   $$
   \Delta_{\text{vis}} = \text{Accuracy}_{\text{multimodal}} - \text{Accuracy}_{\text{text-only}}
   $$

### 9.4 Automated Error Classification (Deterministic Precedence)

Each failed prediction (`primary_score < 1.0`) is assigned exactly one diagnostic category using the following strict top-to-bottom precedence order:

1. `JSON_PARSE_ERROR`: Output was unparseable, not valid JSON, or missing required keys/types.

2. `VISUAL_BLINDNESS_VALVE`: Task belongs to a `VALVE_STATE_FLIP` counterfactual pair where the model produced identical predictions on both `base` and `edit`.

3. `VISUAL_BLINDNESS_CROSSING`: Task belongs to a `CROSSING_TYPE_SWAP` counterfactual pair where the model produced identical predictions on both `base` and `edit` (confused bridge hop with tee dot).

4. `VISUAL_BLINDNESS_DIRECTION`: Failed `DIRECTED_PATH_AUDIT`.

5. `SIGNAL_FLUID_CONFUSION`: Failed `SIGNAL_VS_FLUID_DISCRIMINATION`, OR predicted any `SENSOR` / signal-only tag as fluid-connected.

6. `MULTI_HOP_REASONING_ERROR`: All remaining failures (e.g., non-paired multi-hop traversal, cut-set identification, or paired tasks where the model flipped its answer in the wrong direction).

## 10. Diagnostic Reporting & Visualization Outputs

Running `valvecheck report` automatically builds `outputs/report/`:

1. **`diagnostic_report.md`:**

   * Executive Leaderboard Table (Model × Overall Acc, Easy/Med/Hard Acc, CFS, Stubbornness Rate, Blind Baseline Acc, JSON Compliance).

   * Per-Task-Type Breakdown Table.

   * Per-Edit-Class Counterfactual Vulnerability Table (exposing *which* visual cue breaks each model most severely).

   * Key Engineering Findings (auto-populated data-driven narrative).

2. **Diagnostic Charts (`outputs/report/charts/`):**

   * `fig1_accuracy_by_difficulty.png`: Grouped bar/line chart showing accuracy collapse from EASY → MEDIUM → HARD across models.

   * `fig2_counterfactual_sensitivity.png`: Heatmap or grouped bar chart of CFS across supported edit types (`VALVE_STATE_FLIP`, `CROSSING_TYPE_SWAP`).

   * `fig3_accuracy_vs_crossings.png`: Accuracy drop-off curve as the number of pipe crossings increases ($0 \to 7$).

   * `fig4_multimodal_vs_blind.png`: Side-by-side comparison comparing image-conditioned and text-only performance.

3. **`failure_gallery.md`:**

   * Automatically selects 4–6 dramatic failure cases (especially counterfactual pairs where a frontier VLM answered identically on both images) with embedded image paths, ground truth, and exact model outputs—ready to drop straight into Demo Day slides.

## 11. CLI and Configuration

Implemented commands (`generate`, `validate`) and upcoming evaluation/reporting commands:

```bash
valvecheck generate --config configs/default_benchmark.yaml --seed 42 --tier medium --count 10 --output outputs/dataset
valvecheck generate --tier hard --seed 42 --family nested_branch --output outputs/dataset --no-overwrite
valvecheck validate --dataset outputs/dataset/manifest.json
valvecheck export-spotcheck --dataset outputs/dataset/manifest.json --count 15
valvecheck evaluate --config configs/default_benchmark.yaml --include-blind-baseline
valvecheck report --results outputs/eval/eval_results.jsonl
valvecheck run-all --config configs/smoke_test.yaml --seed 42
```

`--tier` accepts `easy`, `medium`, `hard`, and `all`; `--count` sets diagrams per tier; `--family` selects a specific composition family validated against the requested tier(s). Explicit CLI values override config values. Invalid ranges or incompatible tier/family combinations fail clearly.

Canonical dependencies include NetworkX for graph algorithms, Pydantic for contracts, pyDEXPI for DEXPI 2.0.1 semantic validation/serialization, `resvg-py` (font-locked) for PNG rasterization, Pillow for font-metric measurement and image checks, and Typer/YAML for orchestration. Pin the rendering toolchain and fonts in Docker.

## 12. Implementation Sequence

1. Define versioned graph/manifest schemas, explicit valve nodes, ports, directed solver semantics and the pyDEXPI mapping boundary.
2. Implement the ten motifs, seeded composition and generation-time structural rules.
3. Implement grid layout, label reservations, orthogonal routing, symbols, crossing resolution, SVG and CairoSVG output.
4. Add per-diagram exports, deterministic retries, tier configuration and artifact reproduction checks.
5. Adapt tasks, valid counterfactuals, validators and evaluation/report artifact references.
6. Complete tier/style/degradation verification, human readability review, README and CLI documentation.

Each step must satisfy its applicable Section 8 acceptance gates before publishing benchmark artifacts.

## 13. Deliverables and Documentation

* Modular implementation with `motifs.py`, `compose.py`, `tagger.py`, `pipeline.py`, `dexpi/semantic.py`, `layout.py`, `symbols.py`, and `render.py`.
* Seeded tier-aware CLI (`valvecheck generate`, `valvecheck validate`) and pinned reproducible environment.
* Per-diagram SVG, high-resolution PNG (`2700px` native + `1500px` reference), canonical v4 ground-truth graph JSON, validated DEXPI 2.0.1 JSON, and manifest JSON.
* Representative samples spanning motifs, tiers and supported counterfactuals, with validation evidence.
* README explicitly stating: **“ValveCheck generates a synthetic proxy for real P&IDs. Diagrams are structurally plausible reasoning benchmarks, not engineering-correct or HAZOP-valid designs.”**
* README documenting generation/reproduction commands, visual conventions, difficulty knobs, schema/artifact meanings, pyDEXPI's semantic role and readability constraints.
* Evaluation reports, blind-baseline findings and failure galleries linked to the versioned dataset artifacts.
