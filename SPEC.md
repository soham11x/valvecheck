# Engineering Specification: ValveCheck (Track 2 — Visual Task Factory)

**Event:** Innodata AI Hackathon 2026 (Powered by Hack2skill)

**Track:** Track 2 — Visual Problem & Model Evaluation (Visual Task Factory)

**Submission Deadline:** December 6, 2026

**Grand Finale:** December 20, 2026 (New Delhi)

**Version:** 1.1.0 (Hardened Specification)

## 1. Executive Summary & Problem Framing

### 1.1 Project Overview

**ValveCheck** is a deterministic, end-to-end synthetic data pipeline and diagnostic evaluation framework that generates **Industrial Piping & Instrumentation Diagrams (P&IDs)** alongside mathematically verified visual reasoning tasks to stress-test frontier Vision-Language Models (VLMs).

Instead of relying on AI image generators (which hallucinate geometry) or subjective human/LLM grading, ValveCheck adopts a **Graph-First Architecture**:

1. Procedurally synthesizes a valid industrial plant topology as a formal `networkx` graph.

2. Computes exact ground-truth answers via deterministic graph algorithms (BFS/DFS, cut-set analysis, directional flow simulation).

3. Renders the graph into crisp, high-resolution, collision-free ISA-5.1 style schematics (SVG + PNG) with an embedded visual legend.

4. Generates **Counterfactual Minimal-Edit Pairs** (identical layouts differing by a single micro-visual detail) to isolate genuine visual perception from language-model guessing.

5. Benchmarks multiple frontier VLMs through a cached, schema-enforced evaluation harness and outputs structured diagnostic findings.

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
| **Meaningful Variation** | 20% | 5 distinct reasoning task types, 3 structural complexity tiers, and 4 counterfactual minimal-edit mutation classes that flip ground truth without changing layout geometry. | 
| **Originality & Engineering** | 15% | Niche industrial domain; custom Manhattan orthogonal pipe router with automated bridge-hop crossing resolution and embedded per-image legends. | 
| **Practical Impact & Clarity** | 15% | Directly grounded in industrial safety (HAZOP/LOTO); automated diagnostic charts (Accuracy vs. Crossings, Counterfactual Flip Sensitivity, Error Taxonomy) and side-by-side failure gallery. | 

## 2. System Architecture

### 2.1 High-Level Pipeline Diagram

```
                       +----------------------------+
                       |  CLI / Config (seed, tier) |
                       +-------------+--------------+
                                     |
                                     v
+------------------------------------+-------------------------------------+
| STAGE 1: GRAPH-FIRST TOPOLOGY & MUTATION ENGINE (src/generator/)         |
|  - GridTopologyBuilder: Builds valid plant DAG/Multigraph on R x C grid  |
|  - CounterfactualMutator: Clones base graph & applies 1 visual mutation  |
+------------------------------------+-------------------------------------+
                                     |
                    +----------------+----------------+
                    |                                 |
                    v                                 v
+------------------------------------+  +----------------------------------+
| STAGE 2: DETERMINISTIC SOLVER      |  | STAGE 3: ORTHOGONAL RENDERER     |
| (src/solver/)                      |  | (src/renderer/)                  |
|  - Process-flow BFS/DFS engine     |  |  - Manhattan pipe router         |
|  - Check-valve directionality      |  |  - Intersection detector         |
|  - Signal vs. process separation   |  |    (Tee Dot vs. Bridge Hop)      |
|  - Cut-set & fault simulator       |  |  - ISA-5.1 SVG symbol library    |
|  - Produces Ground Truth + Trace   |  |  - Embedded corner legend        |
+------------------+-----------------+  |  - SVG -> High-Res PNG (1600px+) |
                   |                    +-----------------+----------------+
                   |                                      |
                   +------------------+-------------------+
                                      |
                                      v
+-------------------------------------+------------------------------------+
| STAGE 4: RENDER & TASK VALIDATOR (src/validation/ & tests/)              |
|  - Bijection check: Every graph node/edge/valve exists in SVG DOM        |
|  - Geometry check: Zero label-to-pipe or symbol-to-symbol collisions     |
|  - Counterfactual check: Verify GT(base) != GT(counterfactual)           |
+-------------------------------------+------------------------------------+
                                      |
                                      v
+-------------------------------------+------------------------------------+
| STAGE 5: VLM EVAL HARNESS & DIAGNOSTIC REPORTER (src/eval/, src/report/) |
|  - Disk-cached API clients (Gemini, OpenRouter/Open-Weight, etc.)        |
|  - Multimodal Run + Text-Only Blind Baseline Run                         |
|  - Strict JSON parser & deterministic grader (Exact Match, Set F1, CFS)  |
|  - Generates Markdown report, CSV metrics, PNG plots, Failure Gallery    |
+--------------------------------------------------------------------------+

```

## 3. Repository & Directory Structure

