from __future__ import annotations

from agent.approval import PARALLEL_SAFE_TOOLS, is_ask_user, requires_approval
from agent.config import get_settings

__all__ = ["PARALLEL_SAFE_TOOLS", "PARALLEL_FILE_TOOLS", "collect_parallel_batch"]

# File-mutating tools that may run in parallel **only when they touch different
# files** and need no approval (e.g. when file-edit auto-allow is enabled).
PARALLEL_FILE_TOOLS = frozenset({"write_file", "edit_file", "revert_file"})


def _batch_path(arguments: object) -> str:
    if not isinstance(arguments, dict):
        return ""
    raw = arguments.get("path")
    return str(raw or "").replace("\\", "/").strip()


def collect_parallel_batch(
    tool_calls: list[dict],
    start_index: int,
    *,
    trusted_tools: set[str] | frozenset[str] | None = None,
    trust_non_whitelist_commands: bool = False,
    memory: object | None = None,
) -> tuple[list[dict], int]:
    """Group consecutive tool calls that can safely run together.

    Two shapes are supported:

    * a run of read-only tools (existing behaviour), or
    * a run of file writes that touch *distinct* paths and need no approval.

    Reads and writes are never mixed in one batch (that would allow reading a file
    while it is being rewritten), and the same path is never batched twice.
    """
    settings = get_settings()
    batch: list[dict] = []
    index = start_index
    mode: str | None = None
    written_paths: set[str] = set()

    while index < len(tool_calls):
        call = tool_calls[index]
        name = call["name"]
        arguments = call.get("arguments")
        if is_ask_user(name):
            break
        if requires_approval(
            name,
            require_approval=settings.require_tool_approval,
            arguments=arguments,
            trusted_tools=trusted_tools,
            trust_non_whitelist_commands=trust_non_whitelist_commands,
            memory=memory,
        ):
            break
        if name in PARALLEL_SAFE_TOOLS:
            kind = "read"
        elif name in PARALLEL_FILE_TOOLS:
            kind = "write"
        else:
            break
        if mode is None:
            mode = kind
        elif mode != kind:
            break
        if kind == "write":
            path = _batch_path(arguments)
            if not path or path in written_paths:
                break
            written_paths.add(path)
        batch.append(call)
        index += 1

    if not batch and start_index < len(tool_calls):
        return [tool_calls[start_index]], start_index + 1
    return batch, index
