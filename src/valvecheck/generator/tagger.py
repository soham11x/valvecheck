from __future__ import annotations

from valvecheck.schemas import InlineComponent, NodeType


class TagAllocator:
    def __init__(self, start_index: int = 101) -> None:
        self.start_index = start_index
        self._counters: dict[str, int] = {}

    def allocate_node_tag(self, node_type: NodeType, sensor_prefix: str = "PT") -> str:
        raise NotImplementedError

    def allocate_component_tag(self, component: InlineComponent) -> str | None:
        raise NotImplementedError
