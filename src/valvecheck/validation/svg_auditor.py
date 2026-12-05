"""Independent validation gates for canonical graph, SVG agreement, hashes, and counterfactual locality."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from valvecheck.renderer.layout import LayoutValidationError, audit as audit_layout
from valvecheck.renderer.render import verify_svg_agreement
from valvecheck.schemas import AuditIssue, AuditReport


class SVGAuditor:
    """Audits diagram bundles and dataset manifests against structural, geometry, SVG, and hash gates."""

    def audit_bundle(self, manifest_path: Path) -> list[AuditIssue]:
        issues: list[AuditIssue] = []
        manifest_path = Path(manifest_path)
        folder = manifest_path.parent
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        diagram_id = manifest.get("diagram_id", manifest_path.stem)

        # 1. Verify artifact existence & SHA-256 hashes
        for filename, expected_hash in manifest.get("artifacts", {}).items():
            fpath = folder / filename
            if not fpath.exists():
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

        artifacts = manifest.get("artifacts", {})
        graph_rel = next(
            (k for k in artifacts if k.endswith(".graph.json")),
            f"artifacts/{diagram_id}.graph.json",
        )
        svg_rel = next(
            (k for k in artifacts if k.endswith(".svg")),
            f"artifacts/{diagram_id}.svg",
        )
        graph_file = folder / graph_rel
        if not graph_file.exists():
            graph_file = folder / f"{diagram_id}.graph.json"
        svg_file = folder / svg_rel
        if not svg_file.exists():
            svg_file = folder / f"{diagram_id}.svg"
        if not graph_file.exists() or not svg_file.exists():
            return issues

        graph = json.loads(graph_file.read_text(encoding="utf-8"))

        # 2. Re-run geometry & structural audit
        try:
            audit_layout(copy.deepcopy(graph))
        except LayoutValidationError as exc:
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
        except ValueError as exc:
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

    def run_audit(self, dataset_manifest_path: Path) -> AuditReport:
        dataset_manifest_path = Path(dataset_manifest_path)
        data: dict[str, Any] = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))

        # Support either a single per-diagram manifest or a dataset-level manifest
        if "diagrams" in data:
            manifest_paths = [Path(d["manifest_path"]) for d in data["diagrams"]]
        else:
            manifest_paths = [dataset_manifest_path]

        all_issues: list[AuditIssue] = []
        passed = 0
        failed = 0
        for mp in manifest_paths:
            bundle_issues = self.audit_bundle(mp)
            if bundle_issues:
                failed += 1
                all_issues.extend(bundle_issues)
            else:
                passed += 1

        return AuditReport(
            total_checked=len(manifest_paths),
            passed=passed,
            failed=failed,
            issues=all_issues,
        )
