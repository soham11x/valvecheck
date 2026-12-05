from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class NodeType(str, Enum):
    TANK = "tank"
    VESSEL = "vessel"
    PUMP = "pump"
    EXCHANGER = "exchanger"
    GATE = "gate"
    BALL = "ball"
    CHECK = "check"
    CONTROL = "control"
    RELIEF = "relief"
    VENT = "vent"
    LEVEL = "level"
    FLOW = "flow"
    TEMPERATURE = "temperature"
    PRESSURE = "pressure"
    CONTROLLER = "controller"
    JUNCTION = "junction"


EQUIPMENT_NODE_TYPES: frozenset[str] = frozenset({"tank", "vessel", "pump", "exchanger"})
MANUAL_VALVE_TYPES: frozenset[str] = frozenset({"gate", "ball"})
STATEFUL_VALVE_TYPES: frozenset[str] = frozenset({"gate", "ball", "control", "relief"})
VALVE_NODE_TYPES: frozenset[str] = frozenset({"gate", "ball", "check", "control", "relief"})
INSTRUMENT_NODE_TYPES: frozenset[str] = frozenset(
    {"level", "flow", "temperature", "pressure", "controller"}
)


class EdgeType(str, Enum):
    PROCESS_PIPE = "PROCESS_PIPE"
    SIGNAL_LINE = "SIGNAL_LINE"


class ValveState(str, Enum):
    OPEN = "open"
    CLOSED = "closed"


class DifficultyTier(str, Enum):
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"


class TaskType(str, Enum):
    FLOW_REACHABILITY = "FLOW_REACHABILITY"
    ISOLATION_VALVE_ID = "ISOLATION_VALVE_ID"
    VALVE_FAULT_IMPACT = "VALVE_FAULT_IMPACT"
    SIGNAL_VS_FLUID_DISCRIMINATION = "SIGNAL_VS_FLUID_DISCRIMINATION"
    DIRECTED_PATH_AUDIT = "DIRECTED_PATH_AUDIT"


class EditType(str, Enum):
    VALVE_STATE_FLIP = "VALVE_STATE_FLIP"
    CROSSING_TYPE_SWAP = "CROSSING_TYPE_SWAP"


class PairRole(str, Enum):
    BASE = "base"
    EDIT = "edit"
    STANDALONE = "standalone"


class ErrorCategory(str, Enum):
    JSON_PARSE_ERROR = "JSON_PARSE_ERROR"
    VISUAL_BLINDNESS_VALVE = "VISUAL_BLINDNESS_VALVE"
    VISUAL_BLINDNESS_CROSSING = "VISUAL_BLINDNESS_CROSSING"
    VISUAL_BLINDNESS_DIRECTION = "VISUAL_BLINDNESS_DIRECTION"
    SIGNAL_FLUID_CONFUSION = "SIGNAL_FLUID_CONFUSION"
    MULTI_HOP_REASONING_ERROR = "MULTI_HOP_REASONING_ERROR"


class PortSpec(BaseModel):
    type: str
    role: str
    position: list[float]


class GraphNode(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    tag: str
    type: str
    dexpi_type: str | None = None
    motif_instance_id: int | None = None
    role: str = ""
    state: str | None = None
    orientation: str | None = None
    boundary: str | None = None
    center: list[float] = Field(default_factory=list)
    bbox: list[float] = Field(default_factory=list)
    label_bbox: list[float] | None = None
    ports: dict[str, PortSpec] = Field(default_factory=dict)


class ArrowSpec(BaseModel):
    position: list[float]
    rotation: float
    segment_index: int


class GraphEdge(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    type: EdgeType
    source: str
    target: str
    source_node: str | None = None
    target_node: str | None = None
    source_port: str | None = None
    target_port: str | None = None
    direction: str = "source_to_target"
    role: str = ""
    polyline: list[list[float]] = Field(default_factory=list)
    arrow: ArrowSpec | None = None


class JunctionRecord(BaseModel):
    node: str
    position: list[float]
    radius: float
    edges: list[str]


class JumpRecord(BaseModel):
    id: str
    position: list[float]
    edges: list[str]
    jumping_edge: str
    orientation: str = "vertical"
    radius: float
    gap_half: float


class CanonicalGraph(BaseModel):
    """Pydantic contract matching the canonical v4 *.graph.json format."""

    model_config = ConfigDict(extra="allow")

    schema_version: int = 4
    diagram_id: str | None = None
    semantic_source: str | None = None
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    source: str | None = None
    sources: list[str] = Field(default_factory=list)
    sinks: list[str] = Field(default_factory=list)
    viewBox: list[float] = Field(default_factory=list)
    drawing_height: float | None = None
    legend_y: float | None = None
    font_size: float | None = None
    composition: dict[str, Any] = Field(default_factory=dict)
    junctions: list[JunctionRecord] = Field(default_factory=list)
    jumps: list[JumpRecord] = Field(default_factory=list)
    visual_metrics: dict[str, Any] = Field(default_factory=dict)


class DiagramBundleRef(BaseModel):
    diagram_id: str
    tier: DifficultyTier
    seed: int
    family: str
    manifest_path: str
    graph_path: str
    dexpi_path: str
    svg_path: str
    png_path: str


class TaskRecord(BaseModel):
    task_id: str
    diagram_id: str
    seed: int
    pair_id: str | None = None
    pair_role: PairRole = PairRole.STANDALONE
    edit_type: EditType | None = None
    difficulty_tier: DifficultyTier
    task_type: TaskType
    image_path: str
    svg_path: str
    graph_path: str
    manifest_path: str
    question: str
    expected_schema: dict[str, str]
    ground_truth: dict[str, Any]
    solver_evidence: dict[str, Any] = Field(default_factory=dict)
    reasoning_trace: str = ""


class DatasetManifest(BaseModel):
    schema_version: int = 4
    version: str = "4.0.0"
    seed: int
    total_diagrams: int
    total_tasks: int
    diagrams: list[DiagramBundleRef] = Field(default_factory=list)
    tasks: list[TaskRecord] = Field(default_factory=list)


class EvalResult(BaseModel):
    task_id: str
    pair_id: str | None = None
    pair_role: PairRole = PairRole.STANDALONE
    edit_type: EditType | None = None
    difficulty_tier: DifficultyTier
    task_type: TaskType
    model_id: str
    prompt_mode: str
    raw_response: str
    parsed_json: dict[str, Any] | None = None
    parse_success: bool
    primary_score: float
    secondary_score: float | None = None
    error_category: ErrorCategory | None = None
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    finish_reason: str | None = None
    timestamp_utc: datetime


class AuditIssue(BaseModel):
    diagram_id: str
    check_name: str
    message: str


class AuditReport(BaseModel):
    total_checked: int
    passed: int
    failed: int
    issues: list[AuditIssue] = Field(default_factory=list)