```
valvecheck/                       # Repository root (package: valvecheck, CLI: valvecheck)
├── Dockerfile                    # Reproducible judge environment (Python 3.11 + Cairo)
├── docker-compose.yml            # Optional local orchestration
├── pyproject.toml                # Package metadata, dependencies, CLI entrypoint
├── requirements.txt              # Pinned dependencies for reproducible installs
├── .env.example                  # Template for API keys (GEMINI_API_KEY, OPENROUTER_API_KEY, etc.)
├── README.md                     # Setup, quickstart, architecture overview, declared models/tools
├── SPEC.md                       # This specification document
│
├── configs/
│   ├── default_benchmark.yaml    # Full benchmark generation & evaluation config
│   └── smoke_test.yaml           # Fast 6-task end-to-end verification config
│
├── src/
│   └── valvecheck/
│       ├── __init__.py
│       ├── cli.py                # Typer/Click CLI: generate, validate, evaluate, report, run-all
│       ├── schemas.py            # Pydantic v2 models for Graph, Task, EvalResult, Metrics
│       │
│       ├── generator/
│       │   ├── __init__.py
│       │   ├── grid_topology.py  # Procedural plant graph builder on discrete (r, c) grid
│       │   ├── tagger.py         # Deterministic ISA-5.1 tag allocator (TK-101, V-101, etc.)
│       │   ├── mutator.py        # Counterfactual minimal-edit generator (4 edit classes)
│       │   └── task_builder.py   # Synthesizes 5 distinct task types + strict prompt templates
│       │
│       ├── solver/
│       │   ├── __init__.py
│       │   ├── flow_engine.py    # Deterministic fluid-flow BFS/DFS respecting valves & check valves
│       │   ├── fault_engine.py   # Valve stuck-closed/open & isolation cut-set solvers
│       │   └── signal_engine.py  # Instrument signal-line vs. process-pipe graph queries
│       │
│       ├── renderer/
│       │   ├── __init__.py
│       │   ├── router.py         # Orthogonal Manhattan router & crossing/tee detector
│       │   ├── symbols.py        # Clean SVG primitives for ISA-5.1 equipment & valves
│       │   ├── legend.py         # Embedded visual legend box generator
│       │   ├── svg_canvas.py     # Full SVG assembly with semantic data-* attributes
│       │   └── rasterizer.py     # SVG -> High-res PNG via CairoSVG (300 DPI / 1600+ px)
│       │
│       ├── validation/
│       │   ├── __init__.py
│       │   ├── svg_auditor.py    # Verifies 1-to-1 graph-to-SVG bijection & zero label collisions
│       │   └── spot_check.py     # Exports HTML/CSV sheet for manual human audit of sample tasks
│       │
│       ├── eval/
│       │   ├── __init__.py
│       │   ├── cache.py          # SQLite disk cache keyed by (model, task_id, prompt_hash)
│       │   ├── providers.py      # Unified VLM interface (Google Gemini, OpenRouter, OpenAI-compat)
│       │   ├── runner.py         # Batch evaluator with RPM rate-limiting, retries & blind baseline
│       │   └── grader.py         # Deterministic JSON extraction, scoring & error classification
│       │
│       └── report/
│           ├── __init__.py
│           ├── metrics.py        # Aggregates Accuracy, F1, CFS, Blind Baseline delta
│           ├── charts.py         # Matplotlib diagnostic plots saved as PNGs
│           └── generator.py      # Renders final Markdown diagnostic report + failure gallery
│
├── tests/
│   ├── test_solver.py            # Hand-verified unit tests for flow, check valves, tees, faults
│   ├── test_mutator.py           # Verifies counterfactual edits flip GT while preserving layout
│   ├── test_renderer.py          # Automated SVG DOM bijection & bounding-box collision tests
│   └── test_grader.py            # Unit tests for JSON extraction, exact match, set F1, CFS
│
├── outputs/                      # Generated artifacts (sample subset committed for submission)
│   ├── dataset/
│   │   ├── manifest.json         # Master index of all generated tasks & pairs
│   │   ├── tasks/                # Individual task JSON files
│   │   ├── svg/                  # Vector source diagrams
│   │   └── png/                  # High-resolution raster diagrams
│   ├── eval/
│   │   ├── cache.sqlite          # Persistent API response cache
│   │   └── eval_results.jsonl    # Raw + graded model predictions
│   ├── validation/
│   │   ├── audit_report.json     # Automated renderer & solver integrity log
│   │   └── manual_spot_check.csv # Human-verified audit of 15+ generated diagrams
│   └── report/
│       ├── diagnostic_report.md  # Full technical findings report
│       ├── failure_gallery.md    # Side-by-side counterfactual failure breakdowns
│       └── charts/               # Diagnostic plots
│
└── docs/
    └── technical_writeup.md      # Hackathon submission narrative & declared models/tools

```

## 4. Data Models & Strict Schemas

All internal contracts are enforced with **Pydantic v2** (`src/valvecheck/schemas.py`).

### 4.1 Plant Graph Schema (`PlantGraph`)

A `PlantGraph` is the single source of truth for both the solver and the renderer.

* **Node Types (`NodeType` Enum):**

  * `TANK` (`TK-1xx`): Vertical cylindrical storage vessel (source or sink).

  * `PUMP` (`P-1xx`): Centrifugal pump circle with tangential discharge nozzle (active flow source).

  * `REACTOR` (`R-1xx`): Pressurized vessel with rounded top/bottom domes.

  * `HEAT_EXCHANGER` (`HX-1xx`): Circle with internal zig-zag coil symbol.

  * `SEPARATOR` (`S-1xx`): Horizontal drum vessel.

  * `SENSOR` (`PT-1xx`, `FT-1xx`, `TT-1xx`, `LT-1xx`): ISA-5.1 instrument bubble (circle with tag text inside).

  * `JUNCTION` (`J-1xx`): Explicit connected pipe tee (drawn as a solid 6 px black dot; no text label needed unless referenced).

* **Edge Types (`EdgeType` Enum):**

  * `PROCESS_PIPE`: Solid black line (`stroke-width: 3.0px`). Carries fluid.

  * `SIGNAL_LINE`: Dashed blue-slate line (`stroke: #2563EB`, `stroke-width: 2.0px`, `stroke-dasharray: 8,6`). Carries telemetry/control signals only; **never carries fluid**.

* **Inline Edge Components (`InlineComponent` Enum):**

  * `NONE`: Unobstructed pipe segment.

  * `VALVE_OPEN` (`V-1xx`): Hollow bowtie (white interior, bold black stroke). **Fluid passes.**

  * `VALVE_CLOSED` (`V-1xx`): Solid black-filled bowtie. **Fluid blocked.**

  * `CHECK_VALVE_FWD` (`CV-1xx`): Directional triangle + vertical stop bar aligned `source -> target`. **Fluid passes `source -> target` only.**

  * `CHECK_VALVE_REV` (`CV-1xx`): Directional triangle + vertical stop bar aligned `target -> source`. **Fluid passes `target -> source` only.**

* **Graph Representation Invariants:**

  * `PlantGraph` is backed by a `networkx.MultiDiGraph` keyed by unique `edge_id`s so two nodes can safely hold parallel pipes or a process pipe alongside a signal line without edge overwrites.

  * **Single Inline Component per Edge:** Each edge carries at most one `InlineComponent`. Series components (e.g., a valve followed by a check valve) are modeled via an intermediate waypoint/`JUNCTION` node, guaranteeing 1-to-1 symbol placement and SVG bijection.

  * **Sensor Isolation:** `SENSOR` nodes (`PT-*`, `FT-*`, `TT-*`, `LT-*`) are strictly terminal instrument endpoints connected exclusively by `SIGNAL_LINE` edges; fluid never enters or transits a sensor.

  * **Frozen `RoutedLayout` Contract:** Once `OrthogonalRouter` computes pixel polylines, inline symbol centers, and crossing coordinates for a base graph, those coordinates are stored in a `RoutedLayout` schema and reused verbatim by `CounterfactualMutator` so paired images remain pixel-identical outside the single mutated element.

### 4.2 Task Record Schema (`task_{id}.json`)

```
{
  "task_id": "pid_med_0042_base",
  "seed": 42042,
  "pair_id": "pair_0042",
  "pair_role": "base",
  "edit_type": null,
  "difficulty_tier": "MEDIUM",
  "task_type": "FLOW_REACHABILITY",
  "image_path": "outputs/dataset/png/pid_med_0042_base.png",
  "svg_path": "outputs/dataset/svg/pid_med_0042_base.svg",
  "visual_metrics": {
    "num_equipment": 6,
    "num_sensors": 2,
    "num_valves_open": 3,
    "num_valves_closed": 2,
    "num_check_valves": 2,
    "num_process_pipes": 9,
    "num_signal_lines": 2,
    "num_bridge_crossings": 3,
    "num_connected_tees": 2,
    "shortest_valid_hops": 4
  },
  "question": "Using the legend in the diagram, can process fluid travel from Pump P-101 to Reactor R-102 under the current valve and check-valve states? Ignore dashed instrument signal lines.",
  "expected_schema": {
    "reachable": "boolean"
  },
  "ground_truth": {
    "reachable": true,
    "valid_paths": [["P-101", "V-101", "CV-101", "HX-101", "V-104", "R-102"]],
    "blocking_components": []
  },
  "reasoning_trace": "Start at P-101 -> solid process pipe through open valve V-101 -> check valve CV-101 (aligned forward) -> HX-101 -> open valve V-104 -> arrives at R-102."
}

```

