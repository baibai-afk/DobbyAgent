from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SessionStats:
    total_tokens: int = 0
    total_cost: float = 0.0

    def add_usage(self, prompt_tokens: int, completion_tokens: int, cost: float) -> None:
        self.total_tokens += prompt_tokens + completion_tokens
        self.total_cost += cost
