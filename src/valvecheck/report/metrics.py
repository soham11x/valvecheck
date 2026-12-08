"""Diagnostic metric aggregation for multi-VLM evaluation results."""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from valvecheck.schemas import (
    DatasetManifest,
    DifficultyTier,
    ErrorCategory,
    EvalResult,
    PairRole,
    TaskType,
)


def _mean(vals: list[float]) -> float | None:
    if not vals:
        return None
    return round(sum(vals) / len(vals), 4)


class MetricsAggregator:
    """Computes accuracy, CFS, stubbornness, visual gain, and crossing curves."""

    def compute_cfs(self, results: list[EvalResult]) -> dict[str, dict[str, Any]]:
        """Compute Counterfactual Flip Sensitivity and Stubbornness Rate per model & edit type."""
        grouped: dict[tuple[str, str, str], dict[PairRole, EvalResult]] = defaultdict(dict)
        for r in results:
            if (
                r.prompt_mode == "multimodal"
                and r.pair_id is not None
                and r.edit_type is not None
                and r.pair_role in (PairRole.BASE, PairRole.EDIT)
            ):
                grouped[(r.model_id, r.edit_type.value, r.pair_id)][r.pair_role] = r

        by_model_edit: dict[tuple[str, str], list[tuple[EvalResult, EvalResult]]] = defaultdict(list)
        for (model_id, edit_type, _pair_id), pair_map in grouped.items():
            if PairRole.BASE in pair_map and PairRole.EDIT in pair_map:
                by_model_edit[(model_id, edit_type)].append(
                    (pair_map[PairRole.BASE], pair_map[PairRole.EDIT])
                )

        out: dict[str, dict[str, Any]] = {}
        overall_by_model: dict[str, list[tuple[EvalResult, EvalResult]]] = defaultdict(list)
        for (model_id, edit_type), pairs in sorted(by_model_edit.items()):
            overall_by_model[model_id].extend(pairs)
            n = len(pairs)
            flips = sum(
                1 for b, e in pairs if b.primary_score >= 1.0 and e.primary_score >= 1.0
            )
            stubborn = sum(
                1
                for b, e in pairs
                if b.parse_success and e.parse_success and b.parsed_json == e.parsed_json
            )
            out.setdefault(model_id, {})[edit_type] = {
                "pair_count": float(n),
                "cfs": round(flips / n, 4),
                "stubbornness_rate": round(stubborn / n, 4),
            }

        for model_id, pairs in overall_by_model.items():
            n = len(pairs)
            flips = sum(
                1 for b, e in pairs if b.primary_score >= 1.0 and e.primary_score >= 1.0
            )
            stubborn = sum(
                1
                for b, e in pairs
                if b.parse_success and e.parse_success and b.parsed_json == e.parsed_json
            )
            out.setdefault(model_id, {})["OVERALL"] = {
                "pair_count": float(n),
                "cfs": round(flips / n, 4),
                "stubbornness_rate": round(stubborn / n, 4),
            }

        return out

    def summarize(
        self,
        results: list[EvalResult],
        manifest_path: Path | Sequence[Path] | None = None,
    ) -> dict[str, Any]:
        models = sorted({r.model_id for r in results})
        cfs_by_model = self.compute_cfs(results)

        task_crossings: dict[str, int] = {}
        manifest_paths = (
            []
            if manifest_path is None
            else ([Path(manifest_path)] if isinstance(manifest_path, (str, Path)) else [Path(p) for p in manifest_path])
        )
        for mp in manifest_paths:
            if not mp.exists():
                continue
            ds = DatasetManifest.model_validate(
                json.loads(mp.read_text(encoding="utf-8"))
            )
            diagram_crossings: dict[str, int] = {}
            for d in ds.diagrams:
                m_path = Path(str(d.manifest_path).replace("\\", "/"))
                if m_path.exists():
                    m_data = json.loads(m_path.read_text(encoding="utf-8"))
                    diagram_crossings[d.diagram_id] = int(
                        m_data.get("achieved_knobs", {}).get("crossing_count", 0)
                    )
            for t in ds.tasks:
                if t.diagram_id in diagram_crossings:
                    task_crossings[t.task_id] = diagram_crossings[t.diagram_id]

        per_model: dict[str, Any] = {}
        for model_id in models:
            mm = [r for r in results if r.model_id == model_id and r.prompt_mode == "multimodal"]
            blind = [r for r in results if r.model_id == model_id and r.prompt_mode == "text_only"]

            overall_acc = _mean([r.primary_score for r in mm])
            blind_acc = _mean([r.primary_score for r in blind])
            visual_gain = (
                round(overall_acc - blind_acc, 4)
                if overall_acc is not None and blind_acc is not None
                else None
            )

            by_tier = {
                tier.value: _mean(
                    [r.primary_score for r in mm if r.difficulty_tier == tier]
                )
                for tier in DifficultyTier
            }
            by_task = {
                tt.value: _mean([r.primary_score for r in mm if r.task_type == tt])
                for tt in TaskType
            }
            json_comp = _mean(
                [
                    1.0
                    if (r.parse_success and r.error_category != ErrorCategory.JSON_PARSE_ERROR)
                    else 0.0
                    for r in mm
                ]
            )

            error_counts: dict[str, int] = {}
            for cat in ErrorCategory:
                cnt = sum(1 for r in mm if r.error_category == cat)
                if cnt > 0:
                    error_counts[cat.value] = cnt

            crossing_buckets: dict[int, list[float]] = defaultdict(list)
            for r in mm:
                if r.task_id in task_crossings:
                    crossing_buckets[task_crossings[r.task_id]].append(r.primary_score)
            acc_vs_crossings = {
                k: round(sum(v) / len(v), 4)
                for k, v in sorted(crossing_buckets.items())
            }

            cfs_overall = cfs_by_model.get(model_id, {}).get("OVERALL", {})
            per_model[model_id] = {
                "total_multimodal": len(mm),
                "total_blind": len(blind),
                "overall_acc": overall_acc,
                "by_tier": by_tier,
                "by_task_type": by_task,
                "blind_acc": blind_acc,
                "visual_gain": visual_gain,
                "json_compliance": json_comp,
                "cfs": cfs_overall.get("cfs"),
                "stubbornness_rate": cfs_overall.get("stubbornness_rate"),
                "cfs_by_edit_type": {
                    k: v
                    for k, v in cfs_by_model.get(model_id, {}).items()
                    if k != "OVERALL"
                },
                "error_counts": error_counts,
                "accuracy_vs_crossings": acc_vs_crossings,
            }

        return {
            "models": models,
            "per_model": per_model,
            "cfs_by_model": cfs_by_model,
        }
