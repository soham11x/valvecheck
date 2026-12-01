from __future__ import annotations

from valvecheck.schemas import EditType, PlantGraph


class CounterfactualMutator:
    def mutate(
        self,
        base_graph: PlantGraph,
        edit_type: EditType,
        source_tag: str,
        target_tag: str,
    ) -> tuple[PlantGraph, str]:
        raise NotImplementedError
