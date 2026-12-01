from __future__ import annotations

import networkx as nx

from valvecheck.schemas import PlantGraph


class FlowEngine:
    def build_fluid_graph(self, plant: PlantGraph) -> nx.MultiDiGraph:
        raise NotImplementedError

    def is_reachable(self, plant: PlantGraph, source_tag: str, target_tag: str) -> bool:
        raise NotImplementedError

    def shortest_valid_path(
        self, plant: PlantGraph, source_tag: str, target_tag: str
    ) -> list[str] | None:
        raise NotImplementedError

    def audit_backflow(
        self, plant: PlantGraph, downstream_tag: str, upstream_tag: str
    ) -> tuple[bool, list[str]]:
        raise NotImplementedError