*(Note: `valid_paths` and `blocking_components` in `ground_truth` are stored as audit metadata and solver trace evidence; the model is graded strictly against `expected_schema`.)*

### 4.3 Evaluation Result Schema (`eval_results.jsonl`)

```
{
  "task_id": "pid_med_0042_base",
  "pair_id": "pair_0042",
  "pair_role": "base",
  "edit_type": null,
  "difficulty_tier": "MEDIUM",
  "task_type": "FLOW_REACHABILITY",
  "model_id": "gemini-2.5-flash",
  "prompt_mode": "multimodal",
  "raw_response": "{\"reachable\": false}",
  "parsed_json": {"reachable": false},
  "parse_success": true,
  "primary_score": 0.0,
  "secondary_score": null,
  "error_category": "VISUAL_BLINDNESS_VALVE",
  "latency_ms": 1420,
  "input_tokens": 980,
  "output_tokens": 14,
  "timestamp_utc": "2026-12-04T10:15:22Z"
}

```

## 5. Procedural Graph & Orthogonal Rendering Engine

Visual ambiguity is the #1 failure risk in Track 2. The layout and rendering engine enforces strict engineering invariants so that every generated diagram is **human-legible at a glance** and **provably collision-free**.

### 5.1 Discrete Grid Coordinate System

* Every diagram maps onto an $R \times C$ logical grid of equipment slots:

  * **EASY:** $2 \times 4$ grid (4–5 equipment nodes)

  * **MEDIUM:** $3 \times 4$ grid (6–7 equipment nodes)

  * **HARD:** $4 \times 5$ grid (8–10 equipment nodes)

* **Canvas Geometry:**

  * Cell Pitch: `CELL_W = 280 px`, `CELL_H = 220 px`

  * Outer Margins: `TOP = 90 px` (title bar), `LEFT = 80 px`, `RIGHT = 80 px`, `BOTTOM = 170 px` (dedicated strip for the embedded Legend Box so it NEVER overlaps the plant grid).

  * Minimum PNG output width: **1600 px** (scaled cleanly from SVG at 2x rasterization).

* **Dedicated Routing Channels:** Between every adjacent row $r$ and $r+1$ (and column $c$ and $c+1$), allocate 3 parallel sub-tracks spaced `22 px` apart. Edges are assigned unique sub-tracks to prevent overlapping parallel pipes.

### 5.2 Orthogonal Manhattan Router & Crossing Resolution

1. **Port Attachment:** Every equipment box exposes 4 canonical ports (`N`, `S`, `E`, `W`) at the midpoint of its bounding box.

2. **Segment Routing:** Each edge connects `port(u)` to `port(v)` via a sequence of strictly horizontal and vertical line segments (`L`, `Z`, or `U` shapes) traversing assigned routing tracks.

3. **Inline Symbol Placement:** Valves and check valves are placed at the exact geometric midpoint of the longest unobstructed straight segment of their edge (minimum clear segment length `>= 90 px`).

4. **Crossing & Tee Resolution (Coupled Graph-Geometry Contract):**

   * Compute all geometric intersections between horizontal segment $H_i$ and vertical segment $V_j$.

   * **Clearance Invariant:** Every geometric crossing $(x, y)$ must lie at least `>= 45 px` away from any pipe bend, equipment port, or inline valve/check-valve center; if violated, the router shifts the edge onto an alternate routing sub-track or rejects the candidate layout.

   * **Case A (Logical `JUNCTION` node):** Render a solid black circle (`r = 6.5 px`, `fill="#000000"`, `data-kind="junction"`) at the intersection point. Both paths merge cleanly.

   * **Case B (Non-connected crossing):** Split the vertical segment $V_j$ around the intersection $(x, y)$ by $\pm 10\text{ px}$ and insert a semicircular SVG arc (`A 10 10 0 0 1 x (y+10)`, `data-kind="crossing" data-type="BRIDGE_HOP"`) hopping cleanly over $H_i$.

   * **Counterfactual Crossing Coupling (`CROSSING_TYPE_SWAP`):** `OrthogonalRouter` runs *before* `CROSSING_TYPE_SWAP` mutation and records every valid process-pipe crossing `(edge_a_id, edge_b_id, x, y)` in `RoutedLayout`. To mutate **Hop → Tee**, `CounterfactualMutator` inserts a logical `JUNCTION` node at the exact frozen coordinate `(x, y)`, splits `edge_a` and `edge_b` in `PlantGraph` at that junction, and instructs the renderer to draw a solid black dot instead of the hop arc—leaving every other pixel on the canvas bit-for-bit unchanged. To mutate **Tee → Hop**, a 4-way orthogonal `JUNCTION` is merged back into two non-connected crossing edges at the same `(x, y)`.

   * **Invariant:** Two pipes NEVER meet at a 4-way cross without either an explicit solid dot (connected) or a bridge hop (disconnected).

### 5.3 ISA-5.1 Visual Symbol Standards (Zero Ambiguity)

| Component | Visual Design | Tag Format | Semantic SVG Attributes | 
| ----- | ----- | ----- | ----- | 
| **Storage Tank** | Vertical rectangle with elliptical caps (`64×86 px`), light slate fill (`#F8FAFC`), `2.5 px` black stroke | `TK-101` | `data-kind="node" data-type="TANK" data-tag="TK-101"` | 
| **Pump** | Circle (`r = 26 px`) + triangular base stand + top-right discharge stub | `P-101` | `data-kind="node" data-type="PUMP" data-tag="P-101"` | 
| **Reactor** | Tall rounded capsule (`60×90 px`) with subtle internal agitator symbol | `R-101` | `data-kind="node" data-type="REACTOR" data-tag="R-101"` | 
| **Heat Exchanger** | Circle (`r = 28 px`) with internal `M`-shaped coil polyline | `HX-101` | `data-kind="node" data-type="HEAT_EXCHANGER" data-tag="HX-101"` | 
| **Separator** | Horizontal rounded drum (`88×48 px`), light slate fill (`#F8FAFC`), `2.5 px` black stroke + internal vertical baffle line | `S-101` | `data-kind="node" data-type="SEPARATOR" data-tag="S-101"` | 
| **Instrument Sensor** | Crisp circle (`r = 22 px`), blue-tinted border (`#1E40AF`), centered tag | `PT-101` | `data-kind="node" data-type="SENSOR" data-tag="PT-101"` | 
| **Connected Tee (Junction)** | Solid black dot (`r = 6.5 px`, `#000000`) at pipe intersection | *(unlabeled unless queried)* | `data-kind="junction" data-tag="J-101"` | 
| **Bridge Crossing (Hop)** | Semicircular arc (`r = 10 px`) hopping vertical segment over horizontal segment | — | `data-kind="crossing" data-type="BRIDGE_HOP"` | 
| **Open Valve** | Two opposing triangles meeting at center (`34×22 px`), **pure white fill (`#FFFFFF`)**, `2.5 px` black outline | `V-101` (14 px bold above/beside) | `data-kind="component" data-type="VALVE_OPEN" data-tag="V-101"` | 
| **Closed Valve** | Identical bowtie geometry (`34×22 px`), **solid black fill (`#000000`)** | `V-102` | `data-kind="component" data-type="VALVE_CLOSED" data-tag="V-102"` | 
| **Check Valve** | Filled directional triangle (`20×18 px`) pointing into a thick `3.5 px` perpendicular stop bar | `CV-101` | `data-kind="component" data-type="CHECK_VALVE" data-dir="E"` | 
| **Process Pipe** | Solid `#0F172A` line, `3.0 px` width | — | `data-kind="edge" data-type="PROCESS_PIPE"` | 
| **Signal Line** | Dashed `#2563EB` line (`8,6`), `2.0 px` width | — | `data-kind="edge" data-type="SIGNAL_LINE"` | 

