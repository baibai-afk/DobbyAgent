from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from agent.approval import is_ask_user, requires_approval, PARALLEL_SAFE_TOOLS
from agent.config import get_settings
from agent.memory import TaskMemory
from agent.security.audit import (
    log_operator_denied,
    log_tool_call,
    log_tool_result,
)
from agent.security.operator import is_tool_allowed_for_operator, operator_denied_message
from agent.security.redact import redact_tool_result
from agent.tools.base import ToolRegistry, ToolResult

READONLY_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "list_skills",
    "load_skill",
}) | PARALLEL_SAFE_TOOLS
SERIAL_TOOLS = frozenset({
    "write_file",
    "edit_file",
    "run_command",
    "run_python",
    "http_request",
    "finish_task",
    "complete_plan_step",
    "ask_user",
    "list_skills",
    "load_skill",
    "create_schedule",
    "remove_schedule",
})

ApprovalCallback = Callable[[str, dict[str, Any]], bool | None]


@dataclass
class ExecutedToolCall:
    call: dict[str, Any]
    result: ToolResult
    blocked: bool = False
    deferred: bool = False
    duration_ms: int = 0


def tool_fingerprint(name: str, arguments: dict[str, Any] | str) -> str:
    import json

    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            arguments = {"raw": arguments}
    canonical = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
    return f"{name}:{canonical}"


def _execute_one(
    call: dict[str, Any],
    registry: ToolRegistry,
    memory: TaskMemory,
    *,
    approval_callback: ApprovalCallback | None = None,
) -> ExecutedToolCall:
    name = call["name"]
    arguments = call["arguments"]
    fingerprint = tool_fingerprint(name, arguments)
    settings = get_settings()

    if memory.is_tool_blocked(fingerprint):
        return ExecutedToolCall(
            call=call,
            result=ToolResult(
                success=False,
                output="Blocked: same call failed twice. Try a different approach.",
            ),
            blocked=True,
        )

    if is_ask_user(name):
        return ExecutedToolCall(
            call=call,
            result=ToolResult(success=False, output="", pending=True),
            deferred=True,
        )

    if memory.subagent_depth == 0 and not is_tool_allowed_for_operator(name, settings.operator_role):
        log_operator_denied(
            tool=name,
            session_id=memory.session_id,
            run_id=memory.trace_run_id,
        )
        return ExecutedToolCall(
            call=call,
            result=ToolResult(
                success=False,
                output=operator_denied_message(name, settings.operator_role),
            ),
            blocked=True,
        )

    log_tool_call(
        tool=name,
        arguments=arguments,
        session_id=memory.session_id,
        run_id=memory.trace_run_id,
    )

    if requires_approval(
        name,
        require_approval=settings.require_tool_approval,
        arguments=arguments,
        trusted_tools=memory.trusted_tools,
        trust_non_whitelist_commands=memory.trust_non_whitelist_commands,
        memory=memory,
    ):
        if approval_callback is not None:
            decision = approval_callback(name, arguments)
            if decision is None:
                return ExecutedToolCall(
                    call=call,
                    result=ToolResult(success=False, output="", pending=True),
                    deferred=True,
                )
            if not decision:
                log_tool_result(
                    tool=name,
                    success=False,
                    session_id=memory.session_id,
                    run_id=memory.trace_run_id,
                    blocked=True,
                )
                return ExecutedToolCall(
                    call=call,
                    result=ToolResult(success=False, output="User denied the operation."),
                )
            memory.trust_tool(name)

    result = redact_tool_result(registry.execute(name, arguments, memory=memory))
    workspace = settings.resolve_workspace()

    if not result.success and not result.pending:
        result = _diagnose_and_maybe_retry(
            name,
            arguments,
            result,
            registry=registry,
            memory=memory,
            settings=settings,
            workspace=workspace,
        )

    if result.success and name in {"write_file", "edit_file"}:
        from agent.tools.verify_project import detect_verify_command

        if detect_verify_command(workspace):
            result = ToolResult(
                success=True,
                output=(
                    f"{result.output}\n\n"
                    "Next: run verify_project to confirm tests pass after this code change."
                ),
            )
    log_tool_result(
        tool=name,
        success=result.success,
        session_id=memory.session_id,
        run_id=memory.trace_run_id,
    )
    if result.success:
        memory.clear_tool_failure(fingerprint)
    else:
        memory.record_tool_failure(fingerprint)
    _record_delivery_evidence(memory, name, arguments, result)
    return ExecutedToolCall(call=call, result=result)


