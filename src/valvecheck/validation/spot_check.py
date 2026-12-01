from __future__ import annotations

from pathlib import Path


class SpotCheckExporter:
    def export(
        self,
        manifest_path: Path,
        output_csv: Path,
        output_html: Path,
        count: int = 15,
        seed: int = 42,
    ) -> tuple[Path, Path]:
        raise NotImplementedError