### 5.4 Mandatory Embedded Legend Box

Every single generated diagram includes a clean, bordered **Legend Box** anchored along the bottom strip of the canvas depicting:

1. Open Valve (Hollow Bowtie = Flow Allowed, Either Direction)

2. Closed Valve (Solid Black Bowtie = Flow Blocked)

3. Check Valve (Triangle + Bar = One-Way Flow in Arrow Direction Only)

4. Process Pipe (Solid Black Line = Carries Fluid, Bidirectional Unless Gated)

5. Instrument Signal Line (Dashed Blue Line = Data Only, No Fluid)

6. Connected Tee (Solid Black Dot = Pipes Joined) vs. Crossing (Semicircle Hop = Pipes Not Connected)

*Rationale:* Embedding the legend guarantees **sufficient image evidence** on every sample and eliminates any argument that a model failed due to unfamiliar industry conventions.

## 6. Task Taxonomy, Complexity Scaling & Counterfactual Pairs

### 6.1 Five Distinct Task Families

To achieve genuine **Meaningful Variation (20%)**, tasks test five distinct visual-logical operations rather than reworded templates:

1. **`FLOW_REACHABILITY` (Multi-Hop Traversal + Valve/Check-Valve Gating)**

   * *Question:* "Can process fluid flow from `{source}` to `{target}` under the current valve and check-valve states? Ignore dashed signal lines."

   * *Output JSON:* `{"reachable": bool}`

   * *Visual Skill Tested:* End-to-end path tracing across bridge hops, tee dots, open/closed bowties, and check-valve direction.

2. **`ISOLATION_VALVE_ID` (LOTO Safety Cut-Set Identification)**

   * *Question:* "Process fluid currently flows from `{source}` to `{target}`. List the exact tag(s) of every single open valve whose closure alone would completely block all flow from `{source}` to `{target}` (single-valve cut-set)."

   * *Output JSON:* `{"critical_valves": ["V-101", ...]}`

   * *Visual Skill Tested:* Distinguishing parallel bypass loops from single-point bottlenecks (articulation edges).

3. **`VALVE_FAULT_IMPACT` (Hypothetical State-Change Simulation)**

   * *Question:* "Suppose valve `{fault_valve}` fails completely CLOSED (while all other valves remain as drawn). Which downstream storage/process vessels (`TK-*`, `R-*`, `HX-*`, `S-*`) can still receive process fluid from `{source}`?"

   * *Output JSON:* `{"reachable_vessels": ["R-101", ...]}`

   * *Visual Skill Tested:* Combining visual perception of the current state with counterfactual graph traversal.

4. **`SIGNAL_VS_FLUID_DISCRIMINATION` (Line-Style Filtering)**

   * *Question:* "Which equipment tags are directly connected to `{target_node}` via a **solid process pipe** (excluding dashed instrument signal lines)?"

   * *Output JSON:* `{"pipe_connected_tags": ["P-101", "HX-101"]}`

   * *Visual Skill Tested:* Separating solid process lines from dashed signal lines in dense regions where both terminate on the same vessel.

5. **`CHECK_VALVE_BACKFLOW_AUDIT` (Directionality Safety Audit)**

   * *Question:* "If backpressure occurs at `{downstream_vessel}`, can fluid flow backward to `{upstream_source}`, or is reverse flow blocked by closed valves / check valves?"

   * *Output JSON:* `{"backflow_possible": bool, "blocking_tags": ["CV-101", ...]}`

   * *Visual Skill Tested:* Reading exact triangle orientation on check valves under reverse traversal.

### 6.2 Three Complexity Tiers

| Parameter | EASY | MEDIUM | HARD | 
| ----- | ----- | ----- | ----- | 
| Grid Size ($R \times C$) | $2 \times 4$ | $3 \times 4$ | $4 \times 5$ | 
| Equipment Vessels | 4–5 | 6–7 | 8–10 | 
| Instrument Sensors + Signal Lines | 1 | 2–3 | 4–5 | 
| Valves (Open + Closed) | 2–3 | 4–6 | 6–9 | 
| Check Valves | 1 | 2 | 3–4 | 
| Bridge Crossings (Target) | 0–1 | 2–3 | 4–7 | 
| Connected Tees | 0–1 | 1–2 | 2–4 | 

### 6.3 Counterfactual Minimal-Edit Pairs (Core Diagnostic Innovation)

All counterfactual pairs use the **`FLOW_REACHABILITY`** task (`{"reachable": bool}`) so **Counterfactual Flip Sensitivity (CFS)** and **Stubbornness Rate** are directly comparable across all 4 edit classes on an identical binary metric.

For every base task generated in the counterfactual suite, `CounterfactualMutator` produces a paired image from the **frozen `RoutedLayout`** (exact same node coordinates, pipe routing, label positions, and question text), altering **one single visual cue**:

1. **`VALVE_STATE_FLIP`:** Toggle one critical valve on the active path between `VALVE_OPEN` (hollow) and `VALVE_CLOSED` (solid black).

2. **`CROSSING_TYPE_SWAP`:** Convert one critical non-connected `BRIDGE_HOP` into a `CONNECTED_TEE` dot (or vice versa) at the exact frozen intersection coordinate `(x, y)`, creating or severing a valid flow path without moving any pipe segment.

3. **`CHECK_VALVE_REVERSE`:** Flip the orientation of one check valve (`CHECK_VALVE_FWD` $\leftrightarrow$ `CHECK_VALVE_REV`).

4. **`LINE_TYPE_SWAP`:** Convert a single solid `PROCESS_PIPE` on the critical path into a dashed `SIGNAL_LINE` (or vice versa), flipping fluid reachability while keeping geometry identical.

**Strict Acceptance Filter:** A counterfactual pair `(base, edited)` is ONLY accepted into the dataset if:

$$
GT(\text{base}) \neq GT(\text{edited})
$$


This mathematically guarantees that any model outputting the same answer on both images failed to perceive the visual edit.

### 6.4 Recommended Benchmark Dataset Size

* **Total Benchmark Set:** **96 verified tasks** — strictly balanced across all 3 difficulty tiers (**32 EASY, 32 MEDIUM, 32 HARD**), fast to run on free-tier APIs, and statistically clean for diagnostic charts:

  * **36 Base + 36 Counterfactual Paired Tasks = 72 paired `FLOW_REACHABILITY` tasks:**

    * **9 pairs per edit class** across the 4 edit classes (`VALVE_STATE_FLIP`, `CROSSING_TYPE_SWAP`, `CHECK_VALVE_REVERSE`, `LINE_TYPE_SWAP`).

    * Exactly **3 EASY, 3 MEDIUM, 3 HARD pairs** per edit class (24 EASY, 24 MEDIUM, 24 HARD paired tasks).

  * **24 Standalone Multi-Type Tasks:**

    * **6 tasks per task type** across `ISOLATION_VALVE_ID`, `VALVE_FAULT_IMPACT`, `SIGNAL_VS_FLUID_DISCRIMINATION`, and `CHECK_VALVE_BACKFLOW_AUDIT`.

    * Exactly **2 EASY, 2 MEDIUM, 2 HARD** per task type (8 EASY, 8 MEDIUM, 8 HARD standalone tasks).

