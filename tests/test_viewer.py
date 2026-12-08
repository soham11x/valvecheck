from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from typer.testing import CliRunner

from valvecheck.cli import app
from valvecheck.generator.pipeline import generate_dataset
from valvecheck.report import ReportGenerator
from valvecheck.schemas import EvalResult, PairRole
from valvecheck.viewer import ViewerDataStore, dispatch_request


def test_viewer_store_and_http_endpoints(tmp_path: Path) -> None:
    diagrams_root = tmp_path / "diagrams"
    results_root = tmp_path / "results"

    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=diagrams_root,
    )
    run_name = "pid_easy_42"
    manifest_path = diagrams_root / run_name / "manifest.json"
    assert manifest_path.is_file()

    # Write synthetic eval results + charts for one model
    run_results_dir = results_root / f"{run_name}_results"
    run_results_dir.mkdir(parents=True, exist_ok=True)
    eval_jsonl = run_results_dir / "eval_results.jsonl"
    records: list[EvalResult] = []
    for t in ds_manifest.tasks:
        # Simulate stubborn valve blindness on counterfactual edit task
        is_edit = t.pair_role == PairRole.EDIT
        pred = (
            {"reachable": not t.ground_truth["reachable"]}
            if is_edit
            else dict(t.ground_truth)
        )
        score = 0.0 if is_edit else 1.0
        records.append(
            EvalResult(
                task_id=t.task_id,
                pair_id=t.pair_id,
                pair_role=t.pair_role,
                edit_type=t.edit_type,
                difficulty_tier=t.difficulty_tier,
                task_type=t.task_type,
                model_id="demo-vlm",
                prompt_mode="multimodal",
                raw_response=json.dumps(pred),
                parsed_json=pred,
                parse_success=True,
                primary_score=score,
                secondary_score=None,
                error_category="VISUAL_BLINDNESS_VALVE" if is_edit else None,
                latency_ms=420,
                timestamp_utc=datetime.now(timezone.utc),
            )
        )
    eval_jsonl.write_text("\n".join(r.model_dump_json() for r in records) + "\n", encoding="utf-8")
    ReportGenerator().generate(results_jsonl=eval_jsonl, output_dir=run_results_dir, manifest_path=manifest_path)

    # Verify ViewerDataStore
    store = ViewerDataStore(diagrams_dir=diagrams_root, results_dir=results_root)
    runs = store.list_runs()
    assert len(runs) == 1
    assert runs[0]["run_name"] == run_name
    assert runs[0]["has_eval"] is True
    assert runs[0]["models"] == ["demo-vlm"]

    run_data = store.load_run(run_name)
    assert run_data is not None
    assert run_data["total_diagrams"] == 2
    assert len(run_data["pairs"]) == 1
    pair = run_data["pairs"][0]
    assert pair["edit_bbox_viewbox"] is not None
    assert len(pair["viewBox"]) == 4
    assert pair["models"][0]["model_id"] == "demo-vlm"
    assert pair["models"][0]["stubborn"] is True
    assert pair["models"][0]["cfs_pass"] is False
    assert len(run_data["eval"]["charts"]) == 4

    # Verify HTTP routing via pure dispatch_request (sandbox-safe)
    status, ctype, body = dispatch_request(store, "/")
    assert status == 200
    assert "text/html" in ctype
    html = body.decode("utf-8")
    assert "ValveCheck" in html
    assert 'closedby="any"' in html
    assert 'id="delete-run-btn"' not in html
    assert 'id="guide-dialog"' in html
    assert 'id="reload-warning-dialog"' in html
    assert 'id="theme-toggle-btn"' in html
    assert 'name="color-scheme"' in html
    assert 'id="eval-error-box"' in html
    assert 'id="stop-eval-btn"' in html
    assert 'id="plan-max-tokens" type="number" min="256" step="1"' in html
    assert 'id="model-api-key" type="text"' in html

    status, ctype, _ = dispatch_request(store, "/static/styles.css")
    assert status == 200
    assert "text/css" in ctype

    status, _, _ = dispatch_request(store, "/static/app.js")
    assert status == 200

    status, _, body = dispatch_request(store, "/api/runs")
    assert status == 200
    assert json.loads(body.decode("utf-8"))["runs"][0]["run_name"] == run_name

    status, _, body = dispatch_request(store, f"/api/run/{run_name}")
    assert status == 200
    payload = json.loads(body.decode("utf-8"))
    img_url = payload["pairs"][0]["base"]["image_url"]
    chart_url = payload["eval"]["charts"][0]["url"]

    status, ctype, body = dispatch_request(store, img_url)
    assert status == 200
    assert ctype.startswith("image/png")
    assert len(body) > 100

    status, ctype, body = dispatch_request(store, chart_url)
    assert status == 200
    assert ctype.startswith("image/png")
    assert len(body) > 100

    # Path traversal must be rejected
    status, _, _ = dispatch_request(store, "/files/diagrams/../../pyproject.toml")
    assert status in (403, 404)
    status, _, _ = dispatch_request(store, "/static/../../pyproject.toml")
    assert status in (403, 404)


