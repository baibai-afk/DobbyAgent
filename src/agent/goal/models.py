from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class GoalState(str, Enum):
    Active = "Active"
    Paused = "Paused"
    Blocked = "Blocked"
    BudgetLimited = "BudgetLimited"
    UsageLimited = "UsageLimited"
    Complete = "Complete"


@dataclass
class SessionGoal:
    session_id: str
    description: str
    state: GoalState = GoalState.Active
    token_baseline: int = 0
    token_budget: int = 128_000
    tokens_used: int = 0
    resume_count: int = 0
    max_auto_resumes: int = 15
    blocker_fingerprint: str | None = None
    blocker_streak: int = 0
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None
    progress_message: str | None = None
    complete_requested: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "description": self.description,
            "state": self.state.value,
            "token_baseline": self.token_baseline,
            "token_budget": self.token_budget,
            "tokens_used": self.tokens_used,
            "resume_count": self.resume_count,
            "max_auto_resumes": self.max_auto_resumes,
            "blocker_fingerprint": self.blocker_fingerprint,
            "blocker_streak": self.blocker_streak,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "progress_message": self.progress_message,
            "complete_requested": self.complete_requested,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionGoal:
        state = data.get("state", GoalState.Active)
        if isinstance(state, str):
            state = GoalState(state)
        return cls(
            session_id=str(data["session_id"]),
            description=str(data["description"]),
            state=state,
            token_baseline=int(data.get("token_baseline", 0)),
            token_budget=int(data.get("token_budget", 128_000)),
            tokens_used=int(data.get("tokens_used", 0)),
            resume_count=int(data.get("resume_count", 0)),
            max_auto_resumes=int(data.get("max_auto_resumes", 15)),
            blocker_fingerprint=data.get("blocker_fingerprint"),
            blocker_streak=int(data.get("blocker_streak", 0)),
            created_at=float(data.get("created_at", time.time())),
            completed_at=data.get("completed_at"),
            progress_message=data.get("progress_message"),
            complete_requested=bool(data.get("complete_requested", False)),
        )

    @property
    def budget_remaining(self) -> int:
        return max(0, self.token_budget - self.tokens_used)

    @property
    def budget_pct(self) -> int:
        if self.token_budget <= 0:
            return 100
        return min(100, int(self.tokens_used * 100 / self.token_budget))