## 7. Deterministic Ground-Truth Solver

Located in `src/valvecheck/solver/`, the solver operates strictly on the `PlantGraph` object (`networkx.MultiDiGraph`) with zero dependence on rendered images or external LLMs.

### 7.1 Traversal Rules

1. **Construct effective directed fluid graph $G_{\text{fluid}}$:**

   * Ignore all `SIGNAL_LINE` edges and all `SENSOR` nodes completely (sensors are terminal telemetry endpoints and never conduct fluid).

   * **Unambiguous Directionality Invariant:** Every unobstructed `PROCESS_PIPE` (`inline_component == NONE`) and every `VALVE_OPEN` edge is strictly **bidirectional** — add both $(u \to v)$ and $(v \to u)$ to $G_{\text{fluid}}$ (fluid flows along the pressure gradient from the queried `source` to `target`). **Only** `VALVE_CLOSED` (omit edge completely) and `CHECK_VALVE_FWD` ($u \to v$ only) / `CHECK_VALVE_REV` ($v \to u$ only) restrict traversal. This exact rule is printed in the embedded legend.

2. **Reachability (`FLOW_REACHABILITY`):** Run standard BFS from `source` on $G_{\text{fluid}}$; `reachable = (target in visited)`.

3. **Single-Valve Cut-Set (`ISOLATION_VALVE_ID`):** Precondition: `target` is initially reachable from `source`. For each `VALVE_OPEN` edge $e$ in $G_{\text{fluid}}$, temporarily remove $e$ and re-run BFS. If `target` becomes unreachable, add `e.tag` to `critical_valves` (returned sorted).

4. **Fault Impact (`VALVE_FAULT_IMPACT`):** Temporarily toggle `fault_valve` to `VALVE_CLOSED` in $G_{\text{fluid}}$, run BFS from `source`, and return sorted list of reachable vessel tags (`TANK`, `REACTOR`, `HEAT_EXCHANGER`, `SEPARATOR`; excluding `source`, `PUMP`, `JUNCTION`, and `SENSOR` nodes).

5. **Signal vs. Fluid Discrimination (`SIGNAL_VS_FLUID_DISCRIMINATION`):** Return the sorted list of equipment tags directly connected to `target_node` by a `PROCESS_PIPE` edge (traversing through any intermediate `JUNCTION` nodes along solid pipes is excluded — strictly 1-hop direct pipe neighbors, or explicitly generated without intermediate junctions on the queried node so "directly connected" has zero ambiguity).

6. **Backflow Audit (`CHECK_VALVE_BACKFLOW_AUDIT`):** Run BFS starting from `downstream_vessel` toward `upstream_source` on $G_{\text{fluid}}$ (respecting check-valve directions, which naturally block reverse traversal).
   * If `upstream_source in visited`: `backflow_possible = true`, `blocking_tags = []`.
   * If `upstream_source not in visited`: `backflow_possible = false`, and `blocking_tags` is the sorted set of every `VALVE_CLOSED` and opposing `CHECK_VALVE` located on any simple undirected `PROCESS_PIPE` path between `downstream_vessel` and `upstream_source`. *(Task generator enforces at most 2 simple undirected process paths between the queried pair so `blocking_tags` stays concise and human-auditable.)*

## 8. Independent Validation & Quality Assurance (25% Weight)

To satisfy the hackathon's requirement to *"explain how reference answers are established and validated independently of the model being evaluated"*, ValveCheck implements a **4-Layer Validation Protocol**:

### Layer 1: Solver Unit Tests (`tests/test_solver.py`)

* 15+ hand-designed miniature P&ID graphs with manually proven answers covering:

  * Parallel bypass around a closed valve (should remain reachable).

  * Series open + closed valve (must be blocked).

  * Forward vs. reverse check valve under normal flow and backflow.

  * Connected tee dot vs. non-connected crossing (fluid must NOT leak across a bridge hop).

  * Dashed signal line bridging two isolated vessels (fluid must NOT flow across signal lines).

### Layer 2: Automated Renderer Integrity & Collision Audit (`src/validation/svg_auditor.py`)

Runs automatically on **100% of generated diagrams** during pipeline execution:

1. **Graph-to-SVG Bijection Test:** Parses each output `.svg` using `xml.etree.ElementTree` and asserts:

   * Every equipment node tag in `PlantGraph` appears in an SVG `<g data-kind="node">` element.

   * Every valve tag and state (`VALVE_OPEN` vs `VALVE_CLOSED`) matches the SVG `fill` color (`#FFFFFF` vs `#000000`).

   * Every check valve and its arrow orientation attribute matches the graph edge direction.

   * Every `BRIDGE_HOP` crossing contains an SVG `<path>` arc command (`A`) and no tee circle; every `CONNECTED_TEE` contains a `<circle>` element.

2. **Bounding-Box Collision Test:** Computes axis-aligned bounding boxes (AABBs) for all text labels, equipment boxes, valve symbols, and legend box. Asserts **zero overlaps** between any text label and any pipe segment or symbol. If any generated candidate fails collision checks, the generator rejects that layout and re-routes deterministically.

3. **Counterfactual Pixel-Diff Locality Test:** For every `(base, edited)` counterfactual pair, compares the rasterized PNGs (`Pillow` / `numpy`) and asserts identical canvas dimensions and that all differing pixels are strictly confined to the bounding box of the single mutated element (valve symbol, check-valve arrow, crossing/tee point, or toggled pipe segment), guaranteeing zero accidental layout shifts.

### Layer 3: Visual Necessity Verification (Text-Only Blind Baseline)

* Run at least 2 evaluated models on a **32-task stratified subset** (16 paired `FLOW_REACHABILITY` tasks + 16 standalone tasks across the other 4 task types, evenly balanced across EASY / MEDIUM / HARD) in **`text_only` mode** (identical prompt, **no image attached**).

* Expected outcome: Accuracy collapses to near random guessing ($\approx 50\%$ on binary reachability, $\approx 0\%$ on multi-tag identification).

* This mathematically proves the benchmark cannot be solved via textual heuristics or memorization.

### Layer 4: Manual Human Spot-Check Log (`outputs/validation/manual_spot_check.csv`)

* Run `valvecheck export-spotcheck --count 15` to generate an HTML review gallery + CSV checklist of 15 randomly sampled tasks (5 Easy, 5 Medium, 5 Hard, including counterfactual pairs).

* Manually inspect each PNG image, solve the question by eye using only the image and legend, and verify 100% agreement with `ground_truth`. Commit the signed CSV log as validation evidence.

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

  > "You are an industrial process engineer auditing a Piping & Instrumentation Diagram (P&ID). Rely strictly on the visual diagram and its embedded legend. Respond ONLY with a valid JSON object matching the requested schema. Do not include markdown fences or commentary outside the JSON."

