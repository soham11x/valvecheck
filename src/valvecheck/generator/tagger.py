"""Deterministic diagram-local ISA-style tag allocator."""
from __future__ import annotations

import random
from typing import Iterable

from valvecheck.generator.motifs import PREFIX


class TagAllocator:
    """Allocates globally unique diagram-local ISA tags using a seeded RNG stream."""

    def __init__(
        self,
        seed: int,
        tier: str,
        extra_prefixes: Iterable[str] = (),
    ) -> None:
        self.stream_name = f"{seed}/{tier}/tags"
        rng = random.Random(self.stream_name)
        all_prefixes = set(PREFIX.values()) | {p for p in extra_prefixes if p}
        self._counters: dict[str, int] = {
            p: rng.randrange(101, 700) for p in sorted(all_prefixes)
        }

    def allocate(self, node_type: str, tag_prefix: str | None = None) -> str:
        prefix = tag_prefix or PREFIX[node_type]
        if prefix not in self._counters:
            self._counters[prefix] = 101
        num = self._counters[prefix]
        self._counters[prefix] = num + 1
        return f"{prefix}-{num}"
