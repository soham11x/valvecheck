from __future__ import annotations

from valvecheck.schemas import PlantGraph, RoutedLayout


class OrthogonalRouter:
    CELL_W: int = 280
    CELL_H: int = 220
    MARGIN_TOP: int = 90
    MARGIN_LEFT: int = 80
    MARGIN_RIGHT: int = 80
    MARGIN_BOTTOM: int = 170
    TRACK_OFFSETS: tuple[int, ...] = (-22, 0, 22)
    MIN_COMPONENT_SEGMENT_PX: int = 90
    MIN_CROSSING_CLEARANCE_PX: int = 45

    def route(self, plant: PlantGraph) -> RoutedLayout:
        raise NotImplementedError
