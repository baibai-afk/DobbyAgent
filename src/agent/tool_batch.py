from __future__ import annotations

from agent.approval import PARALLEL_SAFE_TOOLS, is_ask_user, requires_approval
from agent.config import get_settings

__all__ = ["PARALLEL_SAFE_TOOLS", "collect_parallel_batch"]


def collect_parallel_batch(
    tool_calls: list[dict],
    start_index: int,
    *,
    trusted_tools: set[str] | frozenset[str] | None = None,
) -> tuple[list[dict], int]:
    settings = get_settings()
    batch: list[dict] = []
    index = start_index
    while index < len(tool_calls):
        call = tool_calls[index]
        name = call["name"]
        if is_ask_user(name):
            break
        if requires_approval(
            name,
            require_approval=settings.require_tool_approval,
            arguments=call["arguments"],
            trusted_tools=trusted_tools,
        ):
            break
        if name not in PARALLEL_SAFE_TOOLS:
            break
        batch.append(call)
        index += 1
    if not batch and start_index < len(tool_calls):
        return [tool_calls[start_index]], start_index + 1
    return batch, index
