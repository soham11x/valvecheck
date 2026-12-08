"""HTTP server, JSON API, and background pipeline runner for the ValveCheck Web UI."""
from __future__ import annotations

import json
import mimetypes
import os
import shutil
import signal
import sys
import threading
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from valvecheck.paths import resolve_manifest_asset
from valvecheck.report.metrics import MetricsAggregator
from valvecheck.schemas import DatasetManifest, EvalResult, PairRole

STATIC_DIR = Path(__file__).resolve().parent / "static"
_SERVER_BOOT_ID = uuid.uuid4().hex[:8]
_SERVER_STARTED_MONO = time.monotonic()


def _server_meta() -> dict[str, Any]:
    return {
        "server_boot_id": _SERVER_BOOT_ID,
        "fly_machine_id": os.environ.get("FLY_MACHINE_ID") or None,
        "uptime_s": round(time.monotonic() - _SERVER_STARTED_MONO, 1),
    }


def _log_stderr(msg: str) -> None:
    try:
        sys.stderr.write(f"[valvecheck] {msg}\n")
        sys.stderr.flush()
    except OSError:
        pass

_DEFAULT_BASE_URLS: dict[str, str | None] = {
    "gemini": None,
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "openai_compatible": None,
    "local": "http://localhost:8080/v1",
}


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
    """Loads dataset manifests, diagram metadata, and evaluation results for the Web UI."""

    def __init__(
        self,
        diagrams_dir: Path,
        results_dir: Path,
        database_path: Path | None = None,
    ) -> None:
        self.diagrams_dir = Path(diagrams_dir)
        self.results_dir = Path(results_dir)
        self.database_path = (
            Path(database_path)
            if database_path is not None
            else self.diagrams_dir.parent / "database.sqlite"
        )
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
            d_manifest_path = resolve_manifest_asset(d.manifest_path, mp.parent, diagram_id=d.diagram_id)
            d_graph_path = resolve_manifest_asset(d.graph_path, mp.parent, diagram_id=d.diagram_id)
            d_png_path = resolve_manifest_asset(d.png_path, mp.parent, diagram_id=d.diagram_id)
            d_svg_path = resolve_manifest_asset(d.svg_path, mp.parent, diagram_id=d.diagram_id)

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
        for t in ds.tasks:
            img_p = resolve_manifest_asset(t.image_path, mp.parent, diagram_id=t.diagram_id)
            td = t.model_dump(mode="json")
            td["image_url"] = _safe_rel_url(img_p, self.diagrams_dir, "diagrams")
            tasks_payload.append(td)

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

    def delete_run(self, run_name: str) -> bool:
        """Delete a dataset run folder and its matching results folder safely."""
        mp = self._resolve_manifest_map().get(run_name)
        if mp is None:
            return False
        run_dir = mp.parent.resolve()
        diagrams_root = self.diagrams_dir.resolve()
        try:
            run_dir.relative_to(diagrams_root)
        except ValueError:
            return False
        if run_dir == diagrams_root:
            return False
        if run_dir.is_dir():
            shutil.rmtree(run_dir)
        rdir = self._results_dir_for_run(run_name).resolve()
        results_root = self.results_dir.resolve()
        try:
            rdir.relative_to(results_root)
            if rdir.is_dir() and rdir != results_root:
                shutil.rmtree(rdir)
        except ValueError:
            pass
        return True


