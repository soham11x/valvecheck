"""Unit and integration tests for ResponseCache, DeterministicGrader, and EvalRunner."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from valvecheck.eval import (
    DeterministicGrader,
    EvalRunner,
    EvaluationAbortedError,
    ResponseCache,
    VLMProvider,
    classify_provider_error,
)
from valvecheck.generator import generate_dataset
from valvecheck.schemas import (
    DifficultyTier,
    EditType,
    ErrorCategory,
    EvalResult,
    PairRole,
    TaskRecord,
    TaskType,
)


def _sample_task(
    task_id: str = "t1",
    task_type: TaskType = TaskType.FLOW_REACHABILITY,
    ground_truth: dict[str, Any] | None = None,
    pair_id: str | None = None,
    pair_role: PairRole = PairRole.STANDALONE,
    edit_type: EditType | None = None,
    solver_evidence: dict[str, Any] | None = None,
) -> TaskRecord:
    return TaskRecord(
        task_id=task_id,
        diagram_id="d1",
        seed=42,
        pair_id=pair_id,
        pair_role=pair_role,
        edit_type=edit_type,
        difficulty_tier=DifficultyTier.EASY,
        task_type=task_type,
        image_path="d1.png",
        svg_path="d1.svg",
        graph_path="d1.graph.json",
        manifest_path="d1.manifest.json",
        question="Q",
        expected_schema={"reachable": "boolean"},
        ground_truth=ground_truth or {"reachable": True},
        solver_evidence=solver_evidence or {},
    )


def test_response_cache_roundtrip(tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "database.sqlite"
    cache = ResponseCache(db_path)
    k1 = cache.make_key("gemini-2.5-flash", "t1", "multimodal", "prompt", image_hash="abc")
    k2 = cache.make_key("gemini-2.5-flash", "t1", "text_only", "prompt", image_hash="abc")
    assert k1 != k2
    assert cache.get(k1) is None

    payload = {"raw_response": '{"reachable": true}', "latency_ms": 42}
    cache.set(k1, payload)
    assert cache.get(k1) == payload

    with sqlite3.connect(db_path) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "cache" in tables
    assert "request_logs" in tables
    assert "responses" not in tables


def test_grader_parse_score_and_error_precedence() -> None:
    grader = DeterministicGrader()

    # Fence-wrapped JSON and malformed JSON
    parsed, ok = grader.parse_json('```json\n{"reachable": true}\n```')
    assert ok is True and parsed == {"reachable": True}
    assert grader.parse_json("not json") == (None, False)

    # Set F1 scoring (including both-empty = 1.0)
    t_iso = _sample_task(
        task_type=TaskType.ISOLATION_VALVE_ID,
        ground_truth={"critical_valves": ["V-101", "V-102"]},
    )
    f1, exact = grader.score_prediction(t_iso, {"critical_valves": ["v-101", "V-103"]})
    assert abs(f1 - 0.5) < 1e-6
    assert exact == 0.0

    t_empty = _sample_task(
        task_type=TaskType.ISOLATION_VALVE_ID,
        ground_truth={"critical_valves": []},
    )
    assert grader.score_prediction(t_empty, {"critical_valves": []}) == (1.0, 1.0)

    # Paired VISUAL_BLINDNESS_VALVE precedence
    t_base = _sample_task(
        task_id="p__base",
        pair_id="p",
        pair_role=PairRole.BASE,
        edit_type=EditType.VALVE_STATE_FLIP,
        ground_truth={"reachable": True},
    )
    t_edit = _sample_task(
        task_id="p__edit",
        pair_id="p",
        pair_role=PairRole.EDIT,
        edit_type=EditType.VALVE_STATE_FLIP,
        ground_truth={"reachable": False},
    )
    now = datetime.now(timezone.utc)
    r_base = EvalResult(
        task_id="p__base",
        pair_id="p",
        pair_role=PairRole.BASE,
        edit_type=EditType.VALVE_STATE_FLIP,
        difficulty_tier=DifficultyTier.EASY,
        task_type=TaskType.FLOW_REACHABILITY,
        model_id="m",
        prompt_mode="multimodal",
        raw_response='{"reachable": true}',
        parsed_json={"reachable": True},
        parse_success=True,
        primary_score=1.0,
        latency_ms=10,
        timestamp_utc=now,
    )
    r_edit = EvalResult(
        task_id="p__edit",
        pair_id="p",
        pair_role=PairRole.EDIT,
        edit_type=EditType.VALVE_STATE_FLIP,
        difficulty_tier=DifficultyTier.EASY,
        task_type=TaskType.FLOW_REACHABILITY,
        model_id="m",
        prompt_mode="multimodal",
        raw_response='{"reachable": true}',
        parsed_json={"reachable": True},
        parse_success=True,
        primary_score=0.0,
        latency_ms=10,
        timestamp_utc=now,
    )
    assert grader.classify_error(r_base, t_base, paired_result=r_edit) is None
    assert (
        grader.classify_error(r_edit, t_edit, paired_result=r_base)
        == ErrorCategory.VISUAL_BLINDNESS_VALVE
    )

    # SIGNAL_FLUID_CONFUSION when sensor tag appears in set prediction
    r_sig = EvalResult(
        task_id="iso1",
        difficulty_tier=DifficultyTier.EASY,
        task_type=TaskType.ISOLATION_VALVE_ID,
        model_id="m",
        prompt_mode="multimodal",
        raw_response='{"critical_valves": ["FT-101"]}',
        parsed_json={"critical_valves": ["FT-101"]},
        parse_success=True,
        primary_score=0.0,
        secondary_score=0.0,
        latency_ms=10,
        timestamp_utc=now,
    )
    assert grader.classify_error(r_sig, t_iso) == ErrorCategory.SIGNAL_FLUID_CONFUSION


class _StubProvider(VLMProvider):
    def __init__(self, model_id: str, predicted_reachable: bool = True) -> None:
        super().__init__(model_id)
        self.predicted_reachable = predicted_reachable
        self.calls: list[tuple[str, Path | None]] = []

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
    ) -> dict[str, Any]:
        self.calls.append((user_prompt, image_path))
        # Always predict the base reachability value to trigger VISUAL_BLINDNESS_VALVE on edit
        val = "true" if self.predicted_reachable else "false"
        return {
            "raw_response": f'{{"reachable": {val}}}',
            "latency_ms": 15,
            "input_tokens": 100,
            "output_tokens": 12,
        }


def test_eval_runner_caching_max_calls_blind_and_paired_classification(tmp_path: Path) -> None:
    ds_dir = tmp_path / "dataset"
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    base_task = next(t for t in ds_manifest.tasks if t.pair_role == PairRole.BASE)
    manifest_path = ds_dir / "pid_easy_42" / "manifest.json"
    out_jsonl = tmp_path / "eval_results.jsonl"
    cache = ResponseCache(tmp_path / "database.sqlite")
    stub = _StubProvider("stub-model", predicted_reachable=bool(base_task.ground_truth["reachable"]))

    runner = EvalRunner(
        cache=cache,
        rpm=0,
        provider_factory=lambda _prov, _mid: stub,
        sleep_fn=lambda _s: None,
    )
    models = [{"provider": "gemini", "model_id": "stub-model"}]

    # 1. First run with max_calls=3 executes 3 live calls
    res1 = runner.run(
        manifest_path=manifest_path,
        output_jsonl=out_jsonl,
        models=models,
        blind_baseline_count=2,
        max_calls=3,
    )
    assert len(res1) == 3
    assert len(stub.calls) == 3

    # 3. Second run with max_calls=2 finishes remaining 2 blind calls and reuses 3 cached calls
    res2 = runner.run(
        manifest_path=manifest_path,
        output_jsonl=out_jsonl,
        models=models,
        blind_baseline_count=2,
        max_calls=2,
    )
    assert len(res2) == 5
    assert len(stub.calls) == 5  # 3 + 2 total live calls

    # Verify JSONL written and counterfactual blindness classified
    lines = out_jsonl.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 5
    parsed_rows = [json.loads(line) for line in lines]
    edit_rows = [r for r in parsed_rows if r["pair_role"] == "edit" and r["prompt_mode"] == "multimodal"]
    assert len(edit_rows) == 1
    assert edit_rows[0]["error_category"] == ErrorCategory.VISUAL_BLINDNESS_VALVE.value


class _FlakyProvider(_StubProvider):
    def __init__(self, model_id: str, fail_times: int) -> None:
        super().__init__(model_id)
        self.fail_times = fail_times
        self.attempts = 0

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 256,
    ) -> dict[str, Any]:
        self.attempts += 1
        if self.attempts <= self.fail_times:
            raise RuntimeError(f"synthetic error #{self.attempts}")
        return super().generate(system_prompt, user_prompt, image_path, temperature, max_output_tokens)


def test_eval_runner_include_blind_baseline_false_and_retry_skip(tmp_path: Path) -> None:
    ds_dir = tmp_path / "dataset"
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    manifest_path = ds_dir / "pid_easy_42" / "manifest.json"
    models = [{"provider": "gemini", "model_id": "stub-model"}]

    # 1. include_blind_baseline=False skips text_only completely
    stub_no_blind = _StubProvider("stub-model")
    runner_nb = EvalRunner(
        cache=ResponseCache(tmp_path / "cache_nb.sqlite"),
        rpm=0,
        provider_factory=lambda _p, _m: stub_no_blind,
        sleep_fn=lambda _s: None,
    )
    res_nb = runner_nb.run(
        manifest_path=manifest_path,
        output_jsonl=tmp_path / "eval_nb.jsonl",
        models=models,
        include_blind_baseline=False,
    )
    assert len(res_nb) == ds_manifest.total_tasks
    assert all(r.prompt_mode == "multimodal" for r in res_nb)

    # 2. retry=True retries transient errors up to 4 times on the failing task, then ABORTS whole run
    import pytest

    flaky_fail = _FlakyProvider("stub-model", fail_times=100)
    events_retry: list[dict[str, Any]] = []
    runner_retry = EvalRunner(
        cache=ResponseCache(tmp_path / "cache_r.sqlite"),
        rpm=0,
        provider_factory=lambda _p, _m: flaky_fail,
        sleep_fn=lambda _s: None,
    )
    eval_r_path = tmp_path / "eval_r.jsonl"
    with pytest.raises(EvaluationAbortedError) as exc_info_r:
        runner_retry.run(
            manifest_path=manifest_path,
            output_jsonl=eval_r_path,
            models=models,
            include_blind_baseline=False,
            max_calls=1,
            retry=True,
            progress_callback=events_retry.append,
        )
    assert exc_info_r.value.code == "RETRIES_EXHAUSTED"
    assert flaky_fail.attempts == 5  # 1 initial + 4 retries on task #1, then stopped!
    assert sum(1 for e in events_retry if e["stage"] == "item_retry") == 4
    assert sum(1 for e in events_retry if e["stage"] == "eval_aborted") == 1
    assert not eval_r_path.exists()
    assert runner_retry.last_run_summary["aborted"] is True

    # 3. retry=False stops immediately on first error without retrying
    # and preserves any existing non-empty eval_results.jsonl
    existing_eval = tmp_path / "eval_nr.jsonl"
    existing_eval.write_text('{"keep": true}\n', encoding="utf-8")
    flaky_noretry = _FlakyProvider("stub-model", fail_times=100)
    events_noretry: list[dict[str, Any]] = []
    runner_nr = EvalRunner(
        cache=ResponseCache(tmp_path / "cache_nr.sqlite"),
        rpm=0,
        provider_factory=lambda _p, _m: flaky_noretry,
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(EvaluationAbortedError) as exc_info_nr:
        runner_nr.run(
            manifest_path=manifest_path,
            output_jsonl=existing_eval,
            models=models,
            include_blind_baseline=False,
            max_calls=1,
            retry=False,
            progress_callback=events_noretry.append,
        )
    assert exc_info_nr.value.code == "PROVIDER_ERROR"
    assert existing_eval.read_text(encoding="utf-8") == '{"keep": true}\n'
    assert flaky_noretry.attempts == 1  # Stopped immediately on task #1!
    assert sum(1 for e in events_noretry if e["stage"] == "item_retry") == 0
    assert sum(1 for e in events_noretry if e["stage"] == "eval_aborted") == 1


def test_eval_runner_fast_fails_on_bad_key_model_or_base_url(tmp_path: Path) -> None:
    import pytest

    ds_dir = tmp_path / "dataset"
    generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    manifest_path = ds_dir / "pid_easy_42" / "manifest.json"

    class _FatalProvider(VLMProvider):
        def __init__(self, model_id: str, exc: Exception) -> None:
            super().__init__(model_id)
            self._exc = exc
            self.attempts = 0

        def generate(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
            self.attempts += 1
            raise self._exc

    cases = [
        ("AUTH_ERROR", RuntimeError("400 INVALID_ARGUMENT: API key not valid. API_KEY_INVALID")),
        ("AUTH_ERROR", RuntimeError("Error code: 401 - User not found.")),
        ("MODEL_NOT_FOUND", RuntimeError("404 NOT_FOUND: models/gemini-1.0-pro is not found for API version v1beta")),
        (
            "MODEL_NOT_FOUND",
            RuntimeError(
                "404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.5-flash is no longer available to new users.', 'status': 'NOT_FOUND'}}"
            ),
        ),
        ("MODEL_NOT_FOUND", RuntimeError("Error code: 404 - No endpoints found for fake/deprecated-model.")),
        ("BASE_URL_ERROR", ConnectionError("Connection refused (getaddrinfo failed)")),
        ("BILLING_OR_QUOTA_ERROR", RuntimeError("Error code: 402 - Insufficient credits")),
    ]

    for idx, (expected_code, err_obj) in enumerate(cases):
        prov = _FatalProvider("bad-model", err_obj)
        runner = EvalRunner(
            cache=ResponseCache(tmp_path / f"cache_fatal_{idx}.sqlite"),
            rpm=0,
            provider_factory=lambda _p, _m, _prov=prov: _prov,
            sleep_fn=lambda _s: None,
        )
        out_jsonl = tmp_path / f"out_fatal_{idx}.jsonl"
        with pytest.raises(EvaluationAbortedError) as exc_info:
            runner.run(
                manifest_path=manifest_path,
                output_jsonl=out_jsonl,
                models=[{"provider": "gemini", "model_id": "bad-model"}],
                include_blind_baseline=False,
                retry=True,
            )
        assert exc_info.value.code == expected_code
        assert prov.attempts == 1  # Fatal error -> 0 retries, immediate stop!
        assert not out_jsonl.exists()

    # Malformed base_url fails upfront before any API calls
    runner_url = EvalRunner(
        cache=ResponseCache(tmp_path / "cache_bad_url.sqlite"),
        rpm=0,
        provider_factory=lambda _p, _m: _StubProvider("m"),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(EvaluationAbortedError) as exc_url:
        runner_url.run(
            manifest_path=manifest_path,
            output_jsonl=tmp_path / "out_bad_url.jsonl",
            models=[{"provider": "openai_compatible", "model_id": "m", "base_url": "not-a-valid-url"}],
            include_blind_baseline=False,
        )
    assert exc_url.value.code == "BASE_URL_ERROR"

    # Transient 429 is classified as retryable
    assert classify_provider_error(RuntimeError("Error code: 429 - Rate limit exceeded"))["retryable"] is True


def test_eval_cli_evaluates_all_seed_manifests_in_directory(tmp_path: Path) -> None:
    from typer.testing import CliRunner
    from valvecheck.cli import app

    ds_dir = tmp_path / "dataset"
    m1 = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    m2 = generate_dataset(
        tiers=["easy"],
        seed=43,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    runner = CliRunner()
    res = runner.invoke(
        app,
        [
            "evaluate",
            "--dataset",
            str(ds_dir),
            "--output",
            str(tmp_path / "results"),
            "--max-calls",
            "0",
        ],
    )
    assert res.exit_code == 0, res.output
    assert f"total tasks: {m1.total_tasks * 2}" in res.output
    assert (tmp_path / "results" / "pid_easy_42_results" / "diagnostic_report.md").is_file()
    assert (tmp_path / "results" / "pid_easy_43_results" / "diagnostic_report.md").is_file()


def test_eval_runner_filters_enabled_models_and_reads_yaml_env_url(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from valvecheck.eval.providers import OpenAICompatibleProvider, create_provider

    ds_dir = tmp_path / "dataset"
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    manifest_path = ds_dir / "pid_easy_42" / "manifest.json"
    stub = _StubProvider("active-model")
    seen_models: list[str] = []

    def _factory(prov: str, mid: str) -> Any:
        seen_models.append(f"{prov}:{mid}")
        return stub

    runner = EvalRunner(
        cache=ResponseCache(tmp_path / "cache.sqlite"),
        rpm=0,
        provider_factory=_factory,
        sleep_fn=lambda _s: None,
    )
    models = [
        {"enabled": False, "provider": "gemini", "model_id": "disabled-model"},
        {"enabled": True, "provider": "local", "model_id": "active-model"},
    ]
    res = runner.run(
        manifest_path=manifest_path,
        output_jsonl=tmp_path / "eval.jsonl",
        models=models,
        include_blind_baseline=False,
    )
    assert len(res) == ds_manifest.total_tasks
    assert seen_models == ["local:active-model"]

    monkeypatch.setenv("CUSTOM_TEST_KEY", "secret-123")
    prov = create_provider(
        "openai",
        "gpt-4o",
        base_url="https://api.openai.com/v1",
        env_var="CUSTOM_TEST_KEY",
    )
    assert isinstance(prov, OpenAICompatibleProvider)


def test_grader_coerces_string_booleans_and_classifies_counterfactuals() -> None:
    grader = DeterministicGrader()
    t_false = _sample_task(
        task_id="p__base",
        pair_id="p",
        pair_role=PairRole.BASE,
        edit_type=EditType.VALVE_STATE_FLIP,
        ground_truth={"reachable": False},
    )
    t_true = _sample_task(
        task_id="p__edit",
        pair_id="p",
        pair_role=PairRole.EDIT,
        edit_type=EditType.VALVE_STATE_FLIP,
        ground_truth={"reachable": True},
    )

    assert grader.has_valid_schema(t_false, {"reachable": "false"}) is True
    assert grader.has_valid_schema(t_true, {"reachable": "TRUE"}) is True
    assert grader.has_valid_schema(t_true, {"reachable": 1}) is True
    assert grader.has_valid_schema(t_true, {"reachable": "maybe"}) is False

    assert grader.score_prediction(t_false, {"reachable": "false"}) == (1.0, None)
    assert grader.score_prediction(t_true, {"reachable": "false"}) == (0.0, None)
    assert grader.normalize_prediction(t_false, {"reachable": "false"}) == {"reachable": False}

    now = datetime.now(timezone.utc)
    r_base = EvalResult(
        task_id="p__base",
        pair_id="p",
        pair_role=PairRole.BASE,
        edit_type=EditType.VALVE_STATE_FLIP,
        difficulty_tier=DifficultyTier.EASY,
        task_type=TaskType.FLOW_REACHABILITY,
        model_id="m",
        prompt_mode="multimodal",
        raw_response='{"reachable": "false"}',
        parsed_json={"reachable": False},
        parse_success=True,
        primary_score=1.0,
        latency_ms=10,
        timestamp_utc=now,
    )
    r_edit = EvalResult(
        task_id="p__edit",
        pair_id="p",
        pair_role=PairRole.EDIT,
        edit_type=EditType.VALVE_STATE_FLIP,
        difficulty_tier=DifficultyTier.EASY,
        task_type=TaskType.FLOW_REACHABILITY,
        model_id="m",
        prompt_mode="multimodal",
        raw_response='{"reachable": "false"}',
        parsed_json={"reachable": False},
        parse_success=True,
        primary_score=0.0,
        latency_ms=10,
        timestamp_utc=now,
    )
    assert (
        grader.classify_error(r_edit, t_true, paired_result=r_base)
        == ErrorCategory.VISUAL_BLINDNESS_VALVE
    )


class _StreamingReasoningProvider(VLMProvider):
    supports_reasoning_stream: bool = True

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        image_path: Path | None = None,
        temperature: float = 0.0,
        max_output_tokens: int = 32768,
        on_reasoning_chunk: Any = None,
    ) -> dict[str, Any]:
        chunks = ["Step 1: inspect valves. ", "Step 2: trace flow."]
        for ch in chunks:
            if on_reasoning_chunk is not None:
                on_reasoning_chunk(ch)
        return {
            "raw_response": '{"reachable": "false"}',
            "reasoning": "".join(chunks),
            "finish_reason": "stop",
            "latency_ms": 2345,
            "input_tokens": 120,
            "output_tokens": 45,
            "reasoning_tokens": 30,
        }


def test_reasoning_stream_and_cache_request_logs(tmp_path: Path) -> None:
    ds_dir = tmp_path / "dataset"
    generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    manifest_path = ds_dir / "pid_easy_42" / "manifest.json"
    cache = ResponseCache(tmp_path / "database.sqlite")
    events: list[dict[str, Any]] = []

    runner = EvalRunner(
        cache=cache,
        rpm=0,
        provider_factory=lambda _p, _m: _StreamingReasoningProvider("reasoner"),
        sleep_fn=lambda _s: None,
    )
    results = runner.run(
        manifest_path=manifest_path,
        output_jsonl=tmp_path / "eval.jsonl",
        models=[{"enabled": True, "provider": "openrouter", "model_id": "reasoner"}],
        include_blind_baseline=False,
        max_calls=1,
        progress_callback=events.append,
    )
    assert len(results) == 1
    assert results[0].parsed_json == {"reachable": False}
    assert results[0].finish_reason == "stop"
    assert results[0].reasoning_tokens == 30

    # Reasoning chunks were streamed to progress_callback
    reasoning_events = [e for e in events if e["stage"] == "item_reasoning"]
    assert "".join(e["chunk"] for e in reasoning_events) == "Step 1: inspect valves. Step 2: trace flow."

    # Request log table recorded timestamped request (with image_filename only),
    # clean response JSON (without reasoning), and separated thinking_tokens
    logs = cache.get_request_logs()
    assert len(logs) == 1
    entry = logs[0]
    assert entry["timestamp_utc"]
    assert entry["source"] == "live"
    assert entry["request"]["image_filename"] is not None
    assert entry["request"]["image_filename"].endswith(".png")
    assert "system_prompt" in entry["request"]
    assert "user_prompt" in entry["request"]
    assert "reasoning" not in entry["response"]
    assert entry["response"]["finish_reason"] == "stop"
    assert entry["thinking_tokens"] == "Step 1: inspect valves. Step 2: trace flow."

    # responses table must not store thinking tokens
    cached_resp = cache.get(entry["cache_key"])
    assert cached_resp is not None
    assert "reasoning" not in cached_resp
    assert cached_resp["raw_response"] == '{"reachable": "false"}'


def test_cli_evaluate_shows_time_elapsed_in_seconds(tmp_path: Path, monkeypatch: Any) -> None:
    from typer.testing import CliRunner
    from valvecheck.cli import app
    import valvecheck.eval.runner as runner_mod

    ds_dir = tmp_path / "dataset"
    generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=ds_dir,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    manifest_path = ds_dir / "pid_easy_42" / "manifest.json"
    cfg_path = tmp_path / "bench.yaml"
    cfg_path.write_text(
        "\n".join(
            [
                "seed: 42",
                f"output_dir: {tmp_path.as_posix()}/out",
                "evaluation:",
                f"  dataset: {manifest_path.as_posix()}",
                f"  results_dir: {tmp_path.as_posix()}/out/results",
                "  rpm: 0",
                "  temperature: 0.0",
                "  max_output_tokens: 32768",
                "  include-blind-baseline: false",
                "  retry: false",
                "  max_calls: 1",
                "  models:",
                "    - enabled: true",
                "      provider: openrouter",
                "      model_id: reasoner",
                "      base_url: https://openrouter.ai/api/v1",
                "      api_key_env: OPENROUTER_API_KEY",
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        runner_mod,
        "create_provider",
        lambda *_a, **_kw: _StreamingReasoningProvider("reasoner"),
    )
    cli_runner = CliRunner()
    res = cli_runner.invoke(app, ["evaluate", "--config", str(cfg_path)])
    assert res.exit_code == 0, res.output
    assert "time elapsed 2.35s" in res.output
    assert "LIVE (" not in res.output
    assert (tmp_path / "out" / "database.sqlite").is_file()
    res_dir = tmp_path / "out" / "results" / "pid_easy_42_results"
    assert (res_dir / "eval_results.jsonl").is_file()
    assert (res_dir / "diagnostic_report.md").is_file()
    assert (res_dir / "failure_gallery.md").is_file()
    assert (res_dir / "task_gallery.md").is_file()


def test_eval_runner_skipped_count_relocated_dataset_and_auth_error(tmp_path: Path) -> None:
    import shutil

    # 1. GeminiProvider missing api_key error must classify as non-retryable AUTH_ERROR
    err_info = classify_provider_error(
        EnvironmentError("GeminiProvider requires api_key or api_key_env in config"),
        provider="gemini",
        model_id="gemini-2.5-flash",
    )
    assert err_info["code"] == "AUTH_ERROR"
    assert err_info["retryable"] is False

    # 2. Generate dataset, rewrite paths to stale Windows paths, move folder, and verify EvalRunner + skipped count
    orig_root = tmp_path / "orig"
    ds_manifest = generate_dataset(
        tiers=["easy"],
        seed=42,
        diagrams_per_tier=1,
        output_dir=orig_root,
        task_types=[TaskType.FLOW_REACHABILITY.value],
        edit_types=[EditType.VALVE_STATE_FLIP.value],
    )
    moved_dir = tmp_path / "relocated" / "pid_easy_42"
    moved_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(orig_root / "pid_easy_42"), str(moved_dir))

    manifest_path = moved_dir / "manifest.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    for t in raw["tasks"]:
        t["image_path"] = "stale_cwd\\diagrams\\pid_easy_42\\" + (
            "edit\\" if "__cf_" in t["diagram_id"] else "base\\"
        ) + f"{t['diagram_id']}.png"
    manifest_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    cache = ResponseCache(tmp_path / "reloc_cache.sqlite")
    stub = _StubProvider("stub-model")
    runner = EvalRunner(
        cache=cache,
        rpm=0,
        provider_factory=lambda _p, _m: stub,
        sleep_fn=lambda _s: None,
    )
    res = runner.run(
        manifest_path=manifest_path,
        output_jsonl=tmp_path / "reloc_eval.jsonl",
        models=[{"provider": "gemini", "model_id": "stub-model"}],
        include_blind_baseline=False,
        max_calls=1,
    )
    assert len(res) == 1
    assert runner.last_run_summary["completed"] == 1
    assert runner.last_run_summary["skipped"] == ds_manifest.total_tasks - 1
    assert len(cache.get_existing_keys(["missing_key"])) == 0