def test_cli_viewer_help() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["viewer", "--help"])
    assert result.exit_code == 0
    assert "--port" in result.output
    assert "--no-open" in result.output


def test_viewer_job_endpoints_generate_validate_evaluate(tmp_path: Path) -> None:
    import time
    from valvecheck.eval.providers import VLMProvider
    from valvecheck.viewer import JobManager, dispatch_post_request

    class _DemoStubProvider(VLMProvider):
        def generate(
            self,
            system_prompt: str,
            user_prompt: str,
            image_path: Path | None = None,
            temperature: float = 0.0,
            max_output_tokens: int = 32768,
        ) -> dict:
            return {
                "raw_response": '{"reachable": false, "path_valid": false, "critical_valves": [], "reachable_vessels": [], "pipe_connected_tags": []}',
                "finish_reason": "stop",
                "latency_ms": 12,
                "input_tokens": 10,
                "output_tokens": 10,
            }

    store = ViewerDataStore(
        diagrams_dir=tmp_path / "diagrams",
        results_dir=tmp_path / "results",
        database_path=tmp_path / "database.sqlite",
    )
    jobs = JobManager(store=store, provider_factory=lambda _p, _m: _DemoStubProvider("stub"))

    # Health check
    status, _, body = dispatch_request(store, "/api/health", jobs=jobs)
    assert status == 200
    assert json.loads(body.decode("utf-8"))["status"] == "ok"

    def _wait(job_id: str) -> dict:
        for _ in range(200):
            s, _, b = dispatch_request(store, f"/api/jobs/{job_id}", jobs=jobs)
            assert s == 200
            j = json.loads(b.decode("utf-8"))
            if j["status"] != "running":
                return j
            time.sleep(0.05)
        raise AssertionError(f"Job {job_id} timed out")

    # 1. Generate via POST
    status, _, body = dispatch_post_request(
        store, jobs, "/api/jobs/generate", json.dumps({"seed": 42, "tier": "easy"}).encode("utf-8")
    )
    assert status == 202
    gen_job = _wait(json.loads(body.decode("utf-8"))["job_id"])
    assert gen_job["status"] == "completed", gen_job
    assert gen_job["result"]["run_name"] == "pid_easy_42"

    # 2. Validate via POST
    status, _, body = dispatch_post_request(
        store, jobs, "/api/jobs/validate", json.dumps({"run_name": "pid_easy_42"}).encode("utf-8")
    )
    assert status == 202
    val_job = _wait(json.loads(body.decode("utf-8"))["job_id"])
    assert val_job["status"] == "completed", val_job
    assert val_job["result"]["failed"] == 0

    # 3a. Non-local provider without user api_key must be rejected (no server .env fallback)
    status, _, body = dispatch_post_request(
        store,
        jobs,
        "/api/jobs/evaluate",
        json.dumps(
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "gemini", "model_id": "stub-model-a"}],
            }
        ).encode("utf-8"),
    )
    assert status == 400
    assert "api_key is required" in json.loads(body.decode("utf-8"))["error"]

    # 3b. Evaluate 2 models sequentially via POST (auto-generates combined reports + charts)
    status, _, body = dispatch_post_request(
        store,
        jobs,
        "/api/jobs/evaluate",
        json.dumps(
            {
                "run_name": "pid_easy_42",
                "models": [
                    {"provider": "gemini", "model_id": "stub-model-a", "api_key": "user-key-a"},
                    {
                        "provider": "openrouter",
                        "model_id": "stub-model-b",
                        "api_key": "user-key-b",
                        "base_url": "https://openrouter.ai/api/v1",
                    },
                ],
                "include_blind_baseline": False,
                "rpm": 0,
                "temperature": 0.0,
                "max_output_tokens": 32768,
            }
        ).encode("utf-8"),
    )
    assert status == 202
    eval_job = _wait(json.loads(body.decode("utf-8"))["job_id"])
    assert eval_job["status"] == "completed", eval_job
    assert eval_job["result"]["models"] == ["stub-model-a", "stub-model-b"]
    assert eval_job["result"]["completed"] == 14  # 2 models * 7 tasks

    run_data = store.load_run("pid_easy_42")
    assert run_data is not None
    assert run_data["eval"]["has_results"] is True
    assert run_data["eval"]["summary"]["models"] == ["stub-model-a", "stub-model-b"]
    assert len(run_data["pairs"][0]["models"]) == 2
    assert len(run_data["eval"]["charts"]) == 4

    # 3c. Running a single model separately replaces prior results (no cross-run merge)
    status, _, body = dispatch_post_request(
        store,
        jobs,
        "/api/jobs/evaluate",
        json.dumps(
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "local", "model_id": "stub-model-c", "base_url": "http://localhost:8080/v1"}],
                "include_blind_baseline": False,
                "rpm": 0,
            }
        ).encode("utf-8"),
    )
    assert status == 202
    solo_job = _wait(json.loads(body.decode("utf-8"))["job_id"])
    assert solo_job["status"] == "completed", solo_job
    run_data_solo = store.load_run("pid_easy_42")
    assert run_data_solo is not None
    assert run_data_solo["eval"]["summary"]["models"] == ["stub-model-c"]

    # 3d. Malformed base_url is rejected immediately with HTTP 400
    status, _, body = dispatch_post_request(
        store,
        jobs,
        "/api/jobs/evaluate",
        json.dumps(
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "openai_compatible", "model_id": "m", "base_url": "bad-url"}],
                "api_key": "k",
            }
        ).encode("utf-8"),
    )
    assert status == 400
    assert "invalid base_url" in json.loads(body.decode("utf-8"))["error"].lower()

    # 3e. Fatal provider auth/model error aborts job immediately with structured error_info and writes no results
    class _AuthFailProvider(VLMProvider):
        def generate(self, *args, **kwargs):
            raise RuntimeError("Error code: 401 - Incorrect API key provided")

    fail_store = ViewerDataStore(
        diagrams_dir=tmp_path / "diagrams",
        results_dir=tmp_path / "results_fail",
        database_path=tmp_path / "database_fail.sqlite",
    )
    fail_jobs = JobManager(store=fail_store, provider_factory=lambda _p, _m: _AuthFailProvider("bad-key-model"))
    status, _, body = dispatch_post_request(
        fail_store,
        fail_jobs,
        "/api/jobs/evaluate",
        json.dumps(
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "openai", "model_id": "bad-key-model", "api_key": "wrong-key"}],
                "include_blind_baseline": False,
                "rpm": 0,
            }
        ).encode("utf-8"),
    )
    assert status == 202
    fail_job_id = json.loads(body.decode("utf-8"))["job_id"]
    for _ in range(200):
        s, _, b = dispatch_request(fail_store, f"/api/jobs/{fail_job_id}", jobs=fail_jobs)
        assert s == 200
        fj = json.loads(b.decode("utf-8"))
        if fj["status"] != "running":
            break
        time.sleep(0.05)
    assert fj["status"] == "failed"
    assert fj["error_info"]["code"] == "AUTH_ERROR"
    assert not (tmp_path / "results_fail" / "pid_easy_42_results" / "eval_results.jsonl").exists()

    # 3f. Cancelling a running evaluation stops it cleanly with USER_CANCELLED
    import threading

    first_started = threading.Event()
    release_first = threading.Event()

    class _SlowProvider(VLMProvider):
        def generate(self, *args, **kwargs):
            first_started.set()
            release_first.wait(timeout=5.0)
            return {
                "raw_response": '{"reachable": true}',
                "finish_reason": "stop",
                "latency_ms": 10,
                "input_tokens": 5,
                "output_tokens": 5,
            }

    cancel_store = ViewerDataStore(
        diagrams_dir=tmp_path / "diagrams",
        results_dir=tmp_path / "results_cancel",
        database_path=tmp_path / "database_cancel.sqlite",
    )
    cancel_jobs = JobManager(store=cancel_store, provider_factory=lambda _p, _m: _SlowProvider("slow-model"))
    status, _, body = dispatch_post_request(
        cancel_store,
        cancel_jobs,
        "/api/jobs/evaluate",
        json.dumps(
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "local", "model_id": "slow-model"}],
                "include_blind_baseline": False,
                "rpm": 0,
            }
        ).encode("utf-8"),
    )
    assert status == 202
    cancel_job_id = json.loads(body.decode("utf-8"))["job_id"]
    assert first_started.wait(timeout=3.0)
    status, _, _ = dispatch_post_request(cancel_store, cancel_jobs, f"/api/jobs/{cancel_job_id}/cancel", b"{}")
    assert status == 200
    release_first.set()
    for _ in range(200):
        s, _, b = dispatch_request(cancel_store, f"/api/jobs/{cancel_job_id}", jobs=cancel_jobs)
        assert s == 200
        cj = json.loads(b.decode("utf-8"))
        if cj["status"] != "running":
            break
        time.sleep(0.05)
    assert cj["status"] == "failed"
    assert cj["error_info"]["code"] == "USER_CANCELLED"
    assert not (tmp_path / "results_cancel" / "pid_easy_42_results" / "eval_results.jsonl").exists()

    # 4. Delete run via POST (removes both diagrams and results folders)
    status, _, body = dispatch_post_request(
        store, jobs, "/api/runs/delete", json.dumps({"run_name": "pid_easy_42"}).encode("utf-8")
    )
    assert status == 200
    assert json.loads(body.decode("utf-8"))["deleted"] == "pid_easy_42"
    assert not (tmp_path / "diagrams" / "pid_easy_42").exists()
    assert not (tmp_path / "results" / "pid_easy_42_results").exists()
    assert store.list_runs() == []


