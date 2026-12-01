from __future__ import annotations

from valvecheck.schemas import PlantGraph


class SignalEngine:
    def direct_process_neighbors(self, plant: PlantGraph, target_tag: str) -> list[str]:
        raise NotImplementedError

    def direct_signal_neighbors(self, plant: PlantGraph, target_tag: str) -> list[str]:
        raise NotImplementedError
