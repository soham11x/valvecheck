from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import svgwrite


class LegendRenderer:
    def draw_legend(
        self,
        dwg: svgwrite.Drawing,
        canvas_width: int,
        canvas_height: int,
        strip_height: int = 150,
    ) -> Any:
        raise NotImplementedError