* **Decoding Parameters:** `temperature = 0.0`, `max_output_tokens = 256` (or `512` if testing optional chain-of-thought reasoning field `"reasoning"` inside JSON).

* **Caching & Resilience:**

  * Every response is cached in `outputs/eval/cache.sqlite` keyed by `sha256(model_id + task_id + prompt_mode + prompt_text)`.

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
| `CHECK_VALVE_BACKFLOW_AUDIT` | Binary Exact Match on `backflow_possible` (`0.0` / `1.0`) | Set F1 on `blocking_tags` (`[0.0, 1.0]`) |

1. **Binary Exact Match (for `FLOW_REACHABILITY` & `CHECK_VALVE_BACKFLOW_AUDIT`):**
   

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

4. `VISUAL_BLINDNESS_DIRECTION`: Task belongs to a `CHECK_VALVE_REVERSE` counterfactual pair with identical predictions, OR failed `CHECK_VALVE_BACKFLOW_AUDIT`.

5. `SIGNAL_FLUID_CONFUSION`: Task belongs to a `LINE_TYPE_SWAP` counterfactual pair with identical predictions, OR failed `SIGNAL_VS_FLUID_DISCRIMINATION`, OR predicted any `SENSOR` / signal-only tag as fluid-connected.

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

   * `fig2_counterfactual_sensitivity.png`: Heatmap or grouped bar chart of CFS across the 4 edit types (`VALVE_STATE_FLIP`, `CROSSING_TYPE_SWAP`, `CHECK_VALVE_REVERSE`, `LINE_TYPE_SWAP`).

   * `fig3_accuracy_vs_crossings.png`: Accuracy drop-off curve as the number of pipe crossings increases ($0 \to 7$).

   * `fig4_multimodal_vs_blind.png`: Side-by-side comparison proving visual grounding vs. text-only chance performance.

3. **`failure_gallery.md`:**

   * Automatically selects 4–6 dramatic failure cases (especially counterfactual pairs where a frontier VLM answered identically on both images) with embedded image paths, ground truth, and exact model outputs—ready to drop straight into Demo Day slides.

## 11. CLI Interface & Dockerization

### 11.1 CLI Commands (`src/valvecheck/cli.py`)

```
# 1. Generate dataset (deterministic from seed)
valvecheck generate --config configs/default_benchmark.yaml --seed 42

# 2. Run automated SVG bijection, collision, and solver validation
valvecheck validate --dataset outputs/dataset/manifest.json

# 3. Export 15-sample human spot-check sheet
valvecheck export-spotcheck --dataset outputs/dataset/manifest.json --count 15

# 4. Run multi-VLM evaluation harness (+ blind text-only baseline)
valvecheck evaluate --config configs/default_benchmark.yaml --include-blind-baseline

# 5. Generate diagnostic charts, failure gallery, and Markdown report
valvecheck report --results outputs/eval/eval_results.jsonl

# One-shot end-to-end pipeline run (used in Demo Video & Judge verification)
valvecheck run-all --config configs/smoke_test.yaml --seed 42

```

### 11.2 Docker Environment Specification (`Dockerfile`)

Judges evaluate pipelines in a standardized Docker environment. The Dockerfile installs system libraries required for `cairosvg` (`libcairo2`, `libpango-1.0-0`, `fonts-dejavu-core`) so font metrics and PNG rendering are **bit-for-bit identical** across Linux, macOS, and Windows hosts.

```
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libcairo2 \
    libpango-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN pip install --no-cache-dir -e .

ENTRYPOINT ["valvecheck"]
CMD ["--help"]

```

### 11.3 Core Python Dependencies (`requirements.txt`) & Cross-Platform Rasterization

* **Cross-Platform Rasterizer Strategy (`src/valvecheck/renderer/rasterizer.py`):**
  * **Canonical Backend (Linux / Docker):** `cairosvg>=2.7.1` (renders bit-for-bit identical 2x PNGs inside the judge Docker image using `libcairo2` + `fonts-dejavu-core`).
  * **Automatic Local Fallback (Windows / non-Cairo hosts):** `resvg-py>=0.2` (pure-Rust wheel with zero external OS DLL requirements). If `cairosvg` cannot load `libcairo` on a developer's Windows machine, `rasterizer.py` falls back seamlessly to `resvg-py` with a warning, while final submission artifacts are always generated inside Docker via `cairosvg`.

* `networkx>=3.3` — Graph modeling (`MultiDiGraph`) & BFS/DFS traversal

* `pydantic>=2.9` — Strict data & schema validation

* `svgwrite>=1.4.3` — Deterministic vector SVG rendering

* `cairosvg>=2.7.1` — Canonical high-resolution SVG-to-PNG rasterization (Linux/Docker)

* `resvg-py>=0.2` — Zero-DLL cross-platform SVG-to-PNG fallback for local Windows development

* `Pillow>=10.4` — Image verification & optional side-by-side gallery stitching

* `matplotlib>=3.9` — Diagnostic report plots

* `typer>=0.12` & `rich>=13.9` — Clean CLI & live progress tables

* `pyyaml>=6.0` — Configuration management

* `google-genai>=1.0` & `openai>=1.50` — Unified API clients (Gemini + OpenAI-compatible OpenRouter endpoints)

* `pytest>=8.3` — Automated test suite

## 12. 5-Day Execution Roadmap (Dec 1 – Dec 6, 2026)

| Day | Date | Engineering Milestone | Verification Gate (Definition of Done) | 
| ----- | ----- | ----- | ----- | 
| **Day 1** | **Tue, Dec 1** | Repo scaffolding, Pydantic schemas, `GridTopologyBuilder`, `FlowEngine`, `FaultEngine`, and `SignalEngine`. | `pytest tests/test_solver.py` passes 100% on 15+ hand-crafted P&ID logic cases. | 
| **Day 2** | **Wed, Dec 2** | `OrthogonalRouter`, ISA-5.1 SVG symbol library, bridge-hop vs. tee-dot crossing resolver, embedded legend, and `CairoSVG` PNG rasterizer. | Generate 10 sample PNGs across Easy/Med/Hard; visually inspect for crispness and zero overlapping text. | 
| **Day 3** | **Thu, Dec 3** | `CounterfactualMutator` (all 4 edit classes), `TaskBuilder` (all 5 task types), `SVGAuditor` bijection/collision validator, and `Dockerfile`. | `valvecheck generate` + `valvecheck validate` runs cleanly inside Docker with 0 collisions and 100% `GT(base) != GT(edit)`. | 
| **Day 4** | **Fri, Dec 4** | VLM Evaluation Harness (`cache.py`, `providers.py`, `runner.py`, `grader.py`). Run full 96-task benchmark + 32-task blind baseline across 3–4 VLMs. Complete 15-task manual spot-check log. | `eval_results.jsonl` populated with cached responses; manual spot-check achieves 15/15 (100%) agreement. | 
| **Day 5** | **Sat, Dec 5** | `DiagnosticReporter` (charts, error taxonomy, failure gallery), `README.md`, `docs/technical_writeup.md`, and clean end-to-end dry run. | `valvecheck run-all` executes cleanly from scratch; all 4 diagnostic charts and `diagnostic_report.md` reviewed. | 
| **Day 6** | **Sun, Dec 6** | Record 3–4 min end-to-end Walkthrough Demo Video, package all 5 deliverables, verify GitHub repo & upload on Hack2skill portal well before deadline. | Complete submission uploaded and verified. | 

