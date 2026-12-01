from __future__ import annotations

from valvecheck.schemas import PlantGraph
from valvecheck.solver.flow_engine import FlowEngine


class FaultEngine:
    def __init__(self, flow_engine: FlowEngine | None = None) -> None:
        self.flow_engine = flow_engine or FlowEngine()

    def find_isolation_valves(
        self, plant: PlantGraph, source_tag: str, target_tag: str
    ) -> list[str]:
        raise NotImplementedError

    def simulate_valve_stuck_closed(
        self, plant: PlantGraph, source_tag: str, fault_valve_tag: str
    ) -> list[str]:
        raise NotImplementedError
