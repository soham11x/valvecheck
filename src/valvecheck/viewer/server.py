"""Read-only HTTP server and JSON API for the ValveCheck demo Web UI viewer."""
from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from valvecheck.report.metrics import MetricsAggregator
from valvecheck.schemas import DatasetManifest, EvalResult, PairRole

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _safe_rel_url(path: Path, root: Path, prefix: str) -> str | None:
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError:
        return None
    parts = [urllib.parse.quote(p) for p in rel.parts]
    return f"/files/{prefix}/" + "/".join(parts)


class ViewerDataStore:
    """Loads read-only dataset manifests, diagram metadata, and evaluation results."""

    def __init__(self, diagrams_dir: Path, results_dir: Path) -> None:
        self.diagrams_dir = Path(diagrams_dir)
        self.results_dir = Path(results_dir)
        self._aggregator = MetricsAggregator()

    def _resolve_manifest_map(self) -> dict[str, Path]:
        runs: dict[str, Path] = {}
        if not self.diagrams_dir.is_dir():
            return runs
        direct = self.diagrams_dir / "manifest.json"
        if direct.is_file():
            runs[self.diagrams_dir.name] = direct
            return runs
        for mp in sorted(self.diagrams_dir.glob("pid_*/manifest.json")):
            runs[mp.parent.name] = mp
        return runs

    def _results_dir_for_run(self, run_name: str) -> Path:
        return self.results_dir / f"{run_name}_results"

    def list_runs(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for run_name, mp in self._resolve_manifest_map().items():
            raw = _read_json(mp)
            if not raw:
                continue
            rdir = self._results_dir_for_run(run_name)
            eval_jsonl = rdir / "eval_results.jsonl"
            models: list[str] = []
            eval_count = 0
            if eval_jsonl.is_file():
                model_set: set[str] = set()
                for line in eval_jsonl.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    eval_count += 1
                    if rec.get("model_id"):
                        model_set.add(str(rec["model_id"]))
                models = sorted(model_set)

            out.append(
                {
                    "run_name": run_name,
                    "seed": raw.get("seed"),
                    "total_diagrams": raw.get("total_diagrams", len(raw.get("diagrams", []))),
                    "total_tasks": raw.get("total_tasks", len(raw.get("tasks", []))),
                    "has_eval": eval_count > 0,
                    "eval_count": eval_count,
                    "models": models,
                }
            )
        return out

    def load_run(self, run_name: str) -> dict[str, Any] | None:
        manifest_map = self._resolve_manifest_map()
        mp = manifest_map.get(run_name)
        if mp is None:
            return None
        raw = _read_json(mp)
        if not raw:
            return None
        ds = DatasetManifest.model_validate(raw)

        # Load per-diagram manifests and graph viewBoxes
        diagrams_payload: list[dict[str, Any]] = []
        diagram_lookup: dict[str, dict[str, Any]] = {}
        for d in ds.diagrams:
            d_manifest_path = Path(d.manifest_path)
            if not d_manifest_path.is_file():
                d_manifest_path = mp.parent / d.manifest_path
            d_graph_path = Path(d.graph_path)
            if not d_graph_path.is_file():
                d_graph_path = mp.parent / d.graph_path
            d_png_path = Path(d.png_path)
            if not d_png_path.is_file():
                d_png_path = mp.parent / d.png_path
            d_svg_path = Path(d.svg_path)
            if not d_svg_path.is_file():
                d_svg_path = mp.parent / d.svg_path

            dm = _read_json(d_manifest_path) or {}
            gm = _read_json(d_graph_path) or {}
            cf = dm.get("counterfactual")
            entry = {
                "diagram_id": d.diagram_id,
                "tier": d.tier.value,
                "seed": d.seed,
                "family": d.family,
                "role": "edit" if cf else "base",
                "png_url": _safe_rel_url(d_png_path, self.diagrams_dir, "diagrams"),
                "svg_url": _safe_rel_url(d_svg_path, self.diagrams_dir, "diagrams"),
                "achieved_knobs": dm.get("achieved_knobs", {}),
                "valve_states": dm.get("valve_states", {}),
                "crossings_by_type": dm.get("crossings_by_type", {}),
                "visual_metrics": dm.get("visual_metrics", {}),
                "audits": dm.get("audits", {}),
                "counterfactual": cf,
                "viewBox": gm.get("viewBox", []),
            }
            diagrams_payload.append(entry)
            diagram_lookup[d.diagram_id] = entry

        # Load evaluation results if present
        rdir = self._results_dir_for_run(run_name)
        eval_jsonl = rdir / "eval_results.jsonl"
        eval_results: list[EvalResult] = []
        if eval_jsonl.is_file():
            for line in eval_jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    eval_results.append(EvalResult.model_validate_json(line))
                except Exception:
                    continue

        summary = self._aggregator.summarize(eval_results, manifest_path=mp) if eval_results else {
            "models": [],
            "per_model": {},
            "cfs_by_model": {},
        }

        charts: list[dict[str, str]] = []
        charts_dir = rdir / "charts"
        if charts_dir.is_dir():
            for cp in sorted(charts_dir.glob("*.png")):
                url = _safe_rel_url(cp, self.results_dir, "results")
                if url:
                    charts.append(
                        {
                            "name": cp.stem,
                            "filename": cp.name,
                            "url": url,
                        }
                    )

        # Serialize tasks with resolved image URLs
        tasks_payload: list[dict[str, Any]] = []
        tasks_by_id: dict[str, dict[str, Any]] = {}
        for t in ds.tasks:
            img_p = Path(t.image_path)
            if not img_p.is_file():
                img_p = mp.parent / t.image_path
            td = t.model_dump(mode="json")
            td["image_url"] = _safe_rel_url(img_p, self.diagrams_dir, "diagrams")
            tasks_payload.append(td)
            tasks_by_id[t.task_id] = td

        # Serialize eval results
        eval_payload = [r.model_dump(mode="json") for r in eval_results]

        # Build counterfactual pair records for side-by-side inspection
        pair_tasks: dict[str, dict[str, dict[str, Any]]] = {}
        for td in tasks_payload:
            pid = td.get("pair_id")
            role = td.get("pair_role")
            if pid and role in (PairRole.BASE.value, PairRole.EDIT.value):
                pair_tasks.setdefault(pid, {})[role] = td

        eval_by_pair: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
        for r in eval_payload:
            if r.get("prompt_mode") != "multimodal":
                continue
            pid = r.get("pair_id")
            role = r.get("pair_role")
            mid = r.get("model_id")
            if pid and mid and role in (PairRole.BASE.value, PairRole.EDIT.value):
                eval_by_pair.setdefault(pid, {}).setdefault(mid, {})[role] = r

        pairs_payload: list[dict[str, Any]] = []
        for pid in sorted(pair_tasks.keys()):
            pt = pair_tasks[pid]
            if "base" not in pt or "edit" not in pt:
                continue
            base_t = pt["base"]
            edit_t = pt["edit"]
            base_d = diagram_lookup.get(base_t["diagram_id"], {})
            edit_d = diagram_lookup.get(edit_t["diagram_id"], {})
            cf_meta = edit_d.get("counterfactual") or {}

            model_comparisons: list[dict[str, Any]] = []
            for mid, role_map in sorted(eval_by_pair.get(pid, {}).items()):
                br = role_map.get("base")
                er = role_map.get("edit")
                if not br and not er:
                    continue
                both_correct = bool(
                    br and er and br["primary_score"] >= 1.0 and er["primary_score"] >= 1.0
                )
                stubborn = bool(
                    br
                    and er
                    and br["parse_success"]
                    and er["parse_success"]
                    and br["parsed_json"] == er["parsed_json"]
                )
                model_comparisons.append(
                    {
                        "model_id": mid,
                        "base": br,
                        "edit": er,
                        "cfs_pass": both_correct,
                        "stubborn": stubborn,
                    }
                )

            pairs_payload.append(
                {
                    "pair_id": pid,
                    "tier": base_t["difficulty_tier"],
                    "edit_type": base_t.get("edit_type"),
                    "question": base_t["question"],
                    "description": cf_meta.get("description", ""),
                    "edit_bbox_viewbox": cf_meta.get("edit_bbox_viewbox"),
                    "viewBox": edit_d.get("viewBox") or base_d.get("viewBox") or [],
                    "base": {
                        "diagram_id": base_t["diagram_id"],
                        "task_id": base_t["task_id"],
                        "image_url": base_t.get("image_url") or base_d.get("png_url"),
                        "ground_truth": base_t["ground_truth"],
                        "reasoning_trace": base_t.get("reasoning_trace", ""),
                        "family": base_d.get("family", ""),
                    },
                    "edit": {
                        "diagram_id": edit_t["diagram_id"],
                        "task_id": edit_t["task_id"],
                        "image_url": edit_t.get("image_url") or edit_d.get("png_url"),
                        "ground_truth": edit_t["ground_truth"],
                        "reasoning_trace": edit_t.get("reasoning_trace", ""),
                        "family": edit_d.get("family", ""),
                    },
                    "models": model_comparisons,
                }
            )

        return {
            "run_name": run_name,
            "seed": ds.seed,
            "total_diagrams": ds.total_diagrams,
            "total_tasks": ds.total_tasks,
            "diagrams": diagrams_payload,
            "tasks": tasks_payload,
            "pairs": pairs_payload,
            "eval": {
                "has_results": len(eval_payload) > 0,
                "summary": summary,
                "results": eval_payload,
                "charts": charts,
            },
        }

    def resolve_file(self, prefix: str, rel_path: str) -> Path | None:
        if prefix == "diagrams":
            root = self.diagrams_dir.resolve()
        elif prefix == "results":
            root = self.results_dir.resolve()
        else:
            return None
        candidate = (root / rel_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return None
        if not candidate.is_file():
            return None
        return candidate


def dispatch_request(
    store: ViewerDataStore,
    raw_path: str,
    static_dir: Path = STATIC_DIR,
) -> tuple[int, str, bytes]:
    """Pure read-only HTTP GET router returning (status_code, content_type, body_bytes)."""
    parsed = urllib.parse.urlsplit(raw_path)
    path = urllib.parse.unquote(parsed.path)

    def _json_resp(payload: Any, status: int = HTTPStatus.OK) -> tuple[int, str, bytes]:
        return int(status), "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

    def _static_resp(rel: str) -> tuple[int, str, bytes]:
        root = static_dir.resolve()
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return _json_resp({"error": "Forbidden"}, status=HTTPStatus.FORBIDDEN)
        if not target.is_file():
            return _json_resp({"error": "Static asset not found"}, status=HTTPStatus.NOT_FOUND)
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix in (".html", ".css", ".js"):
            ctype = f"{ctype or 'text/plain'}; charset=utf-8"
        return int(HTTPStatus.OK), ctype or "application/octet-stream", target.read_bytes()

    if path == "/" or path == "/index.html":
        return _static_resp("index.html")
    if path.startswith("/static/"):
        return _static_resp(path[len("/static/"):])
    if path == "/api/runs":
        return _json_resp(
            {
                "diagrams_dir": str(store.diagrams_dir),
                "results_dir": str(store.results_dir),
                "runs": store.list_runs(),
            }
        )
    if path.startswith("/api/run/"):
        run_name = path[len("/api/run/"):].strip("/")
        data = store.load_run(run_name)
        if data is None:
            return _json_resp({"error": f"Run not found: {run_name}"}, status=HTTPStatus.NOT_FOUND)
        return _json_resp(data)
    if path.startswith("/files/"):
        rest = path[len("/files/"):]
        parts = rest.split("/", 1)
        if len(parts) != 2:
            return _json_resp({"error": "Invalid file path"}, status=HTTPStatus.BAD_REQUEST)
        prefix, rel = parts
        target = store.resolve_file(prefix, rel)
        if target is None:
            return _json_resp({"error": "File not found"}, status=HTTPStatus.NOT_FOUND)
        ctype, _ = mimetypes.guess_type(str(target))
        return int(HTTPStatus.OK), ctype or "application/octet-stream", target.read_bytes()

    return _json_resp({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def _make_handler(store: ViewerDataStore, static_dir: Path) -> type[BaseHTTPRequestHandler]:
    class ViewerHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            status, content_type, body = dispatch_request(store, self.path, static_dir=static_dir)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    return ViewerHandler


def create_viewer_server(
    diagrams_dir: Path,
    results_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    static_dir: Path = STATIC_DIR,
) -> ThreadingHTTPServer:
    """Create a read-only ThreadingHTTPServer bound to host:port."""
    store = ViewerDataStore(diagrams_dir=diagrams_dir, results_dir=results_dir)
    handler = _make_handler(store, static_dir=static_dir)
    return ThreadingHTTPServer((host, port), handler)


def serve_viewer(
    diagrams_dir: Path,
    results_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    """Run the local read-only viewer server until interrupted."""
    server = create_viewer_server(
        diagrams_dir=diagrams_dir,
        results_dir=results_dir,
        host=host,
        port=port,
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()
