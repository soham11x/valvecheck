"""Matplotlib diagnostic chart builder for ValveCheck evaluation reports."""
from __future__ import annotations

from pathlib import Path
from typing import Any

def _get_plt() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


class ChartBuilder:
    """Generates the four diagnostic PNG charts under each results run's charts/ directory."""

    def render_all(self, summary: dict[str, Any], output_dir: Path) -> list[Path]:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        models: list[str] = summary.get("models", [])
        per_model: dict[str, Any] = summary.get("per_model", {})

        paths = [
            self._fig1_accuracy_by_difficulty(models, per_model, output_dir),
            self._fig2_counterfactual_sensitivity(models, per_model, output_dir),
            self._fig3_accuracy_vs_crossings(models, per_model, output_dir),
            self._fig4_multimodal_vs_blind(models, per_model, output_dir),
        ]
        return paths

    def _fig1_accuracy_by_difficulty(
        self, models: list[str], per_model: dict[str, Any], output_dir: Path
    ) -> Path:
        plt = _get_plt()
        out = output_dir / "fig1_accuracy_by_difficulty.png"
        tiers = ["EASY", "MEDIUM", "HARD"]
        fig, ax = plt.subplots(figsize=(8, 4.5))
        if models:
            x = list(range(len(tiers)))
            width = 0.8 / max(1, len(models))
            for idx, m in enumerate(models):
                vals = [per_model[m]["by_tier"].get(t) or 0.0 for t in tiers]
                offsets = [xi + (idx - (len(models) - 1) / 2) * width for xi in x]
                ax.bar(offsets, vals, width=width, label=m)
            ax.set_xticks(x)
            ax.set_xticklabels(tiers)
            ax.legend()
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Primary Score")
        ax.set_title("Accuracy by Difficulty Tier")
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(out, dpi=150)
        plt.close(fig)
        return out

    def _fig2_counterfactual_sensitivity(
        self, models: list[str], per_model: dict[str, Any], output_dir: Path
    ) -> Path:
        plt = _get_plt()
        out = output_dir / "fig2_counterfactual_sensitivity.png"
        edit_types = sorted(
            {
                et
                for m in models
                for et in per_model[m].get("cfs_by_edit_type", {}).keys()
            }
        )
        fig, ax = plt.subplots(figsize=(8, 4.5))
        if models and edit_types:
            x = list(range(len(edit_types)))
            width = 0.8 / max(1, len(models))
            for idx, m in enumerate(models):
                cfs_map = per_model[m].get("cfs_by_edit_type", {})
                vals = [cfs_map.get(et, {}).get("cfs", 0.0) for et in edit_types]
                offsets = [xi + (idx - (len(models) - 1) / 2) * width for xi in x]
                ax.bar(offsets, vals, width=width, label=m)
            ax.set_xticks(x)
            ax.set_xticklabels(edit_types)
            ax.legend()
        else:
            ax.text(0.5, 0.5, "No counterfactual pairs evaluated", ha="center", va="center")
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Counterfactual Flip Sensitivity (CFS)")
        ax.set_title("Counterfactual Flip Sensitivity by Edit Class")
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(out, dpi=150)
        plt.close(fig)
        return out

    def _fig3_accuracy_vs_crossings(
        self, models: list[str], per_model: dict[str, Any], output_dir: Path
    ) -> Path:
        plt = _get_plt()
        out = output_dir / "fig3_accuracy_vs_crossings.png"
        fig, ax = plt.subplots(figsize=(8, 4.5))
        plotted = False
        for m in models:
            curve = per_model[m].get("accuracy_vs_crossings", {})
            if curve:
                xs = sorted(curve.keys())
                ys = [curve[k] for k in xs]
                ax.plot(xs, ys, marker="o", label=m)
                plotted = True
        if plotted:
            ax.legend()
        else:
            ax.text(0.5, 0.5, "No crossing metadata available", ha="center", va="center")
        ax.set_ylim(0, 1.05)
        ax.set_xlabel("Non-Connected Pipe Crossings (Jumps)")
        ax.set_ylabel("Primary Score")
        ax.set_title("Accuracy vs. Pipe Crossings")
        ax.grid(True, linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(out, dpi=150)
        plt.close(fig)
        return out

    def _fig4_multimodal_vs_blind(
        self, models: list[str], per_model: dict[str, Any], output_dir: Path
    ) -> Path:
        plt = _get_plt()
        out = output_dir / "fig4_multimodal_vs_blind.png"
        fig, ax = plt.subplots(figsize=(8, 4.5))
        if models:
            x = list(range(len(models)))
            width = 0.35
            mm_vals = [per_model[m].get("overall_acc") or 0.0 for m in models]
            bl_vals = [per_model[m].get("blind_acc") or 0.0 for m in models]
            ax.bar([xi - width / 2 for xi in x], mm_vals, width=width, label="Multimodal")
            ax.bar([xi + width / 2 for xi in x], bl_vals, width=width, label="Text-Only Blind")
            ax.set_xticks(x)
            ax.set_xticklabels(models, rotation=15, ha="right")
            ax.legend()
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Primary Score")
        ax.set_title("Multimodal vs. Text-Only Blind Baseline")
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        fig.tight_layout()
        fig.savefig(out, dpi=150)
        plt.close(fig)
        return out
