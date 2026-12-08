"""Diagnostic Markdown report and failure gallery generator."""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from valvecheck.report.charts import ChartBuilder
from valvecheck.report.metrics import MetricsAggregator
from valvecheck.schemas import (
    DatasetManifest,
    ErrorCategory,
    EvalResult,
    PairRole,
    TaskRecord,
    TaskType,
)


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    return f"{val * 100:.1f}%"


def _snippet(raw: str, limit: int = 160) -> str:
    return raw[:limit].replace("\r", "").replace("\n", " ").replace("`", "'")


class ReportGenerator:
    def __init__(
        self,
        aggregator: MetricsAggregator | None = None,
        charts: ChartBuilder | None = None,
    ) -> None:
        self.aggregator = aggregator or MetricsAggregator()
        self.charts = charts or ChartBuilder()

    def generate(
        self,
        results_jsonl: Path,
        output_dir: Path,
        manifest_path: Path | Sequence[Path] | None = None,
    ) -> tuple[Path, Path]:
        results_jsonl = Path(results_jsonl)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        results: list[EvalResult] = []
        if results_jsonl.exists():
            for line in results_jsonl.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    results.append(EvalResult.model_validate_json(line))

        tasks_by_id: dict[str, TaskRecord] = {}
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
            for t in ds.tasks:
                tasks_by_id[t.task_id] = t

        summary = self.aggregator.summarize(results, manifest_path=manifest_path)
        chart_paths = self.charts.render_all(summary, output_dir / "charts")

        report_path = output_dir / "diagnostic_report.md"
        gallery_path = output_dir / "failure_gallery.md"
        task_gallery_path = output_dir / "task_gallery.md"

        report_path.write_text(
            self._build_report_md(summary, chart_paths), encoding="utf-8"
        )
        gallery_path.write_text(
            self._build_failure_gallery_md(results, tasks_by_id), encoding="utf-8"
        )
        task_gallery_path.write_text(
            self._build_task_gallery_md(results, tasks_by_id), encoding="utf-8"
        )
        self.last_task_gallery_path = task_gallery_path
        return report_path, gallery_path

    def _build_report_md(
        self, summary: dict[str, Any], chart_paths: list[Path]
    ) -> str:
        models: list[str] = summary.get("models", [])
        per_model: dict[str, Any] = summary.get("per_model", {})

        lines: list[str] = [
            "# ValveCheck Diagnostic Evaluation Report",
            "",
            "## 1. Executive Leaderboard",
            "",
            "| Model | Overall Acc | Easy | Medium | Hard | CFS | Stubbornness | Blind Acc | Visual Gain | JSON Compliance |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for m in models:
            d = per_model[m]
            bt = d["by_tier"]
            vg = d["visual_gain"]
            vg_str = f"{vg * 100:+.1f}%" if vg is not None else "N/A"
            lines.append(
                f"| `{m}` | {_fmt_pct(d['overall_acc'])} | {_fmt_pct(bt.get('EASY'))} | "
                f"{_fmt_pct(bt.get('MEDIUM'))} | {_fmt_pct(bt.get('HARD'))} | "
                f"{_fmt_pct(d.get('cfs'))} | {_fmt_pct(d.get('stubbornness_rate'))} | "
                f"{_fmt_pct(d.get('blind_acc'))} | {vg_str} | {_fmt_pct(d.get('json_compliance'))} |"
            )

        lines.extend(
            [
                "",
                "## 2. Per-Task-Type Breakdown",
                "",
                "| Model | " + " | ".join(t.value for t in TaskType) + " |",
                "| --- | " + " | ".join("---" for _ in TaskType) + " |",
            ]
        )
        for m in models:
            btt = per_model[m]["by_task_type"]
            vals = " | ".join(_fmt_pct(btt.get(t.value)) for t in TaskType)
            lines.append(f"| `{m}` | {vals} |")

        edit_types = sorted(
            {et for m in models for et in per_model[m].get("cfs_by_edit_type", {}).keys()}
        )
        lines.extend(
            [
                "",
                "## 3. Counterfactual Vulnerability by Edit Class",
                "",
            ]
        )
        if edit_types:
            lines.append("| Model | Edit Type | Pairs | CFS | Stubbornness Rate |")
            lines.append("| --- | --- | --- | --- | --- |")
            for m in models:
                for et in edit_types:
                    info = per_model[m].get("cfs_by_edit_type", {}).get(et)
                    if info:
                        lines.append(
                            f"| `{m}` | `{et}` | {int(info['pair_count'])} | "
                            f"{_fmt_pct(info['cfs'])} | {_fmt_pct(info['stubbornness_rate'])} |"
                        )
        else:
            lines.append("_No counterfactual pairs were evaluated._")

        lines.extend(
            [
                "",
                "## 4. Error Taxonomy Breakdown",
                "",
                "| Model | " + " | ".join(c.value for c in ErrorCategory) + " |",
                "| --- | " + " | ".join("---" for _ in ErrorCategory) + " |",
            ]
        )
        for m in models:
            ec = per_model[m]["error_counts"]
            vals = " | ".join(str(ec.get(c.value, 0)) for c in ErrorCategory)
            lines.append(f"| `{m}` | {vals} |")

        lines.extend(
            [
                "",
                "## 5. Key Engineering Findings",
                "",
            ]
        )
        if models:
            best_m = max(models, key=lambda m: per_model[m]["overall_acc"] or 0.0)
            lines.append(
                f"- Highest overall multimodal primary score: `{best_m}` "
                f"({_fmt_pct(per_model[best_m]['overall_acc'])})."
            )
            for m in models:
                d = per_model[m]
                if d.get("stubbornness_rate") is not None:
                    lines.append(
                        f"- `{m}` Counterfactual Flip Sensitivity (CFS): {_fmt_pct(d['cfs'])}, "
                        f"Stubbornness Rate: {_fmt_pct(d['stubbornness_rate'])}."
                    )
        else:
            lines.append("- No evaluation results found.")

        lines.extend(["", "## 6. Diagnostic Charts", ""])
        for cp in chart_paths:
            lines.append(f"![{cp.stem}](charts/{cp.name})")

        return "\n".join(lines) + "\n"

    def _build_failure_gallery_md(
        self, results: list[EvalResult], tasks_by_id: dict[str, TaskRecord]
    ) -> str:
        lines: list[str] = [
            "# ValveCheck Failure Gallery",
            "",
        ]
        # Prioritize counterfactual blindness failures, then other failures
        priority = {
            ErrorCategory.VISUAL_BLINDNESS_VALVE: 0,
            ErrorCategory.SIGNAL_FLUID_CONFUSION: 1,
            ErrorCategory.VISUAL_BLINDNESS_DIRECTION: 2,
            ErrorCategory.MULTI_HOP_REASONING_ERROR: 3,
            ErrorCategory.JSON_PARSE_ERROR: 4,
        }
        failures = [
            r
            for r in results
            if r.prompt_mode == "multimodal" and r.error_category is not None
        ]
        failures.sort(
            key=lambda r: (
                priority.get(r.error_category, 99),
                r.model_id,
                r.task_id,
            )
        )

        selected: list[EvalResult] = []
        seen_keys: set[tuple[str, str]] = set()
        for f in failures:
            key = (f.model_id, f.pair_id or f.task_id)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            selected.append(f)
            if len(selected) >= 6:
                break

        if not selected:
            lines.append("_No multimodal failures recorded._")
            return "\n".join(lines) + "\n"

        # Index pair counterparts for side-by-side display
        by_pair: dict[tuple[str, str, PairRole], EvalResult] = {}
        for r in results:
            if r.prompt_mode == "multimodal" and r.pair_id is not None:
                by_pair[(r.model_id, r.pair_id, r.pair_role)] = r

        for idx, f in enumerate(selected, start=1):
            task = tasks_by_id.get(f.task_id)
            lines.append(f"## Case {idx}: `{f.task_id}` (`{f.error_category.value}`)")
            lines.append(f"- **Model:** `{f.model_id}` | **Tier:** `{f.difficulty_tier.value}` | **Task:** `{f.task_type.value}`")
            if task is not None:
                lines.append(f"- **Question:** {task.question}")
                lines.append(f"- **Ground Truth:** `{json.dumps(task.ground_truth)}`")
                img = task.image_path
                lines.append(f"- **Image:** `{img}`")
            lines.append(f"- **Predicted JSON:** `{json.dumps(f.parsed_json)}` (raw: `{_snippet(f.raw_response)}`)")
            if f.pair_id is not None:
                other_role = PairRole.EDIT if f.pair_role == PairRole.BASE else PairRole.BASE
                other = by_pair.get((f.model_id, f.pair_id, other_role))
                if other is not None:
                    lines.append(
                        f"- **Counterpart ({other_role.value}):** `{other.task_id}` -> predicted `{json.dumps(other.parsed_json)}`"
                    )
            lines.append("")

        return "\n".join(lines) + "\n"

    def _build_task_gallery_md(
        self, results: list[EvalResult], tasks_by_id: dict[str, TaskRecord]
    ) -> str:
        lines: list[str] = [
            "# ValveCheck Task Gallery",
            "",
        ]
        mm_results = [r for r in results if r.prompt_mode == "multimodal"]
        if not mm_results:
            lines.append("_No multimodal tasks recorded._")
            return "\n".join(lines) + "\n"

        by_pair: dict[tuple[str, str, PairRole], EvalResult] = {}
        blind_by_key: dict[tuple[str, str], EvalResult] = {}
        for r in results:
            if r.prompt_mode == "multimodal" and r.pair_id is not None:
                by_pair[(r.model_id, r.pair_id, r.pair_role)] = r
            elif r.prompt_mode == "text_only":
                blind_by_key[(r.model_id, r.task_id)] = r

        for idx, r in enumerate(mm_results, start=1):
            task = tasks_by_id.get(r.task_id)
            status = "PASS" if r.primary_score >= 1.0 else (
                r.error_category.value if r.error_category is not None else "FAIL"
            )
            elapsed_s = r.latency_ms / 1000.0
            lines.append(f"## Task {idx}: `{r.task_id}` (`{status}`)")
            lines.append(
                f"- **Model:** `{r.model_id}` | **Tier:** `{r.difficulty_tier.value}` | "
                f"**Task:** `{r.task_type.value}` | **Score:** `{r.primary_score:.2f}` | "
                f"**Time Elapsed:** `{elapsed_s:.2f}s`"
            )
            if task is not None:
                lines.append(f"- **Question:** {task.question}")
                lines.append(f"- **Ground Truth:** `{json.dumps(task.ground_truth)}`")
                lines.append(f"- **Image:** `{task.image_path}`")
            lines.append(f"- **Predicted JSON:** `{json.dumps(r.parsed_json)}` (raw: `{_snippet(r.raw_response)}`)")
            blind = blind_by_key.get((r.model_id, r.task_id))
            if blind is not None:
                lines.append(
                    f"- **Blind Baseline (`text_only`):** `{json.dumps(blind.parsed_json)}` (score: `{blind.primary_score:.2f}`)"
                )
            if r.pair_id is not None:
                other_role = PairRole.EDIT if r.pair_role == PairRole.BASE else PairRole.BASE
                other = by_pair.get((r.model_id, r.pair_id, other_role))
                if other is not None:
                    lines.append(
                        f"- **Counterpart ({other_role.value}):** `{other.task_id}` -> predicted `{json.dumps(other.parsed_json)}`"
                    )
            lines.append("")

        return "\n".join(lines) + "\n"