def _record_delivery_evidence(
    memory: TaskMemory,
    name: str,
    arguments: dict[str, Any],
    result: ToolResult,
) -> None:
    """Track what was changed and whether it was verified (see agent.delivery)."""
    from agent.delivery import changed_path, command_of, is_verification_call

    if is_verification_call(name, arguments):
        detail = command_of(arguments) or name
        memory.record_verification(passed=result.success, detail=detail)
        return
    if not result.success:
        return
    path = changed_path(name, arguments)
    if path:
        memory.mark_file_changed(path)


def _diagnose_and_maybe_retry(
    name: str,
    arguments: dict[str, Any],
    result: ToolResult,
    *,
    registry: ToolRegistry,
    memory: TaskMemory,
    settings: Any,
    workspace: Any,
) -> ToolResult:
    """Attach a structured diagnosis, and retry once with verified alternative args."""
    from agent.tools.diagnostics import diagnose_tool_failure

    diagnosis = diagnose_tool_failure(
        name,
        arguments,
        result.output,
        workspace=workspace,
    )
    if diagnosis is None:
        return result

    retry_args = diagnosis.retry_arguments
    if retry_args is not None:
        # A rewritten call must still satisfy the approval policy on its own merits.
        blocked = requires_approval(
            name,
            require_approval=settings.require_tool_approval,
            arguments=retry_args,
            trusted_tools=memory.trusted_tools,
            trust_non_whitelist_commands=memory.trust_non_whitelist_commands,
            memory=memory,
        )
        if not blocked:
            retried = redact_tool_result(registry.execute(name, retry_args, memory=memory))
            if retried.success:
                return ToolResult(
                    success=True,
                    output=f"{retried.output}\n\n{diagnosis.render()}",
                )
            return ToolResult(
                success=False,
                output=f"{retried.output}\n\n{result.output}\n\n{diagnosis.render()}",
            )

    return ToolResult(
        success=False,
        output=f"{result.output}\n\n{diagnosis.render()}",
    )


def _timed_execute_one(
    call: dict[str, Any],
    registry: ToolRegistry,
    memory: TaskMemory,
    *,
    approval_callback: ApprovalCallback | None = None,
) -> ExecutedToolCall:
    """``_execute_one`` plus wall-clock timing for the step-duration display."""
    started = time.monotonic()
    executed = _execute_one(
        call, registry, memory, approval_callback=approval_callback
    )
    executed.duration_ms = int((time.monotonic() - started) * 1000)
    return executed


def execute_tool_calls(
    calls: list[dict[str, Any]],
    registry: ToolRegistry,
    memory: TaskMemory,
    *,
    max_parallel: int = 4,
    approval_callback: ApprovalCallback | None = None,
) -> list[ExecutedToolCall]:
    if not calls:
        return []

    settings = get_settings()
    needs_serial = any(
        call["name"] not in PARALLEL_SAFE_TOOLS
        or requires_approval(
            call["name"],
            require_approval=settings.require_tool_approval,
            arguments=call["arguments"],
            trusted_tools=memory.trusted_tools,
            trust_non_whitelist_commands=memory.trust_non_whitelist_commands,
            memory=memory,
        )
        for call in calls
    )

    if not needs_serial:
        can_parallel = all(call["name"] in PARALLEL_SAFE_TOOLS for call in calls)
        if can_parallel and len(calls) > 1:
            results: list[ExecutedToolCall | None] = [None] * len(calls)
            workers = min(max_parallel, len(calls))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {
                    pool.submit(
                        _timed_execute_one,
                        call,
                        registry,
                        memory,
                        approval_callback=approval_callback,
                    ): i
                    for i, call in enumerate(calls)
                }
                for future in as_completed(futures):
                    index = futures[future]
                    results[index] = future.result()
            return [r for r in results if r is not None]

    results: list[ExecutedToolCall] = []
    for call in calls:
        executed = _timed_execute_one(
            call,
            registry,
            memory,
            approval_callback=approval_callback,
        )
        results.append(executed)
        if executed.deferred:
            break
    return results
