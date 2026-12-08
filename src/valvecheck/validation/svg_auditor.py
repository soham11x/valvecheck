"""Independent validation gates for canonical graph, SVG agreement, hashes, and counterfactual locality."""
from __future__ import annotations

import copy
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

from valvecheck.renderer.layout import LayoutValidationError, audit as audit_layout
from valvecheck.renderer.render import verify_svg_agreement
from valvecheck.schemas import AuditIssue, AuditReport


class SVGAuditor:
    """Audits diagram bundles and dataset manifests against structural, geometry, SVG, and hash gates."""

    def audit_bundle(self, manifest_path: Path) -> list[AuditIssue]:
        issues: list[AuditIssue] = []
        manifest_path = Path(manifest_path)
        folder = manifest_path.parent
        fallback_id = manifest_path.stem.removesuffix(".manifest")
        if not manifest_path.is_file():
            return [
                AuditIssue(
                    diagram_id=fallback_id,
                    check_name="manifest_missing",
                    message=f"Missing bundle manifest: {manifest_path}",
                )
            ]
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return [
                AuditIssue(
                    diagram_id=fallback_id,
                    check_name="manifest_invalid",
                    message=f"Failed to read manifest {manifest_path}: {exc}",
                )
            ]
        diagram_id = manifest.get("diagram_id", fallback_id)

        # 1. Verify artifact existence & SHA-256 hashes
        artifacts = manifest.get("artifacts", {})
        if not artifacts:
            issues.append(
                AuditIssue(
                    diagram_id=diagram_id,
                    check_name="artifacts_empty",
                    message="Bundle manifest declares no artifacts",
                )
            )
        for filename, expected_hash in artifacts.items():
            fpath = folder / filename
            if not fpath.is_file():
                issues.append(
                    AuditIssue(
                        diagram_id=diagram_id,
                        check_name="artifact_missing",
                        message=f"Missing artifact {filename}",
                    )
                )
                continue
            actual_hash = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                issues.append(
                    AuditIssue(
                        diagram_id=diagram_id,
                        check_name="artifact_hash_mismatch",
                        message=f"Hash mismatch for {filename}: expected {expected_hash}, got {actual_hash}",
                    )
                )

        graph_rel = next(
            (k for k in artifacts if k.endswith(".graph.json")),
            f"artifacts/{diagram_id}.graph.json",
        )
        svg_rel = next(
            (k for k in artifacts if k.endswith(".svg")),
            f"artifacts/{diagram_id}.svg",
        )
        graph_file = folder / graph_rel
        if not graph_file.is_file():
            graph_file = folder / f"{diagram_id}.graph.json"
        svg_file = folder / svg_rel
        if not svg_file.is_file():
            svg_file = folder / f"{diagram_id}.svg"
        if not graph_file.is_file() or not svg_file.is_file():
            return issues

        try:
            graph = json.loads(graph_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(
                AuditIssue(
                    diagram_id=diagram_id,
                    check_name="graph_invalid",
                    message=f"Failed to parse graph JSON {graph_file.name}: {exc}",
                )
            )
            return issues

        # 2. Re-run geometry & structural audit
        try:
            audit_layout(copy.deepcopy(graph))
        except (LayoutValidationError, KeyError, TypeError, ValueError) as exc:
            issues.append(
                AuditIssue(
                    diagram_id=diagram_id,
                    check_name="geometry_audit",
                    message=str(exc),
                )
            )

        # 3. Re-run visible-content SVG agreement audit
        try:
            verify_svg_agreement(svg_file.read_bytes(), graph)
        except (ValueError, ET.ParseError, KeyError, TypeError) as exc:
            issues.append(
                AuditIssue(
                    diagram_id=diagram_id,
                    check_name="svg_visible_content_audit",
                    message=str(exc),
                )
            )

        return issues

    def audit_counterfactual_locality(
        self,
        base_png: Path,
        edit_png: Path,
        diagram_id: str,
        allowed_region: tuple[float, float, float, float] | None = None,
    ) -> list[AuditIssue]:
        import numpy as np
        from PIL import Image

        issues: list[AuditIssue] = []
        img_a = np.asarray(Image.open(base_png).convert("RGB"))
        img_b = np.asarray(Image.open(edit_png).convert("RGB"))

        if img_a.shape != img_b.shape:
            issues.append(
                AuditIssue(
                    diagram_id=diagram_id,
                    check_name="counterfactual_dimensions",
                    message=f"Shape mismatch: {img_a.shape} vs {img_b.shape}",
                )
            )
            return issues

        diff_mask = np.any(img_a != img_b, axis=-1)
        if not np.any(diff_mask):
            issues.append(
                AuditIssue(
                    diagram_id=diagram_id,
                    check_name="counterfactual_no_diff",
                    message="Base and counterfactual PNGs are pixel-identical",
                )
            )
            return issues

        if allowed_region is not None:
            ys, xs = np.where(diff_mask)
            x1, y1, x2, y2 = allowed_region
            if xs.min() < x1 or xs.max() > x2 or ys.min() < y1 or ys.max() > y2:
                issues.append(
                    AuditIssue(
                        diagram_id=diagram_id,
                        check_name="counterfactual_locality",
                        message="Pixel diff extends outside mutated element region",
                    )
                )

        return issues

    def run_audit(
        self,
        dataset_manifest_path: Path,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> AuditReport:
        return self.run_audit_many([dataset_manifest_path], progress_callback=progress_callback)

    def run_audit_many(
        self,
        manifest_paths: list[Path],
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> AuditReport:
        entries: list[dict[str, Any]] = []
        for mp_item in manifest_paths:
            dataset_manifest_path = Path(mp_item)
            if not dataset_manifest_path.is_file():
                raise FileNotFoundError(f"Manifest not found: {dataset_manifest_path}")
            data: dict[str, Any] = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))

            # Support either a single per-diagram manifest or a dataset-level manifest
            if "diagrams" in data:
                for d in data["diagrams"]:
                    mp = Path(str(d["manifest_path"]).replace("\\", "/"))
                    if not mp.is_file():
                        did = d.get("diagram_id", "")
                        for sub in ("base", "edit", did):
                            alt = dataset_manifest_path.parent / sub / f"{did}.manifest.json"
                            if alt.is_file():
                                mp = alt
                                break
                    entries.append(
                        {
                            "manifest_path": mp,
                            "diagram_id": d.get("diagram_id") or mp.stem.removesuffix(".manifest"),
                            "tier": d.get("tier"),
                            "family": d.get("family"),
                        }
                    )
            else:
                entries.append(
                    {
                        "manifest_path": dataset_manifest_path,
                        "diagram_id": data.get("diagram_id")
                        or dataset_manifest_path.stem.removesuffix(".manifest"),
                        "tier": data.get("resolved_config", {}).get("tier"),
                        "family": data.get("accepted_family"),
                    }
                )

        all_issues: list[AuditIssue] = []
        passed = 0
        failed = 0
        total = len(entries)
        for entry in entries:
            mp = entry["manifest_path"]
            diagram_id = entry["diagram_id"]
            if progress_callback is not None:
                progress_callback(
                    {
                        "stage": "bundle_start",
                        "diagram_id": diagram_id,
                        "total": total,
                    }
                )
            bundle_issues = self.audit_bundle(mp)
            if bundle_issues:
                failed += 1
                all_issues.extend(bundle_issues)
            else:
                passed += 1
            if progress_callback is not None:
                progress_callback(
                    {
                        "stage": "bundle_done",
                        "diagram_id": diagram_id,
                        "tier": entry.get("tier"),
                        "family": entry.get("family"),
                        "passed": len(bundle_issues) == 0,
                        "issues": bundle_issues,
                    }
                )

        return AuditReport(
            total_checked=total,
            passed=passed,
            failed=failed,
            issues=all_issues,
        )
