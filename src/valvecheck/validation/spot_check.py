"""Human spot-check exporter for stratified 1500px diagram legibility audits."""
from __future__ import annotations

import csv
import html
import json
import random
from pathlib import Path
from typing import Any

from valvecheck.schemas import DatasetManifest, DifficultyTier


class SpotCheckExporter:
    """Exports a stratified sample of diagrams to CSV and HTML for human review."""

    def export(
        self,
        manifest_path: Path,
        output_csv: Path,
        output_html: Path,
        count: int = 15,
        seed: int = 42,
    ) -> tuple[Path, Path]:
        manifest_path = Path(manifest_path)
        output_csv = Path(output_csv)
        output_html = Path(output_html)
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        output_html.parent.mkdir(parents=True, exist_ok=True)

        ds = DatasetManifest.model_validate(
            json.loads(manifest_path.read_text(encoding="utf-8"))
        )

        rng = random.Random(f"{seed}/spotcheck")
        by_tier: dict[DifficultyTier, list[Any]] = {t: [] for t in DifficultyTier}
        for d in ds.diagrams:
            by_tier[d.tier].append(d)
        for t in by_tier:
            by_tier[t].sort(key=lambda d: d.diagram_id)
            rng.shuffle(by_tier[t])

        # Round-robin stratified selection across tiers
        selected = []
        tier_order = [DifficultyTier.EASY, DifficultyTier.MEDIUM, DifficultyTier.HARD]
        while len(selected) < count and any(by_tier[t] for t in tier_order):
            for t in tier_order:
                if by_tier[t] and len(selected) < count:
                    selected.append(by_tier[t].pop(0))

        tasks_by_diagram: dict[str, list[Any]] = {}
        for t in ds.tasks:
            tasks_by_diagram.setdefault(t.diagram_id, []).append(t)

        with output_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "index",
                    "diagram_id",
                    "tier",
                    "family",
                    "seed",
                    "ref_png_path",
                    "tag_readability_ok",
                    "trace_readability_ok",
                    "answer_agreement_ok",
                    "notes",
                ]
            )
            for idx, d in enumerate(selected, start=1):
                writer.writerow(
                    [
                        idx,
                        d.diagram_id,
                        d.tier.value,
                        d.family,
                        d.seed,
                        d.ref_png_path,
                        "PENDING",
                        "PENDING",
                        "PENDING",
                        "",
                    ]
                )

        cards: list[str] = []
        for idx, d in enumerate(selected, start=1):
            img_src = Path(d.ref_png_path).resolve().as_uri()
            sample_tasks = tasks_by_diagram.get(d.diagram_id, [])[:2]
            task_html = "".join(
                f"<li><b>{html.escape(t.task_type.value)}</b>: {html.escape(t.question)} "
                f"<code>{html.escape(json.dumps(t.ground_truth))}</code></li>"
                for t in sample_tasks
            )
            cards.append(
                f"<section style='border:1px solid #cbd5e1;padding:16px;margin:16px 0;border-radius:8px;'>"
                f"<h2>#{idx} {html.escape(d.diagram_id)} ({html.escape(d.tier.value)} / {html.escape(d.family)})</h2>"
                f"<img src='{html.escape(img_src)}' style='max-width:100%;border:1px solid #e2e8f0;' alt='{html.escape(d.diagram_id)}'/>"
                f"<ul>{task_html}</ul>"
                f"</section>"
            )

        html_doc = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>ValveCheck Spot-Check Audit</title></head>"
            "<body style='font-family:sans-serif;max-width:1560px;margin:0 auto;padding:24px;'>"
            f"<h1>ValveCheck Human Spot-Check Audit ({len(selected)} diagrams)</h1>"
            + "".join(cards)
            + "</body></html>\n"
        )
        output_html.write_text(html_doc, encoding="utf-8")
        return output_csv, output_html
