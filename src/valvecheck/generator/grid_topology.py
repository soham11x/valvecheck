from __future__ import annotations

import random

from valvecheck.schemas import DifficultyTier, PlantGraph


class GridTopologyBuilder:
    def __init__(self, seed: int) -> None:
        self.seed = seed
        self.rng = random.Random(seed)

    def build(self, difficulty_tier: DifficultyTier, graph_id: str) -> PlantGraph:
        raise NotImplementedError
