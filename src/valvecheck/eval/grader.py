"""Deterministic JSON parser, scorer, and 6-tier error classifier."""
from __future__ import annotations

import json
import re
from typing import Any

from valvecheck.schemas import (
    EditType,
    ErrorCategory,
    EvalResult,
    TaskRecord,
    TaskType,
)

_BOOL_KEY_BY_TASK: dict[TaskType, str] = {
    TaskType.FLOW_REACHABILITY: "reachable",
    TaskType.DIRECTED_PATH_AUDIT: "path_valid",
}

_SET_KEY_BY_TASK: dict[TaskType, str] = {
    TaskType.ISOLATION_VALVE_ID: "critical_valves",
    TaskType.VALVE_FAULT_IMPACT: "reachable_vessels",
    TaskType.SIGNAL_VS_FLUID_DISCRIMINATION: "pipe_connected_tags",
}

_SIGNAL_TAG_PREFIXES = ("LT-", "FT-", "TT-", "PT-", "FIC-", "TIC-", "PIC-")


def _normalize_tag_set(tags: list[str]) -> set[str]:
    return {t.strip().upper() for t in tags if isinstance(t, str) and t.strip()}


def _coerce_bool(val: Any) -> tuple[bool | None, bool]:
    """Convert native booleans and common string/numeric boolean representations to bool."""
    if isinstance(val, bool):
        return val, True
    if isinstance(val, str):
        norm = val.strip().lower()
        if norm in ("true", "yes", "1"):
            return True, True
        if norm in ("false", "no", "0"):
            return False, True
        return None, False
    if isinstance(val, (int, float)):
        if val == 1:
            return True, True
        if val == 0:
            return False, True
    return None, False


def _strip_markdown_fences(raw: str) -> str:
    text = raw.strip()
    fence_match = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


class DeterministicGrader:
    """Grades VLM JSON predictions deterministically without LLM-as-a-judge."""

    def parse_json(self, raw_response: str) -> tuple[dict[str, Any] | None, bool]:
        if not raw_response or not isinstance(raw_response, str):
            return None, False

        for candidate in (raw_response.strip(), _strip_markdown_fences(raw_response)):
            try:
                parsed = json.loads(candidate)
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(parsed, dict):
                return parsed, True
        return None, False

    def normalize_prediction(
        self, task: TaskRecord, parsed_json: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """Return a copy of parsed_json with expected field types coerced (e.g. 'false' -> False)."""
        if parsed_json is None or not isinstance(parsed_json, dict):
            return parsed_json

        normalized = dict(parsed_json)
        if task.task_type in _BOOL_KEY_BY_TASK:
            key = _BOOL_KEY_BY_TASK[task.task_type]
            if key in normalized:
                coerced, ok = _coerce_bool(normalized[key])
                if ok and coerced is not None:
                    normalized[key] = coerced
        elif task.task_type in _SET_KEY_BY_TASK:
            key = _SET_KEY_BY_TASK[task.task_type]
            val = normalized.get(key)
            if isinstance(val, list) and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in val):
                normalized[key] = [str(x) for x in val]
        return normalized

    def has_valid_schema(
        self, task: TaskRecord, parsed_json: dict[str, Any] | None
    ) -> bool:
        if parsed_json is None or not isinstance(parsed_json, dict):
            return False

        if task.task_type in _BOOL_KEY_BY_TASK:
            key = _BOOL_KEY_BY_TASK[task.task_type]
            if key not in parsed_json:
                return False
            _, ok = _coerce_bool(parsed_json[key])
            return ok

        if task.task_type in _SET_KEY_BY_TASK:
            key = _SET_KEY_BY_TASK[task.task_type]
            val = parsed_json.get(key)
            return isinstance(val, list) and all(
                isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in val
            )

        return False

    def score_prediction(
        self, task: TaskRecord, parsed_json: dict[str, Any] | None
    ) -> tuple[float, float | None]:
        normalized = self.normalize_prediction(task, parsed_json)
        if task.task_type in _BOOL_KEY_BY_TASK:
            key = _BOOL_KEY_BY_TASK[task.task_type]
            if not self.has_valid_schema(task, normalized):
                return 0.0, None
            assert normalized is not None
            match = bool(normalized[key]) == bool(task.ground_truth[key])
            return (1.0 if match else 0.0), None

        if task.task_type in _SET_KEY_BY_TASK:
            key = _SET_KEY_BY_TASK[task.task_type]
            if not self.has_valid_schema(task, normalized):
                return 0.0, 0.0
            assert normalized is not None
            pred_set = _normalize_tag_set(normalized[key])
            truth_set = _normalize_tag_set(task.ground_truth[key])
            exact = 1.0 if pred_set == truth_set else 0.0

            if not pred_set and not truth_set:
                return 1.0, exact
            if not pred_set or not truth_set:
                return 0.0, exact
            tp = len(pred_set & truth_set)
            if tp == 0:
                return 0.0, exact
            precision = tp / len(pred_set)
            recall = tp / len(truth_set)
            f1 = (2.0 * precision * recall) / (precision + recall)
            return round(f1, 6), exact

        raise ValueError(f"Unsupported task type: {task.task_type}")

    def classify_error(
        self,
        result: EvalResult,
        task: TaskRecord,
        paired_result: EvalResult | None = None,
    ) -> ErrorCategory | None:
        if result.primary_score >= 1.0:
            return None

        # 1. JSON_PARSE_ERROR
        if not result.parse_success or not self.has_valid_schema(task, result.parsed_json):
            return ErrorCategory.JSON_PARSE_ERROR

        # 2 & 3. Counterfactual blindness (identical prediction on both base and edit)
        if task.pair_id is not None and paired_result is not None:
            norm_self = self.normalize_prediction(task, result.parsed_json)
            norm_pair = self.normalize_prediction(task, paired_result.parsed_json)
            if paired_result.parse_success and norm_self == norm_pair:
                if task.edit_type == EditType.VALVE_STATE_FLIP:
                    return ErrorCategory.VISUAL_BLINDNESS_VALVE
                if task.edit_type == EditType.CROSSING_TYPE_SWAP:
                    return ErrorCategory.VISUAL_BLINDNESS_CROSSING

        # 4. VISUAL_BLINDNESS_DIRECTION
        if task.task_type == TaskType.DIRECTED_PATH_AUDIT:
            return ErrorCategory.VISUAL_BLINDNESS_DIRECTION

        # 5. SIGNAL_FLUID_CONFUSION
        if task.task_type == TaskType.SIGNAL_VS_FLUID_DISCRIMINATION:
            return ErrorCategory.SIGNAL_FLUID_CONFUSION
        if task.task_type in _SET_KEY_BY_TASK and result.parsed_json is not None:
            key = _SET_KEY_BY_TASK[task.task_type]
            pred_set = _normalize_tag_set(result.parsed_json.get(key, []))
            signal_tags = _normalize_tag_set(
                task.solver_evidence.get("signal_connected_tags", [])
            )
            if (pred_set & signal_tags) or any(
                tag.startswith(_SIGNAL_TAG_PREFIXES) for tag in pred_set
            ):
                return ErrorCategory.SIGNAL_FLUID_CONFUSION

        # 6. MULTI_HOP_REASONING_ERROR
        return ErrorCategory.MULTI_HOP_REASONING_ERROR
