from __future__ import annotations

from pathlib import Path

from valvecheck.schemas import (
    EditType,
    PairRole,
    PlantGraph,
    TaskRecord,
    TaskType,
)


class TaskBuilder:
    def build_task(
        self,
        graph: PlantGraph,
        task_type: TaskType,
        task_id: str,
        svg_path: Path,
        png_path: Path,
        pair_id: str | None = None,
        pair_role: PairRole = PairRole.STANDALONE,
        edit_type: EditType | None = None,
    ) -> TaskRecord:
        raise NotImplementedError
