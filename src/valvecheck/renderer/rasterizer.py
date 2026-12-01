from __future__ import annotations

from pathlib import Path


class Rasterizer:
    def __init__(self, backend: str = "auto", scale: float = 2.0) -> None:
        self.backend = backend
        self.scale = scale

    def svg_to_png(self, svg_path: Path, png_path: Path) -> Path:
        raise NotImplementedError
