from __future__ import annotations

from pathlib import Path
from typing import Any


class ChartBuilder:
    def render_all(self, summary: dict[str, Any], output_dir: Path) -> list[Path]:
        raise NotImplementedError
