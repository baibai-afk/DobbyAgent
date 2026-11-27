from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.goal.models import SessionGoal


HEAVY_TOOLS = frozenset(
    {
        "write_file",
        "edit_file",
        "run_python",
        "spawn_subagent",
        "spawn_subagents",
        "collaborative_reason",
    }
)


def pick_model(
    *,
    step: int,
    tool_calls: list[dict[str, Any]] | None,
    last_error: bool,
    session_goal: SessionGoal | None,
    current_model: str,
    complexity_score: int = 0,
    force_fast: bool = False,
) -> str:
    """Choose the model for the next step.

    ``force_fast`` short-circuits everything: the session is over budget and the
    caller asked to downgrade (see ``agent.budget``).
    """
    settings = get_settings()
    if not settings.routing_enabled:
        return current_model

    # Empty means "no alternate configured" — both fall back to the session model,
    # so routing is a no-op until the user actually names a second model.
    fast = settings.routing_fast_model or settings.default_model
    heavy = settings.routing_heavy_model or settings.default_model

    if force_fast:
        return fast

    if session_goal is not None and session_goal.token_budget > 0:
        usage_pct = session_goal.tokens_used * 100 // max(session_goal.token_budget, 1)
        if usage_pct >= settings.routing_budget_block_pct:
            return fast

    if last_error:
        return heavy

    # A structurally complex task deserves the stronger model from the start.
    complex_threshold = int(getattr(settings, "task_complexity_complex_threshold", 6) or 6)
    if complexity_score >= complex_threshold:
        return heavy

    if tool_calls:
        names = {call.get("name", "") for call in tool_calls}
        if names & HEAVY_TOOLS:
            return heavy

    if step <= 1:
        return fast

    return current_model if current_model in {fast, heavy} else fast
