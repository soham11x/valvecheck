"""Deterministic process-vs-signal neighbor discrimination solver."""
from __future__ import annotations

from typing import Any

from valvecheck.schemas import CanonicalGraph, EdgeType
from valvecheck.solver.flow_engine import _as_dict


class SignalEngine:
    """Distinguishes direct solid PROCESS_PIPE neighbors from dashed SIGNAL_LINE neighbors."""

    def direct_process_neighbors(
        self, graph: CanonicalGraph | dict[str, Any], target_tag: str
    ) -> list[str]:
        """Return sorted tags joined to target_tag by one solid PROCESS_PIPE edge (either direction, ignoring valve state)."""
        data = _as_dict(graph)
        nodes_by_id = {n["id"]: n for n in data["nodes"]}
        neighbors: set[str] = set()
        for edge in data["edges"]:
            etype = edge["type"]
            if etype != EdgeType.PROCESS_PIPE.value and etype != EdgeType.PROCESS_PIPE:
                continue
            u = nodes_by_id.get(edge["source"])
            v = nodes_by_id.get(edge["target"])
            if u is None or v is None:
                continue
            if u["tag"] == target_tag:
                neighbors.add(v["tag"])
            elif v["tag"] == target_tag:
                neighbors.add(u["tag"])
        return sorted(neighbors)

    def direct_signal_neighbors(
        self, graph: CanonicalGraph | dict[str, Any], target_tag: str
    ) -> list[str]:
        """Return sorted tags joined to target_tag by one dashed SIGNAL_LINE edge (either direction)."""
        data = _as_dict(graph)
        nodes_by_id = {n["id"]: n for n in data["nodes"]}
        neighbors: set[str] = set()
        for edge in data["edges"]:
            etype = edge["type"]
            if etype != EdgeType.SIGNAL_LINE.value and etype != EdgeType.SIGNAL_LINE:
                continue
            u = nodes_by_id.get(edge["source"])
            v = nodes_by_id.get(edge["target"])
            if u is None or v is None:
                continue
            if u["tag"] == target_tag:
                neighbors.add(v["tag"])
            elif v["tag"] == target_tag:
                neighbors.add(u["tag"])
        return sorted(neighbors)
