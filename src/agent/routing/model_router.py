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
) -> str:
    settings = get_settings()
    if not settings.routing_enabled:
        return current_model

    fast = settings.routing_fast_model or settings.default_model
    heavy = settings.routing_heavy_model or settings.default_model

    if session_goal is not None and session_goal.token_budget > 0:
        usage_pct = session_goal.tokens_used * 100 // max(session_goal.token_budget, 1)
        if usage_pct >= settings.routing_budget_block_pct:
            return fast

    if last_error:
        return heavy

    if tool_calls:
        names = {call.get("name", "") for call in tool_calls}
        if names & HEAVY_TOOLS:
            return heavy

    if step <= 1:
        return fast

    return current_model if current_model in {fast, heavy} else fast