def test_viewer_relocated_manifest_and_input_validation(tmp_path: Path) -> None:
    import shutil
    from valvecheck.viewer import JobManager, dispatch_post_request

    orig = tmp_path / "orig"
    generate_dataset(tiers=["easy"], seed=42, diagrams_per_tier=1, output_dir=orig)
    diagrams_root = tmp_path / "moved_diagrams"
    diagrams_root.mkdir(parents=True, exist_ok=True)
    moved_run = diagrams_root / "pid_easy_42"
    shutil.move(str(orig / "pid_easy_42"), str(moved_run))

    # Rewrite manifest paths with stale Windows backslashes to simulate cross-OS relocation
    mp = moved_run / "manifest.json"
    raw = json.loads(mp.read_text(encoding="utf-8"))
    for d in raw["diagrams"]:
        role = "edit" if "__cf_" in d["diagram_id"] else "base"
        did = d["diagram_id"]
        d["manifest_path"] = f"outputs\\diagrams\\pid_easy_42\\{role}\\{did}.manifest.json"
        d["graph_path"] = f"outputs\\diagrams\\pid_easy_42\\{role}\\artifacts\\{did}.graph.json"
        d["png_path"] = f"outputs\\diagrams\\pid_easy_42\\{role}\\{did}.png"
        d["svg_path"] = f"outputs\\diagrams\\pid_easy_42\\{role}\\artifacts\\{did}.svg"
    for t in raw["tasks"]:
        role = "edit" if "__cf_" in t["diagram_id"] else "base"
        t["image_path"] = f"outputs\\diagrams\\pid_easy_42\\{role}\\{t['diagram_id']}.png"
    mp.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    store = ViewerDataStore(diagrams_dir=diagrams_root, results_dir=tmp_path / "results")
    run_data = store.load_run("pid_easy_42")
    assert run_data is not None
    assert all(d["png_url"] is not None for d in run_data["diagrams"])
    assert all(t["image_url"] is not None for t in run_data["tasks"])
    assert len(run_data["pairs"]) == 1
    assert run_data["pairs"][0]["edit_bbox_viewbox"] is not None

    # Invalid numeric parameters rejected with HTTP 400
    jobs = JobManager(store=store)
    for path, body_obj in [
        ("/api/jobs/generate", {"seed": True, "tier": "easy"}),
        (
            "/api/jobs/evaluate",
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "local", "model_id": "m"}],
                "rpm": -5,
            },
        ),
        (
            "/api/jobs/evaluate",
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "local", "model_id": "m"}],
                "temperature": 3.5,
            },
        ),
        (
            "/api/jobs/evaluate",
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "local", "model_id": "m"}],
                "max_output_tokens": 0,
            },
        ),
        (
            "/api/jobs/evaluate",
            {
                "run_name": "pid_easy_42",
                "models": [{"provider": "local", "model_id": "m"}],
                "max_calls": -1,
            },
        ),
    ]:
        status, _, _ = dispatch_post_request(store, jobs, path, json.dumps(body_obj).encode("utf-8"))
        assert status == 400, f"Expected 400 for {path} {body_obj}, got {status}"
