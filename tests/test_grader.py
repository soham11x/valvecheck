"""Unit and integration tests for ResponseCache, DeterministicGrader, and EvalRunner."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from valvecheck.eval import DeterministicGrader, EvalRunner, ResponseCache, VLMProvider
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
    cache = ResponseCache(tmp_path / "cache.sqlite")
    k1 = cache.make_key("gemini-2.5-flash", "t1", "multimodal", "prompt", image_hash="abc")
    k2 = cache.make_key("gemini-2.5-flash", "t1", "text_only", "prompt", image_hash="abc")
    assert k1 != k2
    assert cache.get(k1) is None

    payload = {"raw_response": '{"reachable": true}', "latency_ms": 42}
    cache.set(k1, payload)
    assert cache.get(k1) == payload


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
    manifest_path = ds_dir / "diagram_42" / "manifest.json"
    out_jsonl = tmp_path / "eval_results.jsonl"
    cache = ResponseCache(tmp_path / "cache.sqlite")
    stub = _StubProvider("stub-model", predicted_reachable=bool(base_task.ground_truth["reachable"]))

    runner = EvalRunner(
        cache=cache,
        rpm=0,
        provider_factory=lambda _prov, _mid: stub,
        sleep_fn=lambda _s: None,
    )
    models = [{"provider": "gemini", "model_id": "stub-model"}]

    # 1. Dry-run reports 3 multimodal + 2 blind = 5 uncached calls
    dry_res = runner.run(
        manifest_path=manifest_path,
        output_jsonl=out_jsonl,
        models=models,
        blind_baseline_count=2,
        dry_run=True,
    )
    assert dry_res == []
    assert runner.last_dry_run_summary["uncached_api_calls"] == 5
    assert len(stub.calls) == 0

    # 2. First run with max_calls=3 executes 3 live calls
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
    manifest_path = ds_dir / "diagram_42" / "manifest.json"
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

    # 2. retry=True retries up to 4 times on any error, then skips if still failing
    flaky_fail = _FlakyProvider("stub-model", fail_times=100)
    events_retry: list[dict[str, Any]] = []
    runner_retry = EvalRunner(
        cache=ResponseCache(tmp_path / "cache_r.sqlite"),
        rpm=0,
        provider_factory=lambda _p, _m: flaky_fail,
        sleep_fn=lambda _s: None,
    )
    res_retry = runner_retry.run(
        manifest_path=manifest_path,
        output_jsonl=tmp_path / "eval_r.jsonl",
        models=models,
        include_blind_baseline=False,
        max_calls=1,
        retry=True,
        progress_callback=events_retry.append,
    )
    assert res_retry == []
    assert flaky_fail.attempts == 15  # 3 tasks * (1 initial + 4 retries)
    assert sum(1 for e in events_retry if e["stage"] == "item_retry") == 12
    assert sum(1 for e in events_retry if e["stage"] == "item_skipped") == 3
    assert runner_retry.last_run_summary["skipped"] == 3

    # 3. retry=False skips immediately on first error without retrying
    flaky_noretry = _FlakyProvider("stub-model", fail_times=100)
    events_noretry: list[dict[str, Any]] = []
    runner_nr = EvalRunner(
        cache=ResponseCache(tmp_path / "cache_nr.sqlite"),
        rpm=0,
        provider_factory=lambda _p, _m: flaky_noretry,
        sleep_fn=lambda _s: None,
    )
    res_nr = runner_nr.run(
        manifest_path=manifest_path,
        output_jsonl=tmp_path / "eval_nr.jsonl",
        models=models,
        include_blind_baseline=False,
        max_calls=1,
        retry=False,
        progress_callback=events_noretry.append,
    )
    assert res_nr == []
    assert flaky_noretry.attempts == 3
    assert sum(1 for e in events_noretry if e["stage"] == "item_retry") == 0
    assert sum(1 for e in events_noretry if e["stage"] == "item_skipped") == 3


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
        ["evaluate", "--dataset", str(ds_dir), "--dry-run"],
    )
    assert res.exit_code == 0, res.output
    expected_total = (m1.total_tasks + m2.total_tasks) * 2  # multimodal + text_only
    assert f"planned={expected_total}" in res.output
