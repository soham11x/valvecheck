from __future__ import annotations

from pathlib import Path

from valvecheck.renderer.legend import LegendRenderer
from valvecheck.renderer.symbols import SymbolLibrary
from valvecheck.schemas import PlantGraph, RoutedLayout


class SVGCanvasBuilder:
    def __init__(
        self,
        symbols: SymbolLibrary | None = None,
        legend: LegendRenderer | None = None,
    ) -> None:
        self.symbols = symbols or SymbolLibrary()
        self.legend = legend or LegendRenderer()

    def render_svg(
        self,
        plant: PlantGraph,
        layout: RoutedLayout,
        output_path: Path,
        title: str | None = None,
    ) -> Path:
        raise NotImplementedError
