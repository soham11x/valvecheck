from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import svgwrite

from valvecheck.schemas import InlineComponent, PlantNode, Point2D


class SymbolLibrary:
    def draw_node(
        self, dwg: svgwrite.Drawing, node: PlantNode, center: Point2D
    ) -> Any:
        raise NotImplementedError

    def draw_inline_component(
        self,
        dwg: svgwrite.Drawing,
        component: InlineComponent,
        tag: str,
        center: Point2D,
        orientation: str,
    ) -> Any:
        raise NotImplementedError

    def draw_junction_dot(
        self, dwg: svgwrite.Drawing, tag: str, point: Point2D
    ) -> Any:
        raise NotImplementedError