## 13. Final Submission Checklist (Innodata Track 2 Deliverables)

* \[ \] **1. Runnable Source Code:** Clean Git repository with `Dockerfile`, `requirements.txt`, `README.md`, and single-command CLI execution (`valvecheck run-all`).

* \[ \] **2. Sample Outputs:** Committed inspectable subset of generated P&ID PNGs, SVGs, task JSONs (including counterfactual pairs), and full model evaluation findings (`outputs/report/diagnostic_report.md`).

* \[ \] **3. Validation Evidence:**

  * `pytest` unit test execution log (`tests/`).

  * Automated `outputs/validation/audit_report.json` (100% SVG bijection & 0 label collisions).

  * Text-only blind baseline results proving visual necessity.

  * Signed `outputs/validation/manual_spot_check.csv` (15 manually verified tasks + notes on any rendering bugs caught and fixed).

* \[ \] **4. Technical Explanation (`docs/technical_writeup.md`):**

  * Industrial safety motivation (HAZOP / LOTO) and why micro-visual errors matter.

  * Graph-First architecture, orthogonal routing design, and counterfactual pairing strategy.

  * Explicit declaration of every AI model, API provider, coding tool, and Python library used.

  * Structured diagnostic findings on where frontier VLMs succeed and where they fail.

* \[ \] **5. Walkthrough Demo Video (3–4 min):**

  * Live terminal execution showing `valvecheck` generating a fresh seeded P&ID + counterfactual pair.

  * Automated validation checks passing.

  * Live VLM evaluation run showing a frontier model failing on a single-valve or bridge-hop flip.

  * Quick tour of the final diagnostic charts and leaderboard.


## 14. High-Level Module Implementation Reference

> **Code Style Convention:** All source code and configuration files in this repository are intentionally written with **zero inline comments**. Every module's architectural role, class contract, and high-level implementation plan is documented here as the single source of truth.

### 14.1 Root Configuration & Packaging

