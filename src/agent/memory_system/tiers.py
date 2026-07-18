from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class MemoryTier(str, Enum):
    SESSION = "session"
    LONG_TERM = "longterm"


@dataclass
class MemoryRecord:
    id: str
    tier: MemoryTier
    source: str
    content: str
    score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RecallRequest:
    query: str
    session_id: str | None = None
    run_id: str | None = None
    l1_top_k: int = 6
    l2_top_k: int = 8
    max_chars: int = 800
    include_l2: bool = True


@dataclass
class RecallResult:
    l1: list[MemoryRecord] = field(default_factory=list)
    l2: list[MemoryRecord] = field(default_factory=list)

    def all_records(self) -> list[MemoryRecord]:
        return [*self.l1, *self.l2]
