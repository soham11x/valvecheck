"""Cross-platform path resolution helpers for dataset manifests and bundle assets."""
from __future__ import annotations

from pathlib import Path


def resolve_manifest_asset(
    raw_path: str | Path,
    manifest_dir: Path,
    diagram_id: str | None = None,
) -> Path:
    """Resolve an asset path stored in a dataset manifest across OSes and relocated folders."""
    norm = Path(str(raw_path).replace("\\", "/"))

    rel_direct = manifest_dir / norm
    if rel_direct.is_file():
        return rel_direct

    parts = norm.parts
    run_name = manifest_dir.name
    if run_name in parts:
        idx = len(parts) - 1 - parts[::-1].index(run_name)
        if idx + 1 < len(parts):
            candidate = manifest_dir / Path(*parts[idx + 1 :])
            if candidate.is_file():
                return candidate

    fname = norm.name
    if fname:
        subdirs: list[str] = ["edit", "base"] if "edit" in parts else ["base", "edit"]
        if diagram_id:
            subdirs.append(diagram_id)
        for sub in subdirs:
            for candidate in (
                manifest_dir / sub / fname,
                manifest_dir / sub / "artifacts" / fname,
            ):
                if candidate.is_file():
                    return candidate

    if norm.is_file():
        return norm

    return norm