* **`pyproject.toml` & `requirements.txt`:** Configures `setuptools` packaging under `src/`, registers the `valvecheck` console entrypoint (`valvecheck.cli:app`), configures `pytest` discovery, and pins all runtime/dev dependencies including `cairosvg` (canonical Linux/Docker rasterizer) and `resvg-py` (zero-DLL Windows fallback).
* **`Dockerfile` & `docker-compose.yml`:** Builds a reproducible `python:3.11-slim` image with `libcairo2`, `libpango-1.0-0`, `libgdk-pixbuf-2.0-0`, and `fonts-dejavu-core` for bit-for-bit identical PNG rendering across hosts.
* **`configs/default_benchmark.yaml` & `configs/smoke_test.yaml`:** Declarative run configurations controlling deterministic seeds, tier counts (96-task full benchmark vs. fast smoke test), renderer scaling/backend, VLM providers, RPM limits, and blind baseline stratification.
* **`.env.example` & `.gitignore`:** Declares required provider API key environment variables (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`) and excludes caches, virtualenvs, and SQLite response caches from version control.

### 14.2 Core Package (`src/valvecheck/`)

* **`schemas.py`:** Defines all Pydantic v2 data contracts and enums shared across pipeline stages:
  * **Domain Enums:** `NodeType`, `EdgeType`, `InlineComponent`, `DifficultyTier`, `TaskType`, `EditType`, `PairRole`, `ErrorCategory`.
  * **Geometry & Layout Models:** `Point2D`, `BoundingBox`, `CrossingPoint`, `RoutedEdge`, `RoutedLayout` (stores frozen node positions, polylines, crossings, and AABBs).
  * **Graph & Dataset Models:** `PlantNode`, `PlantEdge`, `PlantGraph`, `VisualMetrics`, `TaskRecord`, `DatasetManifest`.
  * **Evaluation & Audit Models:** `EvalResult`, `AuditIssue`, `AuditReport`.
* **`cli.py`:** Implements the `typer` CLI entrypoint (`valvecheck`) exposing 6 subcommands: `generate`, `validate`, `export-spotcheck`, `evaluate` (with `--include-blind-baseline`, `--rpm`, `--dry-run`, `--max-calls`), `report`, and `run-all`.

### 14.3 Topology, Tagging & Counterfactual Generation (`src/valvecheck/generator/`)

* **`tagger.py` (`TagAllocator`):** Deterministically allocates ISA-5.1 equipment, sensor, junction, and inline component tags (`TK-101`, `P-101`, `R-101`, `HX-101`, `S-101`, `PT-101`, `J-101`, `V-101`, `CV-101`) using monotonic per-prefix counters starting at `101`.
* **`grid_topology.py` (`GridTopologyBuilder`):** Seeded procedural plant builder (`random.Random(seed)`) that places vessels, pumps, sensors, and junctions on discrete `(r, c)` grid slots according to `DifficultyTier` (`2×4`, `3×4`, `4×5`), connects process pipes with inline valves/check valves (at most one inline component per edge), and attaches terminal `SENSOR` nodes via `SIGNAL_LINE` edges.
* **`mutator.py` (`CounterfactualMutator`):** Clones a routed base `PlantGraph` (preserving its frozen `RoutedLayout`) and applies one of 4 minimal visual mutations (`VALVE_STATE_FLIP`, `CROSSING_TYPE_SWAP`, `CHECK_VALVE_REVERSE`, `LINE_TYPE_SWAP`). For `CROSSING_TYPE_SWAP`, splits or merges edges at the exact frozen geometric intersection `(x, y)` recorded in `RoutedLayout`. Accepts a mutation only when the deterministic solver confirms `GT(base) != GT(edit)`.
* **`task_builder.py` (`TaskBuilder`):** Pairs a `PlantGraph` with one of the 5 `TaskType`s, computes `VisualMetrics`, queries the deterministic solver engines for `ground_truth` and `reasoning_trace`, formats the standardized prompt and `expected_schema`, and emits a validated `TaskRecord`.

### 14.4 Deterministic Ground-Truth Solver (`src/valvecheck/solver/`)

* **`flow_engine.py` (`FlowEngine`):**
  * `build_fluid_graph`: Converts `PlantGraph` into a directed `networkx.MultiDiGraph` containing only traversable `PROCESS_PIPE` edges (omitting `SIGNAL_LINE`s, `SENSOR` nodes, and `VALVE_CLOSED` edges; adding bidirectional edges for unobstructed/open pipes and single-direction edges for `CHECK_VALVE_FWD`/`CHECK_VALVE_REV`).
  * `is_reachable` & `shortest_valid_path`: Runs BFS on $G_{\text{fluid}}$ to compute exact reachability and shortest tag sequence for reasoning traces.
  * `audit_backflow`: Runs reverse BFS from `downstream_tag` to `upstream_tag` and enumerates all `VALVE_CLOSED` and opposing `CHECK_VALVE` tags on simple undirected process paths when backflow is blocked.
* **`fault_engine.py` (`FaultEngine`):**
  * `find_isolation_valves`: Iterates over all `VALVE_OPEN` edges, temporarily removes each from $G_{\text{fluid}}$, and checks whether `target_tag` becomes unreachable to compute the exact single-valve cut-set (`ISOLATION_VALVE_ID`).
  * `simulate_valve_stuck_closed`: Forces `fault_valve_tag` to `VALVE_CLOSED`, runs BFS from `source_tag`, and returns sorted reachable vessel tags (`VALVE_FAULT_IMPACT`).
* **`signal_engine.py` (`SignalEngine`):**
  * `direct_process_neighbors` & `direct_signal_neighbors`: Returns sorted 1-hop neighbors connected via `PROCESS_PIPE` vs. `SIGNAL_LINE` to solve `SIGNAL_VS_FLUID_DISCRIMINATION` and detect `SIGNAL_FLUID_CONFUSION` errors.

### 14.5 Orthogonal Routing & ISA-5.1 Renderer (`src/valvecheck/renderer/`)

* **`router.py` (`OrthogonalRouter`):** Maps logical `(r, c)` coordinates onto canvas pixels (`CELL_W=280`, `CELL_H=220`, dedicated title and bottom legend margins), assigns edges to non-overlapping routing sub-tracks (`-22, 0, +22 px`), computes `L`/`Z`/`U` Manhattan polylines between canonical `N`/`S`/`E`/`W` ports, places inline symbols at midpoints of clear segments (`>= 90 px`), detects all `H`/`V` intersections enforcing `>= 45 px` clearance from bends/ports/symbols, and returns a frozen `RoutedLayout`.
* **`symbols.py` (`SymbolLibrary`):** Generates semantic ISA-5.1 SVG `<g>` primitives (`data-kind`, `data-type`, `data-tag`, `data-dir`) for `TANK`, `PUMP`, `REACTOR`, `HEAT_EXCHANGER`, `SEPARATOR`, `SENSOR`, `VALVE_OPEN`, `VALVE_CLOSED`, `CHECK_VALVE`, and `JUNCTION` dots.
* **`legend.py` (`LegendRenderer`):** Renders the mandatory bottom-strip bordered Legend Box documenting all 6 visual conventions (open/closed valves, check valves, bidirectional solid process pipes, dashed blue signal lines, connected tee dots vs. semicircular bridge hops).
* **`svg_canvas.py` (`SVGCanvasBuilder`):** Assembles the complete `svgwrite.Drawing` from `PlantGraph` and `RoutedLayout`, rendering process pipes, dashed signal lines, bridge-hop SVG arcs (`A 10 10 ...`), junction dots, equipment symbols, inline valves/check valves, tags, title bar, and embedded legend.
* **`rasterizer.py` (`Rasterizer`):** Converts `.svg` files into high-resolution (2x scale, `>= 1600 px` wide) `.png` images using `cairosvg` as the canonical Linux/Docker backend with automatic `resvg-py` fallback on Windows hosts lacking `libcairo`.

### 14.6 Independent Validation & QA (`src/valvecheck/validation/`)

* **`svg_auditor.py` (`SVGAuditor`):** Implements automated Layer 2 validation across 100% of generated diagrams:
  * `audit_bijection`: Parses SVG XML to verify 1-to-1 correspondence between `PlantGraph` nodes/valves/check-valves/crossings and SVG `data-*` elements, fill colors, and arrow directions.
  * `audit_collisions`: Checks pairwise AABB intersections across `RoutedLayout.bounding_boxes` to guarantee zero label-to-pipe or symbol-to-symbol overlaps.
  * `audit_counterfactual_locality`: Computes pixel diffs between `base.png` and `edit.png` to verify identical dimensions and that all changed pixels are strictly confined to the single mutated element.
  * `run_audit`: Runs all checks over `manifest.json` and emits `AuditReport` (`outputs/validation/audit_report.json`).
* **`spot_check.py` (`SpotCheckExporter`):** Samples a stratified subset of tasks (default 15 across tiers and pairs) and exports an interactive HTML visual review gallery alongside a CSV audit log (`outputs/validation/manual_spot_check.csv`) for Layer 4 human verification.

### 14.7 Multi-VLM Evaluation Harness (`src/valvecheck/eval/`)

* **`cache.py` (`ResponseCache`):** SQLite-backed persistent disk cache (`outputs/eval/cache.sqlite`) keyed by `sha256(model_id + task_id + prompt_mode + prompt_text)` to eliminate redundant API calls across reruns.
* **`providers.py` (`VLMProvider`, `create_provider`):** Abstract VLM provider interface and factory unifying Google Gemini (`google-genai`) and OpenRouter / OpenAI-compatible vision endpoints (`openai`) for both multimodal (image + text) and blind (`text_only`) requests.
* **`runner.py` (`EvalRunner`):** Orchestrates batch evaluation over `manifest.json` with configurable `--rpm` throttling, exponential backoff on HTTP 429/503, `--dry-run` / `--max-calls` guardrails, cache lookups, stratified blind baseline execution, and streaming writes to `outputs/eval/eval_results.jsonl`.
* **`grader.py` (`DeterministicGrader`):** Extracts and validates strict JSON responses (`parse_json`), computes `primary_score` and `secondary_score` according to the Section 9.3 contract (`score_prediction`), and assigns deterministic error categories using the Section 9.4 precedence order (`classify_error`).

### 14.8 Diagnostic Reporting & Visualization (`src/valvecheck/report/`)

* **`metrics.py` (`MetricsAggregator`):** Aggregates `eval_results.jsonl` into per-model leaderboards, per-tier accuracy, per-task-type breakdowns, Counterfactual Flip Sensitivity (CFS), Stubbornness Rate, and Visual Gain over Blind Baseline ($\Delta_{\text{vis}}$).
* **`charts.py` (`ChartBuilder`):** Uses `matplotlib` to render the 4 diagnostic plots into `outputs/report/charts/` (`fig1_accuracy_by_difficulty.png`, `fig2_counterfactual_sensitivity.png`, `fig3_accuracy_vs_crossings.png`, `fig4_multimodal_vs_blind.png`).
* **`generator.py` (`ReportGenerator`):** Compiles aggregated metrics, charts, and dramatic side-by-side counterfactual failure cases into `outputs/report/diagnostic_report.md` and `outputs/report/failure_gallery.md`.

### 14.9 Automated Test Suite (`tests/`)

* **`test_solver.py`:** Hand-verified unit tests covering flow reachability, parallel bypass loops, series valves, check-valve forward/reverse/backflow gating, connected tee vs. bridge-hop isolation, and signal-line exclusion.
* **`test_mutator.py`:** Verifies all 4 counterfactual edit classes flip `ground_truth` while preserving frozen `RoutedLayout` coordinates.
* **`test_renderer.py`:** Exercises `OrthogonalRouter`, `SVGCanvasBuilder`, `Rasterizer`, and `SVGAuditor` bijection/collision/locality checks.
* **`test_grader.py`:** Verifies JSON parsing edge cases, Exact Match, Set F1 (including empty-set edge case), CFS, Stubbornness Rate, and error-category precedence.
