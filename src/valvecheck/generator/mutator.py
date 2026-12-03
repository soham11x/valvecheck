"""Counterfactual minimal-edit mutations on canonical v4 P&ID graphs."""
from __future__ import annotations

import copy
from typing import Any

from valvecheck.schemas import (
    CanonicalGraph,
    EditType,
    MANUAL_VALVE_TYPES,
)
from valvecheck.solver.flow_engine import FlowEngine, _as_dict


class CounterfactualMutator:
    """Produces minimal-edit counterfactual graphs that flip ground-truth answers while freezing layout."""

    def __init__(self, flow_engine: FlowEngine | None = None) -> None:
        self.flow_engine = flow_engine or FlowEngine()

    def mutate(
        self,
        base_graph: CanonicalGraph | dict[str, Any],
        edit_type: EditType,
        source_tag: str,
        target_tag: str,
    ) -> tuple[dict[str, Any], str, list[float]]:
        """Return (mutated_graph_dict, edit_description, edit_bbox_viewbox)."""
        data = _as_dict(base_graph)
        if edit_type == EditType.VALVE_STATE_FLIP:
            return self._mutate_valve_state_flip(data, source_tag, target_tag)
        if edit_type == EditType.CROSSING_TYPE_SWAP:
            raise ValueError(
                "CROSSING_TYPE_SWAP requires an eligible process/process crossing that flips "
                "source-to-target reachability while preserving DAG and port invariants."
            )
        raise ValueError(f"Unsupported edit type: {edit_type}")

    def _mutate_valve_state_flip(
        self,
        base_data: dict[str, Any],
        source_tag: str,
        target_tag: str,
    ) -> tuple[dict[str, Any], str, list[float]]:
        base_reachable = self.flow_engine.is_reachable(base_data, source_tag, target_tag)
        candidates = [
            n
            for n in base_data["nodes"]
            if n["type"] in MANUAL_VALVE_TYPES and n.get("state") in ("open", "closed")
        ]
        # Deterministic ordering by node tag
        for node in sorted(candidates, key=lambda n: n["tag"]):
            mutated = copy.deepcopy(base_data)
            target_node = next(n for n in mutated["nodes"] if n["id"] == node["id"])
            old_state = target_node["state"]
            new_state = "closed" if old_state == "open" else "open"
            target_node["state"] = new_state

            mut_reachable = self.flow_engine.is_reachable(mutated, source_tag, target_tag)
            if mut_reachable != base_reachable:
                desc = (
                    f"Flipped manual valve {node['tag']} from {old_state} to {new_state} "
                    f"(reachability {source_tag} -> {target_tag}: {base_reachable} -> {mut_reachable})"
                )
                return mutated, desc, list(target_node["bbox"])

        raise ValueError(
            f"No eligible manual valve state flip changes reachability between {source_tag} and {target_tag}"
        )
