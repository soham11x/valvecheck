"""Deterministic graph-derived task builder for all five ValveCheck reasoning tasks."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from valvecheck.schemas import (
    CanonicalGraph,
    DifficultyTier,
    EQUIPMENT_NODE_TYPES,
    EditType,
    MANUAL_VALVE_TYPES,
    PairRole,
    TaskRecord,
    TaskType,
)
from valvecheck.solver.fault_engine import FaultEngine
from valvecheck.solver.flow_engine import FlowEngine, _as_dict
from valvecheck.solver.signal_engine import SignalEngine


def primary_source_and_sink(graph_data: dict[str, Any]) -> tuple[str, str]:
    """Return (primary_source_tag, primary_sink_tag), preferring non-vent sinks."""
    nodes_by_id = {n["id"]: n for n in graph_data["nodes"]}
    source_nodes = [nodes_by_id[sid] for sid in graph_data.get("sources", []) if sid in nodes_by_id]
    if not source_nodes:
        raise ValueError("Graph declares no valid source nodes")
    sink_nodes = [nodes_by_id[sid] for sid in graph_data.get("sinks", []) if sid in nodes_by_id]
    if not sink_nodes:
        raise ValueError("Graph declares no valid sink nodes")
    non_vent_sinks = [n for n in sink_nodes if n["type"] != "vent"]
    return source_nodes[0]["tag"], (non_vent_sinks[0]["tag"] if non_vent_sinks else sink_nodes[0]["tag"])


class TaskBuilder:
    def __init__(
        self,
        flow_engine: FlowEngine | None = None,
        fault_engine: FaultEngine | None = None,
        signal_engine: SignalEngine | None = None,
    ) -> None:
        self.flow_engine = flow_engine or FlowEngine()
        self.fault_engine = fault_engine or FaultEngine(self.flow_engine)
        self.signal_engine = signal_engine or SignalEngine()

    def build_task(
        self,
        graph: CanonicalGraph | dict[str, Any],
        task_type: TaskType,
        task_id: str,
        diagram_id: str,
        seed: int,
        difficulty_tier: DifficultyTier,
        svg_path: Path,
        png_path: Path,
        graph_path: Path,
        manifest_path: Path,
        pair_id: str | None = None,
        pair_role: PairRole = PairRole.STANDALONE,
        edit_type: EditType | None = None,
        source_tag: str | None = None,
        target_tag: str | None = None,
    ) -> TaskRecord:
        data = _as_dict(graph)
        nodes_by_id = {n["id"]: n for n in data["nodes"]}
        default_src, default_dst = primary_source_and_sink(data)
        src = source_tag or default_src
        dst = target_tag or default_dst

        if task_type == TaskType.FLOW_REACHABILITY:
            reachable = self.flow_engine.is_reachable(data, src, dst)
            path = self.flow_engine.shortest_valid_path(data, src, dst)
            question = (
                f"Following only solid directed process pipes and respecting displayed valve states "
                f"(solid filled valves are closed and block flow; dashed signal lines carry no fluid), "
                f"can fluid flow from {src} to {dst}?"
            )
            expected_schema = {"reachable": "boolean"}
            ground_truth = {"reachable": reachable}
            evidence = {"source": src, "target": dst, "shortest_path": path}
            trace = f"Path {src}->{dst}: {' -> '.join(path)}" if path else f"No open directed path from {src} to {dst}."

        elif task_type == TaskType.ISOLATION_VALVE_ID:
            critical = self.fault_engine.find_isolation_valves(data, src, dst)
            question = (
                f"Identify all currently open manual isolation valves (gate or ball valves) whose "
                f"individual closure alone completely disconnects directed process flow from {src} to {dst}. "
                f"Return an empty list if none qualify or if {dst} is already unreachable."
            )
            expected_schema = {"critical_valves": "sorted list of strings"}
            ground_truth = {"critical_valves": critical}
            evidence = {"source": src, "target": dst, "critical_valves": critical}
            trace = f"Single-valve cut set for {src}->{dst}: {critical}."

        elif task_type == TaskType.VALVE_FAULT_IMPACT:
            open_manual = sorted(
                n["tag"]
                for n in data["nodes"]
                if n["type"] in MANUAL_VALVE_TYPES and n.get("state") == "open"
            )
            if not open_manual:
                raise ValueError(f"No open manual valve available for VALVE_FAULT_IMPACT on {diagram_id}")
            fault_valve = open_manual[0]
            target_equipment = sorted(
                n["tag"]
                for n in data["nodes"]
                if n["type"] in EQUIPMENT_NODE_TYPES and n["tag"] != src
            )
            reachable_eq = self.fault_engine.simulate_valve_stuck_closed(
                data, src, fault_valve, target_equipment_tags=target_equipment
            )
            question = (
                f"Suppose valve {fault_valve} is forced CLOSED while all other displayed valve states remain unchanged. "
                f"Which equipment units from [{', '.join(target_equipment)}] remain reachable via directed process pipes from {src}?"
            )
            expected_schema = {"reachable_vessels": "sorted list of strings"}
            ground_truth = {"reachable_vessels": reachable_eq}
            evidence = {
                "source": src,
                "fault_valve": fault_valve,
                "target_equipment": target_equipment,
                "reachable_vessels": reachable_eq,
            }
            trace = f"Forcing {fault_valve} closed leaves {reachable_eq} reachable from {src}."

        elif task_type == TaskType.SIGNAL_VS_FLUID_DISCRIMINATION:
            # Pick a node that has at least one signal neighbor (e.g. a sensed tank/vessel/exchanger or control valve)
            candidates = sorted(
                (
                    n["tag"]
                    for n in data["nodes"]
                    if n["type"] in EQUIPMENT_NODE_TYPES
                    and self.signal_engine.direct_signal_neighbors(data, n["tag"])
                )
            )
            focus_tag = candidates[0] if candidates else src
            pipe_neighbors = self.signal_engine.direct_process_neighbors(data, focus_tag)
            sig_neighbors = self.signal_engine.direct_signal_neighbors(data, focus_tag)
            question = (
                f"List all component tags directly joined to {focus_tag} by a single solid process pipe edge "
                f"(considering either pipe direction and ignoring valve state). Exclude any components connected "
                f"only by dashed signal lines."
            )
            expected_schema = {"pipe_connected_tags": "sorted list of strings"}
            ground_truth = {"pipe_connected_tags": pipe_neighbors}
            evidence = {
                "focus_tag": focus_tag,
                "pipe_connected_tags": pipe_neighbors,
                "signal_connected_tags": sig_neighbors,
            }
            trace = f"Direct process neighbors of {focus_tag}: {pipe_neighbors} (excluded signal neighbors: {sig_neighbors})."

        elif task_type == TaskType.DIRECTED_PATH_AUDIT:
            path = self.flow_engine.shortest_valid_path(data, src, dst)
            if path and len(path) >= 3:
                # Deterministic choice based on seed parity: valid path or reversed invalid path
                seq = path[:4] if (seed % 2 == 0) else list(reversed(path[:4]))
            else:
                # Fallback: pick any directed process edge and test it
                proc_edge = next((e for e in data["edges"] if e["type"] == "PROCESS_PIPE"), None)
                if proc_edge is None:
                    raise ValueError(f"No PROCESS_PIPE edge available for DIRECTED_PATH_AUDIT on {diagram_id}")
                seq = [nodes_by_id[proc_edge["source"]]["tag"], nodes_by_id[proc_edge["target"]]["tag"]]
            valid = self.flow_engine.audit_directed_path(data, seq)
            question = (
                f"Is the ordered tag sequence [{' -> '.join(seq)}] a valid traversable directed process path "
                f"where every consecutive pair is joined by a solid process pipe in that direction and no valve "
                f"along the path is closed?"
            )
            expected_schema = {"path_valid": "boolean"}
            ground_truth = {"path_valid": valid}
            evidence = {"tag_sequence": seq, "path_valid": valid}
            trace = f"Directed path audit for {seq}: {valid}."

        else:
            raise ValueError(f"Unsupported task type: {task_type}")

        return TaskRecord(
            task_id=task_id,
            diagram_id=diagram_id,
            seed=seed,
            pair_id=pair_id,
            pair_role=pair_role,
            edit_type=edit_type,
            difficulty_tier=difficulty_tier,
            task_type=task_type,
            image_path=Path(png_path).as_posix(),
            svg_path=Path(svg_path).as_posix(),
            graph_path=Path(graph_path).as_posix(),
            manifest_path=Path(manifest_path).as_posix(),
            question=question,
            expected_schema=expected_schema,
            ground_truth=ground_truth,
            solver_evidence=evidence,
            reasoning_trace=trace,
        )
