from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class NodeType(str, Enum):
    TANK = "TANK"
    PUMP = "PUMP"
    REACTOR = "REACTOR"
    HEAT_EXCHANGER = "HEAT_EXCHANGER"
    SEPARATOR = "SEPARATOR"
    SENSOR = "SENSOR"
    JUNCTION = "JUNCTION"


class EdgeType(str, Enum):
    PROCESS_PIPE = "PROCESS_PIPE"
    SIGNAL_LINE = "SIGNAL_LINE"


class InlineComponent(str, Enum):
    NONE = "NONE"
    VALVE_OPEN = "VALVE_OPEN"
    VALVE_CLOSED = "VALVE_CLOSED"
    CHECK_VALVE_FWD = "CHECK_VALVE_FWD"
    CHECK_VALVE_REV = "CHECK_VALVE_REV"


class DifficultyTier(str, Enum):
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"


class TaskType(str, Enum):
    FLOW_REACHABILITY = "FLOW_REACHABILITY"
    ISOLATION_VALVE_ID = "ISOLATION_VALVE_ID"
    VALVE_FAULT_IMPACT = "VALVE_FAULT_IMPACT"
    SIGNAL_VS_FLUID_DISCRIMINATION = "SIGNAL_VS_FLUID_DISCRIMINATION"
    CHECK_VALVE_BACKFLOW_AUDIT = "CHECK_VALVE_BACKFLOW_AUDIT"


class EditType(str, Enum):
    VALVE_STATE_FLIP = "VALVE_STATE_FLIP"
    CROSSING_TYPE_SWAP = "CROSSING_TYPE_SWAP"
    CHECK_VALVE_REVERSE = "CHECK_VALVE_REVERSE"
    LINE_TYPE_SWAP = "LINE_TYPE_SWAP"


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


class Point2D(BaseModel):
    x: float
    y: float


class BoundingBox(BaseModel):
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    kind: str
    ref_id: str


class PlantNode(BaseModel):
    node_id: str
    tag: str
    node_type: NodeType
    grid_row: int
    grid_col: int
    pixel_pos: Point2D | None = None


class PlantEdge(BaseModel):
    edge_id: str
    source: str
    target: str
    edge_type: EdgeType
    inline_component: InlineComponent = InlineComponent.NONE
    component_tag: str | None = None
    source_port: str | None = None
    target_port: str | None = None


class CrossingPoint(BaseModel):
    crossing_id: str
    horizontal_edge_id: str
    vertical_edge_id: str
    point: Point2D
    is_connected_tee: bool = False
    junction_node_id: str | None = None


class RoutedEdge(BaseModel):
    edge_id: str
    waypoints: list[Point2D]
    component_center: Point2D | None = None
    component_orientation: str | None = None


class RoutedLayout(BaseModel):
    canvas_width: int
    canvas_height: int
    node_positions: dict[str, Point2D] = Field(default_factory=dict)
    routed_edges: dict[str, RoutedEdge] = Field(default_factory=dict)
    crossings: list[CrossingPoint] = Field(default_factory=list)
    bounding_boxes: list[BoundingBox] = Field(default_factory=list)


class PlantGraph(BaseModel):
    graph_id: str
    seed: int
    difficulty_tier: DifficultyTier
    rows: int
    cols: int
    nodes: list[PlantNode] = Field(default_factory=list)
    edges: list[PlantEdge] = Field(default_factory=list)
    layout: RoutedLayout | None = None


class VisualMetrics(BaseModel):
    num_equipment: int
    num_sensors: int
    num_valves_open: int
    num_valves_closed: int
    num_check_valves: int
    num_process_pipes: int
    num_signal_lines: int
    num_bridge_crossings: int
    num_connected_tees: int
    shortest_valid_hops: int | None = None


class TaskRecord(BaseModel):
    task_id: str
    seed: int
    pair_id: str | None = None
    pair_role: PairRole = PairRole.STANDALONE
    edit_type: EditType | None = None
    difficulty_tier: DifficultyTier
    task_type: TaskType
    image_path: str
    svg_path: str
    visual_metrics: VisualMetrics
    question: str
    expected_schema: dict[str, str]
    ground_truth: dict[str, Any]
    reasoning_trace: str


class DatasetManifest(BaseModel):
    version: str
    seed: int
    total_tasks: int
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
    timestamp_utc: datetime


class AuditIssue(BaseModel):
    task_id: str
    check_name: str
    message: str


class AuditReport(BaseModel):
    total_checked: int
    passed: int
    failed: int
    issues: list[AuditIssue] = Field(default_factory=list)
