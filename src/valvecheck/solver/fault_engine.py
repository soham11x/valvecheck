"""Deterministic isolation-valve and valve-fault impact solver."""
from __future__ import annotations

from typing import Any

from valvecheck.schemas import (
    CanonicalGraph,
    EQUIPMENT_NODE_TYPES,
    MANUAL_VALVE_TYPES,
)
from valvecheck.solver.flow_engine import FlowEngine, _as_dict


class FaultEngine:
    def __init__(self, flow_engine: FlowEngine | None = None) -> None:
        self.flow_engine = flow_engine or FlowEngine()

    def find_isolation_valves(
        self,
        graph: CanonicalGraph | dict[str, Any],
        source_tag: str,
        target_tag: str,
    ) -> list[str]:
        """Return sorted tags of currently open manual isolation valves whose individual closure disconnects source -> target."""
        data = _as_dict(graph)
        if not self.flow_engine.is_reachable(data, source_tag, target_tag):
            return []

        critical: list[str] = []
        for node in data["nodes"]:
            if node["type"] in MANUAL_VALVE_TYPES and node.get("state") == "open":
                tag = node["tag"]
                if not self.flow_engine.is_reachable(
                    data, source_tag, target_tag, forced_closed_tags={tag}
                ):
                    critical.append(tag)
        return sorted(critical)

    def simulate_valve_stuck_closed(
        self,
        graph: CanonicalGraph | dict[str, Any],
        source_tag: str,
        fault_valve_tag: str,
        target_equipment_tags: list[str] | None = None,
    ) -> list[str]:
        """Force fault_valve_tag closed and return sorted reachable target equipment tags from source_tag."""
        data = _as_dict(graph)
        if target_equipment_tags is None:
            candidates = sorted(
                n["tag"]
                for n in data["nodes"]
                if n["type"] in EQUIPMENT_NODE_TYPES and n["tag"] != source_tag
            )
        else:
            candidates = sorted(set(target_equipment_tags))

        reachable = [
            tag
            for tag in candidates
            if self.flow_engine.is_reachable(
                data, source_tag, tag, forced_closed_tags={fault_valve_tag}
            )
        ]
        return sorted(reachable)
