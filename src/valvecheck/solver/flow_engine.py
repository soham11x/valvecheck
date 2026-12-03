"""Deterministic directed flow solver operating on canonical v4 P&ID graphs."""
from __future__ import annotations

from typing import Any

import networkx as nx

from valvecheck.schemas import (
    CanonicalGraph,
    EdgeType,
    INSTRUMENT_NODE_TYPES,
    STATEFUL_VALVE_TYPES,
)


def _as_dict(graph: CanonicalGraph | dict[str, Any]) -> dict[str, Any]:
    if isinstance(graph, CanonicalGraph):
        return graph.model_dump(mode="json")
    return graph


class FlowEngine:
    """Directed process-flow traversal engine (explicit valve nodes, signal exclusion)."""

    def build_fluid_graph(
        self,
        graph: CanonicalGraph | dict[str, Any],
        forced_closed_tags: set[str] | None = None,
    ) -> nx.MultiDiGraph:
        data = _as_dict(graph)
        forced_closed = forced_closed_tags or set()
        g = nx.MultiDiGraph()
        nodes_by_id: dict[str, dict[str, Any]] = {}

        for node in data["nodes"]:
            nodes_by_id[node["id"]] = node
            ntype = node["type"]
            if ntype in INSTRUMENT_NODE_TYPES:
                continue
            tag = node["tag"]
            is_closed = (
                ntype in STATEFUL_VALVE_TYPES and node.get("state") == "closed"
            ) or (tag in forced_closed)
            if is_closed:
                continue
            g.add_node(tag, node_id=node["id"], node_type=ntype)

        for edge in data["edges"]:
            etype = edge["type"]
            if etype != EdgeType.PROCESS_PIPE.value and etype != EdgeType.PROCESS_PIPE:
                continue
            u = nodes_by_id.get(edge["source"])
            v = nodes_by_id.get(edge["target"])
            if u is None or v is None:
                continue
            if u["tag"] not in g or v["tag"] not in g:
                continue
            g.add_edge(u["tag"], v["tag"], edge_id=edge["id"])

        return g

    def is_reachable(
        self,
        graph: CanonicalGraph | dict[str, Any],
        source_tag: str,
        target_tag: str,
        forced_closed_tags: set[str] | None = None,
    ) -> bool:
        g = self.build_fluid_graph(graph, forced_closed_tags=forced_closed_tags)
        if source_tag not in g or target_tag not in g:
            return False
        return nx.has_path(g, source_tag, target_tag)

    def shortest_valid_path(
        self,
        graph: CanonicalGraph | dict[str, Any],
        source_tag: str,
        target_tag: str,
        forced_closed_tags: set[str] | None = None,
    ) -> list[str] | None:
        g = self.build_fluid_graph(graph, forced_closed_tags=forced_closed_tags)
        if source_tag not in g or target_tag not in g:
            return None
        try:
            return list(nx.shortest_path(g, source_tag, target_tag))
        except nx.NetworkXNoPath:
            return None

    def audit_directed_path(
        self,
        graph: CanonicalGraph | dict[str, Any],
        tag_sequence: list[str],
    ) -> bool:
        """Return True iff tag_sequence is a valid traversable directed process path."""
        if len(tag_sequence) < 2:
            return False
        g = self.build_fluid_graph(graph)
        for u, v in zip(tag_sequence, tag_sequence[1:]):
            if not g.has_edge(u, v):
                return False
        return True
