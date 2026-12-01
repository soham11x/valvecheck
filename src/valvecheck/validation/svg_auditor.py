from __future__ import annotations

from pathlib import Path

from valvecheck.schemas import AuditIssue, AuditReport, PlantGraph, RoutedLayout


class SVGAuditor:
    def audit_bijection(self, plant: PlantGraph, svg_path: Path) -> list[AuditIssue]:
        raise NotImplementedError

    def audit_collisions(self, layout: RoutedLayout, task_id: str) -> list[AuditIssue]:
        raise NotImplementedError

    def audit_counterfactual_locality(
        self,
        base_png: Path,
        edit_png: Path,
        task_id: str,
        allowed_region: tuple[float, float, float, float] | None = None,
    ) -> list[AuditIssue]:
        raise NotImplementedError

    def run_audit(self, manifest_path: Path) -> AuditReport:
        raise NotImplementedError