class JobManager:
    """Thread-safe background job runner for Generate, Validate, and Evaluate."""

    def __init__(
        self,
        store: ViewerDataStore,
        provider_factory: Any = None,
    ) -> None:
        self.store = store
        self._provider_factory = provider_factory
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._conds: dict[str, threading.Condition] = {}
        self._seqs: dict[str, int] = {}
        self._cancel_events: dict[str, threading.Event] = {}

    def _create_job(self, kind: str, meta: dict[str, Any]) -> str:
        job_id = uuid.uuid4().hex[:10]
        job = {
            "job_id": job_id,
            "kind": kind,
            "status": "running",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "finished_at": None,
            "meta": meta,
            "progress": {"current": 0, "total": 0, "message": "Starting...", "thinking_chars": 0},
            "events": [],
            "result": None,
            "error": None,
            "error_info": None,
            **_server_meta(),
        }
        with self._lock:
            self._prune_finished_jobs_locked(max_finished=50)
            self._jobs[job_id] = job
            self._conds[job_id] = threading.Condition(self._lock)
            self._seqs[job_id] = 0
            self._cancel_events[job_id] = threading.Event()
        return job_id

    def _prune_finished_jobs_locked(self, max_finished: int = 50) -> None:
        finished = [
            (jid, j["created_at"])
            for jid, j in self._jobs.items()
            if j.get("status") != "running"
        ]
        if len(finished) <= max_finished:
            return
        finished.sort(key=lambda item: item[1])
        for jid, _ in finished[: len(finished) - max_finished]:
            self._jobs.pop(jid, None)
            self._conds.pop(jid, None)
            self._seqs.pop(jid, None)
            self._cancel_events.pop(jid, None)

    def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            ev = self._cancel_events.get(job_id)
            if job is None:
                return None
            if job["status"] == "running" and ev is not None:
                ev.set()
                job["progress"]["message"] = "Stopping evaluation..."
                job["events"].append(
                    {
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "type": "warn",
                        "message": "Stop requested — halting evaluation...",
                    }
                )
                self._seqs[job_id] = self._seqs.get(job_id, 0) + 1
                cond = self._conds.get(job_id)
                if cond is not None:
                    cond.notify_all()
            return json.loads(json.dumps(job))

    def _push_event(
        self,
        job_id: str,
        message: str,
        *,
        current: int | None = None,
        total: int | None = None,
        thinking_chars: int | None = None,
        event_type: str = "info",
        append_event: bool = True,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            prog = job["progress"]
            if current is not None:
                prog["current"] = current
            if total is not None:
                prog["total"] = total
            if thinking_chars is not None:
                prog["thinking_chars"] = thinking_chars
            if message:
                prog["message"] = message
                if append_event:
                    job["events"].append(
                        {
                            "ts": datetime.now(timezone.utc).isoformat(),
                            "type": event_type,
                            "message": message,
                        }
                    )
                    if len(job["events"]) > 80:
                        job["events"] = job["events"][-80:]
            self._seqs[job_id] = self._seqs.get(job_id, 0) + 1
            cond = self._conds.get(job_id)
            if cond is not None:
                cond.notify_all()

    def _finish_job(
        self,
        job_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        error_info: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            job["status"] = status
            job["finished_at"] = datetime.now(timezone.utc).isoformat()
            job["result"] = result
            job["error"] = error
            job["error_info"] = error_info
            if status == "completed":
                total = job["progress"].get("total") or 1
                job["progress"]["current"] = total
                job["progress"]["message"] = "Completed"
            elif error_info and error_info.get("title"):
                job["progress"]["message"] = f"{error_info['title']}: {error_info.get('message', '')}".strip()
            elif error:
                job["progress"]["message"] = error
            self._seqs[job_id] = self._seqs.get(job_id, 0) + 1
            cond = self._conds.get(job_id)
            if cond is not None:
                cond.notify_all()
        _log_stderr(f"job {job_id} finished status={status}" + (f" error={error_info.get('code')}" if error_info else ""))

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            return json.loads(json.dumps(job))

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            ordered = sorted(
                self._jobs.values(),
                key=lambda j: j["created_at"],
                reverse=True,
            )[:20]
            return json.loads(json.dumps(ordered))

    def wait_for_update(self, job_id: str, last_seq: int, timeout: float = 15.0) -> tuple[dict[str, Any] | None, int]:
        with self._lock:
            job = self._jobs.get(job_id)
            cond = self._conds.get(job_id)
            if job is None or cond is None:
                return None, last_seq
            seq = self._seqs.get(job_id, 0)
            if seq == last_seq and job["status"] == "running":
                cond.wait(timeout=timeout)
                seq = self._seqs.get(job_id, 0)
            return json.loads(json.dumps(job)), seq

    def start_generate(self, seed: int, tier: str) -> dict[str, Any]:
        from valvecheck.generator.pipeline import dataset_run_dir, generate_dataset, resolve_tiers

        tier_label, tier_list = resolve_tiers(tier)
        run_name = dataset_run_dir(self.store.diagrams_dir, tier_label, seed).name
        job_id = self._create_job("generate", {"seed": seed, "tier": tier_label, "run_name": run_name})

        def _worker() -> None:
            t0 = time.perf_counter()
            done = 0
            total = len(tier_list)
            self._push_event(job_id, f"Generating {run_name} ({total} tier{'s' if total > 1 else ''})...", current=0, total=total)

            def _cb(ev: dict[str, Any]) -> None:
                nonlocal done
                st = ev.get("stage")
                if st == "diagram_start":
                    self._push_event(
                        job_id,
                        f"Building {ev.get('tier')} diagram (seed {ev.get('seed')})...",
                        current=done,
                        total=total,
                    )
                elif st == "diagram_done":
                    done += 1
                    self._push_event(
                        job_id,
                        f"Generated {ev.get('tier')} ({ev.get('family')}) — {ev.get('equipment')} eq, {ev.get('crossings')} crossings",
                        current=done,
                        total=total,
                        event_type="success",
                    )

            try:
                self.store.diagrams_dir.mkdir(parents=True, exist_ok=True)
                ds = generate_dataset(
                    tiers=tier_list,
                    seed=seed,
                    diagrams_per_tier=1,
                    output_dir=self.store.diagrams_dir,
                    allow_overwrite=True,
                    progress_callback=_cb,
                )
                elapsed = round(time.perf_counter() - t0, 2)
                self._finish_job(
                    job_id,
                    status="completed",
                    result={
                        "run_name": run_name,
                        "seed": seed,
                        "tier": tier_label,
                        "total_diagrams": ds.total_diagrams,
                        "total_tasks": ds.total_tasks,
                        "elapsed_s": elapsed,
                    },
                )
            except Exception as exc:
                self._finish_job(job_id, status="failed", error=f"{type(exc).__name__}: {exc}")

        threading.Thread(target=_worker, daemon=True).start()
        return self.get_job(job_id) or {"job_id": job_id}

    def start_validate(self, run_name: str) -> dict[str, Any]:
        mp = self.store._resolve_manifest_map().get(run_name)
        if mp is None:
            raise ValueError(f"Run not found: {run_name}")
        job_id = self._create_job("validate", {"run_name": run_name})

        def _worker() -> None:
            t0 = time.perf_counter()
            done = 0
            raw = _read_json(mp) or {}
            total = len(raw.get("diagrams", [])) or 1
            self._push_event(job_id, f"Auditing {total} bundle(s) in {run_name}...", current=0, total=total)

            def _cb(ev: dict[str, Any]) -> None:
                nonlocal done
                if ev.get("stage") == "bundle_done":
                    done += 1
                    ok = bool(ev.get("passed"))
                    self._push_event(
                        job_id,
                        f"{'PASS' if ok else 'FAIL'} {ev.get('diagram_id')}",
                        current=done,
                        total=total,
                        event_type="success" if ok else "error",
                    )

            try:
                from valvecheck.validation import SVGAuditor

                report = SVGAuditor().run_audit(mp, progress_callback=_cb)
                elapsed = round(time.perf_counter() - t0, 2)
                self._finish_job(
                    job_id,
                    status="completed",
                    result={
                        "run_name": run_name,
                        "total_checked": report.total_checked,
                        "passed": report.passed,
                        "failed": report.failed,
                        "issues": [i.model_dump(mode="json") for i in report.issues],
                        "elapsed_s": elapsed,
                    },
                )
            except Exception as exc:
                self._finish_job(job_id, status="failed", error=f"{type(exc).__name__}: {exc}")

        threading.Thread(target=_worker, daemon=True).start()
        return self.get_job(job_id) or {"job_id": job_id}

    def start_evaluate(
        self,
        *,
        run_name: str,
        models: list[dict[str, Any]] | None = None,
        provider: str | None = None,
        model_id: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        include_blind_baseline: bool = True,
        max_calls: int | None = None,
        rpm: int = 14,
        temperature: float = 0.0,
        max_output_tokens: int = 32768,
        retry: bool = True,
    ) -> dict[str, Any]:
        mp = self.store._resolve_manifest_map().get(run_name)
        if mp is None:
            raise ValueError(f"Run not found: {run_name}")

        raw_models: list[dict[str, Any]] = []
        if models is not None:
            raw_models = list(models)
        elif provider and model_id:
            raw_models = [
                {
                    "provider": provider,
                    "model_id": model_id,
                    "api_key": api_key,
                    "base_url": base_url,
                }
            ]
        if not raw_models:
            raise ValueError("At least one model must be selected for evaluation")

        model_cfgs: list[dict[str, Any]] = []
        model_ids: list[str] = []
        for idx_m, m in enumerate(raw_models, start=1):
            prov = str(m.get("provider", "")).strip().lower()
            if prov not in _DEFAULT_BASE_URLS:
                raise ValueError(f"Model #{idx_m}: unsupported provider '{m.get('provider')}'")
            mid = str(m.get("model_id", "")).strip()
            if not mid:
                raise ValueError(f"Model #{idx_m}: model_id is required")
            resolved_base_url = str(m.get("base_url") or "").strip() or _DEFAULT_BASE_URLS[prov]
            if prov in ("openrouter", "openai", "openai_compatible") and not resolved_base_url:
                raise ValueError(f"Model '{mid}': base_url is required for provider '{prov}'")
            if resolved_base_url:
                parsed_url = urllib.parse.urlsplit(resolved_base_url)
                if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                    raise ValueError(
                        f"Model '{mid}': invalid base_url '{resolved_base_url}' (must start with http:// or https://)"
                    )
            raw_key = m.get("api_key")
            cleaned_key = raw_key.strip() if isinstance(raw_key, str) else ""
            if prov != "local" and not cleaned_key:
                raise ValueError(f"Model '{mid}': api_key is required for provider '{prov}'")
            cfg: dict[str, Any] = {
                "enabled": True,
                "provider": prov,
                "model_id": mid,
                "base_url": resolved_base_url,
                "api_key_env": None,
            }
            if cleaned_key:
                # Held strictly in-memory for this job; never persisted to disk or DB.
                cfg["api_key"] = cleaned_key
            model_cfgs.append(cfg)
            model_ids.append(mid)

        job_id = self._create_job(
            "evaluate",
            {
                "run_name": run_name,
                "models": model_ids,
                "include_blind_baseline": include_blind_baseline,
                "rpm": rpm,
                "temperature": temperature,
                "max_output_tokens": max_output_tokens,
            },
        )
        _log_stderr(
            f"job {job_id} start evaluate run={run_name} models={model_ids} "
            f"boot={_SERVER_BOOT_ID} machine={os.environ.get('FLY_MACHINE_ID')}"
        )

        def _worker() -> None:
            t0 = time.perf_counter()
            run_results_dir = self.store._results_dir_for_run(run_name)
            eval_jsonl = run_results_dir / "eval_results.jsonl"
            thinking_chars = 0
            last_reasoning_push = 0.0

            def _cb(ev: dict[str, Any]) -> None:
                nonlocal thinking_chars, last_reasoning_push
                st = ev.get("stage")
                if st == "plan_ready":
                    self._push_event(
                        job_id,
                        f"Planned {ev['total_planned']} evaluations across {len(model_ids)} model(s) "
                        f"({ev['cached']} cached, {ev['uncached']} live)",
                        current=0,
                        total=max(int(ev["total_planned"]), 1),
                    )
                elif st == "item_start":
                    thinking_chars = 0
                    last_reasoning_push = 0.0
                    self._push_event(
                        job_id,
                        f"[{ev['idx']}/{ev['total']}] {ev['model_id']} · {ev['task_id']} ({ev['mode']})...",
                        current=int(ev["idx"]) - 1,
                        total=int(ev["total"]),
                        thinking_chars=0,
                        append_event=False,
                    )
                elif st == "item_reasoning":
                    thinking_chars += len(str(ev.get("chunk", "")))
                    now_mono = time.monotonic()
                    if now_mono - last_reasoning_push >= 0.25:
                        last_reasoning_push = now_mono
                        self._push_event(job_id, "", thinking_chars=thinking_chars)
                elif st == "item_done":
                    elapsed_s = float(ev.get("latency_ms", 0)) / 1000.0
                    src = "CACHED" if ev.get("source") == "cached" else f"{elapsed_s:.2f}s"
                    score = f"{ev['primary_score']:.2f}" if ev.get("parse_success") else "JSON_ERR"
                    self._push_event(
                        job_id,
                        f"[{ev['idx']}/{ev['total']}] {ev['model_id']} · {ev['task_id']} ({ev['mode']}) · {src} · score={score}",
                        current=int(ev["idx"]),
                        total=int(ev["total"]),
                        thinking_chars=0,
                        event_type="success" if ev.get("primary_score", 0) >= 1.0 else "info",
                    )
                elif st == "item_retry":
                    self._push_event(
                        job_id,
                        f"[{ev['idx']}/{ev['total']}] Retry {ev['attempt']}/{ev['max_retries']} in {ev['delay']:.0f}s · {ev['model_id']} · {ev['task_id']} — {ev.get('error')}",
                        current=int(ev["idx"]) - 1,
                        total=int(ev["total"]),
                        thinking_chars=0,
                        event_type="warn",
                    )
                elif st == "eval_aborted":
                    self._push_event(
                        job_id,
                        f"[{ev['idx']}/{ev['total']}] STOPPED · {ev.get('title')}: {ev.get('message')}",
                        current=int(ev["idx"]) - 1,
                        total=int(ev["total"]),
                        thinking_chars=0,
                        event_type="error",
                    )

            from valvecheck.eval import (
                EvalRunner,
                EvaluationAbortedError,
                ResponseCache,
                classify_provider_error,
            )
            from valvecheck.report import ReportGenerator

            try:
                runner = EvalRunner(
                    cache=ResponseCache(self.store.database_path),
                    rpm=max(0, int(rpm)),
                    provider_factory=self._provider_factory,
                )
                results = runner.run(
                    manifest_path=mp,
                    output_jsonl=eval_jsonl,
                    models=model_cfgs,
                    include_blind_baseline=include_blind_baseline,
                    max_calls=max_calls,
                    temperature=float(temperature),
                    max_output_tokens=int(max_output_tokens),
                    retry=retry,
                    progress_callback=_cb,
                    cancel_event=self._cancel_events.get(job_id),
                )

                ReportGenerator().generate(
                    results_jsonl=eval_jsonl,
                    output_dir=run_results_dir,
                    manifest_path=mp,
                )
                elapsed = round(time.perf_counter() - t0, 2)
                summary = getattr(runner, "last_run_summary", {})
                self._finish_job(
                    job_id,
                    status="completed",
                    result={
                        "run_name": run_name,
                        "models": model_ids,
                        "completed": len(results),
                        "skipped": summary.get("skipped", 0),
                        "total_planned": summary.get("total_planned", len(results)),
                        "elapsed_s": elapsed,
                    },
                )
            except EvaluationAbortedError as abort_exc:
                self._finish_job(
                    job_id,
                    status="failed",
                    error=str(abort_exc),
                    error_info=abort_exc.to_dict(),
                )
            except Exception as exc:
                err_info = classify_provider_error(exc, provider="", model_id=", ".join(model_ids))
                self._finish_job(
                    job_id,
                    status="failed",
                    error=f"{type(exc).__name__}: {exc}",
                    error_info=err_info,
                )

        threading.Thread(target=_worker, daemon=True).start()
        return self.get_job(job_id) or {"job_id": job_id}


def dispatch_request(
    store: ViewerDataStore,
    raw_path: str,
    static_dir: Path = STATIC_DIR,
    jobs: JobManager | None = None,
) -> tuple[int, str, bytes]:
    """Pure HTTP GET router returning (status_code, content_type, body_bytes)."""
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
    if path == "/api/health":
        return _json_resp({"status": "ok", **_server_meta()})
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
    if path == "/api/jobs" and jobs is not None:
        return _json_resp({"jobs": jobs.list_jobs()})
    if path.startswith("/api/jobs/") and jobs is not None:
        job_id = path[len("/api/jobs/"):].strip("/")
        job = jobs.get_job(job_id)
        if job is None:
            meta = _server_meta()
            _log_stderr(f"job {job_id} 404 boot={meta['server_boot_id']} machine={meta['fly_machine_id']} uptime={meta['uptime_s']}s")
            return _json_resp({"error": f"Job not found: {job_id}", **meta}, status=HTTPStatus.NOT_FOUND)
        return _json_resp(job)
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


def dispatch_post_request(
    store: ViewerDataStore,
    jobs: JobManager,
    raw_path: str,
    body_bytes: bytes,
) -> tuple[int, str, bytes]:
    """Pure HTTP POST router for pipeline jobs."""
    parsed = urllib.parse.urlsplit(raw_path)
    path = urllib.parse.unquote(parsed.path)

    def _json_resp(payload: Any, status: int = HTTPStatus.OK) -> tuple[int, str, bytes]:
        return int(status), "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

    try:
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _json_resp({"error": f"Invalid JSON body: {exc}"}, status=HTTPStatus.BAD_REQUEST)
    if not isinstance(payload, dict):
        return _json_resp({"error": "Request body must be a JSON object"}, status=HTTPStatus.BAD_REQUEST)

    try:
        if path == "/api/runs/delete":
            run_name = str(payload.get("run_name", "")).strip()
            if not run_name:
                return _json_resp({"error": "run_name is required"}, status=HTTPStatus.BAD_REQUEST)
            if not store.delete_run(run_name):
                return _json_resp({"error": f"Run not found: {run_name}"}, status=HTTPStatus.NOT_FOUND)
            return _json_resp({"deleted": run_name}, status=HTTPStatus.OK)

        if path == "/api/jobs/generate":
            raw_seed = payload.get("seed", 42)
            if isinstance(raw_seed, bool):
                raise ValueError("seed must be an integer")
            seed = int(raw_seed)
            tier = str(payload.get("tier", "easy"))
            job = jobs.start_generate(seed=seed, tier=tier)
            return _json_resp(job, status=HTTPStatus.ACCEPTED)

        if path == "/api/jobs/validate":
            run_name = str(payload.get("run_name", "")).strip()
            if not run_name:
                return _json_resp({"error": "run_name is required"}, status=HTTPStatus.BAD_REQUEST)
            job = jobs.start_validate(run_name=run_name)
            return _json_resp(job, status=HTTPStatus.ACCEPTED)

        if path.startswith("/api/jobs/") and path.endswith("/cancel"):
            job_id = path[len("/api/jobs/"):-len("/cancel")].strip("/")
            job = jobs.cancel_job(job_id)
            if job is None:
                return _json_resp({"error": f"Job not found: {job_id}"}, status=HTTPStatus.NOT_FOUND)
            return _json_resp(job, status=HTTPStatus.OK)

        if path == "/api/jobs/evaluate":
            run_name = str(payload.get("run_name", "")).strip()
            raw_models = payload.get("models")
            if raw_models is not None and not isinstance(raw_models, list):
                return _json_resp({"error": "models must be a list"}, status=HTTPStatus.BAD_REQUEST)
            include_blind = bool(payload.get("include_blind_baseline", True))
            raw_max = payload.get("max_calls")
            max_calls = int(raw_max) if raw_max not in (None, "") else None
            if max_calls is not None and max_calls < 0:
                raise ValueError("max_calls must be >= 0")
            rpm = int(payload.get("rpm", 14))
            if rpm < 0:
                raise ValueError("rpm must be >= 0")
            temperature = float(payload.get("temperature", 0.0))
            if not (0.0 <= temperature <= 2.0):
                raise ValueError("temperature must be between 0.0 and 2.0")
            max_output_tokens = int(payload.get("max_output_tokens", 32768))
            if max_output_tokens < 1:
                raise ValueError("max_output_tokens must be >= 1")
            retry = bool(payload.get("retry", True))
            job = jobs.start_evaluate(
                run_name=run_name,
                models=raw_models,
                provider=str(payload.get("provider", "")).strip() or None,
                model_id=str(payload.get("model_id", "")).strip() or None,
                api_key=str(payload["api_key"]) if payload.get("api_key") else None,
                base_url=str(payload["base_url"]) if payload.get("base_url") else None,
                include_blind_baseline=include_blind,
                max_calls=max_calls,
                rpm=rpm,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                retry=retry,
            )
            return _json_resp(job, status=HTTPStatus.ACCEPTED)
    except (ValueError, TypeError) as exc:
        return _json_resp({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    return _json_resp({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)


def _make_handler(
    store: ViewerDataStore,
    static_dir: Path,
    jobs: JobManager,
) -> type[BaseHTTPRequestHandler]:
    class ViewerHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 30.0

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_bytes(self, status: int, content_type: str, body: bytes, *, head_only: bool = False) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def do_HEAD(self) -> None:  # noqa: N802
            status, content_type, body = dispatch_request(
                store, self.path, static_dir=static_dir, jobs=jobs
            )
            self._send_bytes(status, content_type, body, head_only=True)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            path = urllib.parse.unquote(parsed.path)
            if path.startswith("/api/jobs/") and path.endswith("/stream"):
                job_id = path[len("/api/jobs/"):-len("/stream")].strip("/")
                self._serve_sse(job_id)
                return
            status, content_type, body = dispatch_request(
                store, self.path, static_dir=static_dir, jobs=jobs
            )
            self._send_bytes(status, content_type, body)

        def do_POST(self) -> None:  # noqa: N802
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if length < 0:
                body = json.dumps({"error": "Invalid Content-Length"}).encode("utf-8")
                self._send_bytes(HTTPStatus.BAD_REQUEST, "application/json; charset=utf-8", body)
                return
            if length > 1_048_576:
                body = json.dumps({"error": "Payload too large"}).encode("utf-8")
                self._send_bytes(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "application/json; charset=utf-8", body
                )
                return
            raw_body = self.rfile.read(length) if length > 0 else b""
            status, content_type, body = dispatch_post_request(store, jobs, self.path, raw_body)
            self._send_bytes(status, content_type, body)

        def _serve_sse(self, job_id: str) -> None:
            job = jobs.get_job(job_id)
            if job is None:
                body = json.dumps({"error": f"Job not found: {job_id}"}).encode("utf-8")
                self.send_response(HTTPStatus.NOT_FOUND)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Transfer-Encoding", "chunked")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            def _write_chunk(data: bytes) -> None:
                self.wfile.write(f"{len(data):x}\r\n".encode("ascii") + data + b"\r\n")
                self.wfile.flush()

            last_seq = -1
            started = time.monotonic()
            try:
                while True:
                    # Close cleanly before Fly/reverse-proxy 60s streaming cutoffs; client seamlessly resumes via polling.
                    if time.monotonic() - started >= 45.0:
                        break
                    prev_seq = last_seq
                    snap, last_seq = jobs.wait_for_update(job_id, last_seq, timeout=5.0)
                    if snap is None:
                        break
                    if last_seq == prev_seq and snap["status"] == "running":
                        _write_chunk(b": keepalive\n\n")
                        continue
                    _write_chunk(f"data: {json.dumps(snap)}\n\n".encode("utf-8"))
                    if snap["status"] != "running":
                        break
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

    return ViewerHandler


class _ViewerHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    request_queue_size = 64
    daemon_threads = True


def create_viewer_server(
    diagrams_dir: Path,
    results_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    static_dir: Path = STATIC_DIR,
    database_path: Path | None = None,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer bound to host:port with full pipeline + viewer APIs."""
    store = ViewerDataStore(
        diagrams_dir=diagrams_dir,
        results_dir=results_dir,
        database_path=database_path,
    )
    jobs = JobManager(store=store)
    handler = _make_handler(store, static_dir=static_dir, jobs=jobs)
    return _ViewerHTTPServer((host, port), handler)


def serve_viewer(
    diagrams_dir: Path,
    results_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    database_path: Path | None = None,
) -> None:
    """Run the ValveCheck web UI server until interrupted."""
    server = create_viewer_server(
        diagrams_dir=diagrams_dir,
        results_dir=results_dir,
        host=host,
        port=port,
        database_path=database_path,
    )
    meta = _server_meta()
    _log_stderr(
        f"server listening on {host}:{port} boot={meta['server_boot_id']} "
        f"machine={meta['fly_machine_id']} pid={os.getpid()}"
    )
    if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
        def _on_sigterm(_signum: int, _frame: Any) -> None:
            _log_stderr("received SIGTERM — shutting down")
            threading.Thread(target=server.shutdown, daemon=True).start()

        signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        server.serve_forever()
    finally:
        server.server_close()
