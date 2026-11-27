"""Session-level token budget enforcement.

Goal mode already has its own budget (see ``agent.goal.integration``). This
covers the plain-chat case: the user caps how many tokens a single session may
burn, and chooses what happens when the cap is reached — warn, silently
downgrade to the cheap model, or stop the run.

Enforcement is deliberately split from *reporting*: ``session_budget_status``
is a pure read, and the loop decides what to do with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from agent.i18n.messages import Locale, agent_msg

if TYPE_CHECKING:
    from agent.memory import TaskMemory

VALID_ACTIONS = ("warn", "downgrade", "stop")


@dataclass(frozen=True)
class BudgetStatus:
    """Snapshot of session token usage against the configured cap."""

    used: int
    limit: int
    warn_pct: int
    action: str

    @property
    def pct(self) -> int:
        if self.limit <= 0:
            return 0
        return min(999, self.used * 100 // self.limit)

    @property
    def enforced(self) -> bool:
        return self.limit > 0

    @property
    def exceeded(self) -> bool:
        return self.enforced and self.used >= self.limit

    @property
    def warning(self) -> bool:
        return self.enforced and not self.exceeded and self.pct >= self.warn_pct

    @property
    def should_downgrade(self) -> bool:
        return self.exceeded and self.action == "downgrade"

    @property
    def should_stop(self) -> bool:
        return self.exceeded and self.action == "stop"


def session_budget_status(memory: TaskMemory) -> BudgetStatus:
    """Current budget state for ``memory``. Pure read — never mutates."""
    from agent.config import get_settings
    from agent.goal.integration import session_total_tokens

    settings = get_settings()
    limit = int(getattr(settings, "session_token_budget", 0) or 0)
    warn_pct = int(getattr(settings, "session_budget_warn_pct", 80) or 80)
    action = str(getattr(settings, "session_budget_action", "warn") or "warn").strip().lower()
    if action not in VALID_ACTIONS:
        action = "warn"
    return BudgetStatus(
        used=session_total_tokens(memory),
        limit=max(limit, 0),
        warn_pct=max(1, min(100, warn_pct)),
        action=action,
    )


def budget_message(status: BudgetStatus, locale: Locale | str = "en", *, kind: str) -> str:
    """Localised notice. ``kind`` is one of: warning, downgraded, stopped."""
    return agent_msg(
        f"budget_{kind}",
        locale,
        used=f"{status.used:,}",
        limit=f"{status.limit:,}",
        pct=status.pct,
    )
