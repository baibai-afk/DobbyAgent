from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from agent.config import get_settings
from agent.memory import AgentEvent, TaskMemory
from agent.multi.bus import AgentMessageBus
from agent.multi.roles import (
    build_role_system_prompt,
    normalize_role,
    role_description,
    role_display_name,
)
from agent.registry_factory import build_subagent_registry
from agent.tool_runner import ApprovalCallback

logger = logging.getLogger(__name__)


@dataclass
class SubagentSpec:
    task: str
    role: str = "general"
    context: str | None = None
    model: str | None = None


@dataclass
class SubagentRunBuffer:
    role: str
    task: str
    depth: int
    events: list[AgentEvent] = field(default_factory=list)


@dataclass
class SubagentResult:
    role: str
    task: str
    success: bool
    summary: str
    error: str | None = None
    buffer: SubagentRunBuffer | None = None
    run_id: str | None = None
    handoff: dict | None = None


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 20] + "\n...(truncated)"


def _emit_parent_event(parent: TaskMemory, event: AgentEvent) -> None:
    parent.record_event(event)
    sink = parent.subagent_event_sink
    if sink is not None:
        sink(event)


def _subagent_locale(mem: TaskMemory) -> str:
    from agent.i18n.messages import normalize_locale

    return normalize_locale(getattr(mem, "client_locale", "en"))


def _subagent_metadata(role: str, *, locale: str = "en", **extra: object) -> dict[str, object]:
    normalized = normalize_role(role)
    meta: dict[str, object] = {
        "role": normalized,
        "display_name": role_display_name(normalized, locale),
        "role_description": role_description(normalized, locale),
    }
    meta.update(extra)
    return meta


def _record_subagent_event(
    parent: TaskMemory,
    buffer: SubagentRunBuffer,
    event: AgentEvent,
) -> None:
    buffer.events.append(event)
    if parent.subagent_event_sink is not None:
        _emit_parent_event(parent, event)


def merge_subagent_buffers(parent: TaskMemory, buffers: list[SubagentRunBuffer]) -> None:
    for buffer in buffers:
        if not buffer.events:
            continue
        if parent.subagent_event_sink is None:
            parent.record_events(buffer.events)


def _ensure_message_bus(parent: TaskMemory) -> AgentMessageBus:
    if parent.message_bus is None:
        parent.message_bus = AgentMessageBus.create(session_id=parent.session_id)
    return parent.message_bus


def _store_recent_run(parent: TaskMemory, run_id: str | None, results: list[SubagentResult]) -> None:
    if not run_id:
        return
    parent.recent_subagent_run = {
        "run_id": run_id,
        "results": [
            {
                "role": r.role,
                "task": r.task,
                "summary": r.summary,
                "success": r.success,
                "handoff": r.handoff,
            }
            for r in results
        ],
    }


def _maybe_auto_arbitrate(parent: TaskMemory, results: list[SubagentResult]) -> str | None:
    settings = get_settings()
    if not settings.multi_agent_auto_arbitrate or not settings.multi_agent_arbitration_enabled:
        return None
    if len(results) < 2:
        return None
    from agent.multi.arbitration import arbitrate_results, detect_conflicts, format_arbitration_section

    conflicts = detect_conflicts(results, parent.message_bus)
    arbitration = arbitrate_results(results, conflicts, bus=parent.message_bus)
    text = format_arbitration_section(arbitration)
    parent.last_arbitration_text = text
    return text


def _child_event_sink(
    parent: TaskMemory,
    buffer: SubagentRunBuffer,
    role: str,
    depth: int,
    run_id: str | None = None,
) -> Callable[[AgentEvent], None]:
    def sink(child_event: AgentEvent) -> None:
        forwardable = child_event.type in {
            "thought",
            "tool_call",
            "tool_result",
            "final",
            "error",
        }
        # A blocked approval/ask_user is reported as a plain notice; without this
        # exemption the parent timeline showed nothing about why the child died.
        if not forwardable and not child_event.metadata.get("subagent_blocked"):
            return
        wrapped = AgentEvent(
            type="subagent_step",
            content=child_event.content,
            metadata={
                "role": role,
                "depth": depth,
                "run_id": run_id,
                "sub_type": child_event.type,
                **child_event.metadata,
            },
        )
        _record_subagent_event(parent, buffer, wrapped)

    return sink


def _execute_coder_cli_subagent(
    *,
    task: str,
    parent_memory: TaskMemory,
    model: str | None = None,
    context: str | None = None,
    run_id: str | None = None,
) -> tuple[SubagentResult, SubagentRunBuffer, TaskMemory]:
    from agent.coder_cli.runner import is_coder_cli_available, parse_cli_output, run_coder_cli

    settings = get_settings()
    role = "coder"
    depth = parent_memory.subagent_depth + 1
    buffer = SubagentRunBuffer(role=role, task=task, depth=depth)

    available, detail = is_coder_cli_available()
    if not available:
        done_event = AgentEvent(
            type="subagent_done",
            content=detail,
            metadata=_subagent_metadata(role, locale=_subagent_locale(parent_memory), depth=depth, success=False),
        )
        _record_subagent_event(parent_memory, buffer, done_event)
        return (
            SubagentResult(
                role=role,
                task=task,
                success=False,
                summary="",
                error=detail,
                buffer=buffer,
            ),
            buffer,
            TaskMemory(subagent_depth=depth),
        )

    effective_run_id = run_id or parent_memory.current_subagent_run_id or uuid.uuid4().hex[:12]
    sub_mem = TaskMemory(
        subagent_depth=depth,
        session_id=parent_memory.session_id,
        active_model=model or parent_memory.active_model,
        current_subagent_run_id=effective_run_id,
        subagent_role=role,
        # Child events surface in the parent timeline, so keep the user's language.
        client_locale=getattr(parent_memory, "client_locale", "en"),
    )

    child_trace_id: str | None = None
    if settings.trace_enabled:
        from agent.trace.store import start_run_trace

        child_trace_id = start_run_trace(
            session_id=parent_memory.session_id,
            goal=task,
            model=model or parent_memory.active_model or settings.default_model,
            parent_run_id=parent_memory.trace_run_id,
            role=role,
            depth=depth,
            kind="subagent",
        )
        sub_mem.trace_run_id = child_trace_id

    start_event = AgentEvent(
        type="subagent_start",
        content=task,
        metadata=_subagent_metadata(
            role,
            locale=_subagent_locale(parent_memory),
            depth=depth,
            model=model or parent_memory.active_model,
            run_id=child_trace_id or effective_run_id,
            engine="coder_cli",
        ),
    )
    _record_subagent_event(parent_memory, buffer, start_event)

    success, raw_output, exit_code = run_coder_cli(
        task=task,
        context=context,
        model=model or parent_memory.active_model,
        memory=parent_memory,
    )
    handoff = parse_cli_output(raw_output)
    summary_text = str(handoff.get("summary") or raw_output).strip()
    if not summary_text and not success:
        summary_text = raw_output.strip() or "Coder subagent failed."
    summary = _truncate(summary_text, settings.tool_result_max_chars)
    ok = success and bool(summary_text)
    error = None if ok else (raw_output.strip() or "Coder subagent failed.")

    result = SubagentResult(
        role=role,
        task=task,
        success=ok,
        summary=summary,
        error=error,
        buffer=buffer,
        run_id=child_trace_id or effective_run_id,
        handoff=handoff,
    )

    done_event = AgentEvent(
        type="subagent_done",
        content=summary[:200],
        metadata=_subagent_metadata(
            role,
            locale=_subagent_locale(parent_memory),
            depth=depth,
            success=ok,
            run_id=child_trace_id or effective_run_id,
            exit_code=exit_code,
            engine="coder_cli",
        ),
    )
    _record_subagent_event(parent_memory, buffer, done_event)
    return result, buffer, sub_mem


def _execute_subagent(
    *,
    task: str,
    role: str,
    parent_memory: TaskMemory,
    model: str | None = None,
    context: str | None = None,
    approval_callback: ApprovalCallback | None = None,
    ask_user_callback: Callable[[str], str | None] | None = None,
    run_id: str | None = None,
) -> tuple[SubagentResult, SubagentRunBuffer, TaskMemory]:
    settings = get_settings()
    role = normalize_role(role)
    depth = parent_memory.subagent_depth + 1
    buffer = SubagentRunBuffer(role=role, task=task, depth=depth)

    if parent_memory.subagent_depth >= settings.subagent_max_depth:
        error = (
            f"Subagent nesting limit reached (max depth {settings.subagent_max_depth}). "
            "Complete this work directly without spawning."
        )
        done_event = AgentEvent(
            type="subagent_done",
            content=error,
            metadata=_subagent_metadata(role, locale=_subagent_locale(parent_memory), depth=depth, success=False),
        )
        _record_subagent_event(parent_memory, buffer, done_event)
        return (
            SubagentResult(role=role, task=task, success=False, summary="", error=error, buffer=buffer),
            buffer,
            TaskMemory(subagent_depth=depth),
        )

    if role == "coder" and settings.coder_cli_enabled:
        from agent.coder_cli.runner import is_coder_cli_available

        available, _detail = is_coder_cli_available()
        if available:
            return _execute_coder_cli_subagent(
                task=task,
                parent_memory=parent_memory,
                model=model,
                context=context,
                run_id=run_id,
            )

    effective_run_id = run_id or parent_memory.current_subagent_run_id
    agent_id: str | None = None
    message_bus = parent_memory.message_bus
    if settings.multi_agent_bus_enabled:
        message_bus = _ensure_message_bus(parent_memory)
        if not effective_run_id:
            effective_run_id = uuid.uuid4().hex[:12]
        agent_id = uuid.uuid4().hex[:8]

    registry = build_subagent_registry(role, depth=parent_memory.subagent_depth)
    sub_mem = TaskMemory(
        subagent_depth=depth,
        session_id=parent_memory.session_id,
        browser_session_id=parent_memory.browser_session_id,
        approval_callback=approval_callback or parent_memory.approval_callback,
        ask_user_callback=ask_user_callback or parent_memory.ask_user_callback,
        session_goal=parent_memory.session_goal,
        active_model=model or parent_memory.active_model,
        message_bus=message_bus,
        current_subagent_run_id=effective_run_id,
        subagent_agent_id=agent_id,
        subagent_role=role,
        client_locale=getattr(parent_memory, "client_locale", "en"),
        # Inherit approvals the user already granted in this session. Without
        # this a sub-agent re-requests approval for run_command/write_file, has
        # no way to ask, and dies mid-task even though the parent was allowed.
        trusted_tools=set(getattr(parent_memory, "trusted_tools", ()) or ()),
        trust_non_whitelist_commands=bool(
            getattr(parent_memory, "trust_non_whitelist_commands", False)
        ),
    )
    sub_mem.messages.append({
        "role": "system",
        "content": build_role_system_prompt(role, task, context),
    })
    sub_mem.add_user_message(task)

    child_trace_id: str | None = None
    if settings.trace_enabled:
        from agent.trace.store import start_run_trace

        child_trace_id = start_run_trace(
            session_id=parent_memory.session_id,
            goal=task,
            model=model or parent_memory.active_model or settings.default_model,
            parent_run_id=parent_memory.trace_run_id,
            role=role,
            depth=depth,
            kind="subagent",
        )
        sub_mem.trace_run_id = child_trace_id

    start_event = AgentEvent(
        type="subagent_start",
        content=task,
        metadata=_subagent_metadata(
            role,
            locale=_subagent_locale(parent_memory),
            depth=depth,
            model=model or parent_memory.active_model,
            run_id=child_trace_id or effective_run_id,
            agent_id=agent_id,
        ),
    )
    _record_subagent_event(parent_memory, buffer, start_event)

    child_sink = _child_event_sink(
        parent_memory,
        buffer,
        role,
        depth,
        child_trace_id or effective_run_id,
    )
    from agent.loop import AgentLoop

    loop = AgentLoop(
        model=model or parent_memory.active_model,
        registry=registry,
        max_steps=settings.subagent_max_steps,
        approval_callback=sub_mem.approval_callback,
        ask_user_callback=sub_mem.ask_user_callback,
        subagent_mode=True,
    )

    # Wall-clock budget: a stuck subagent used to hang the whole parent turn
    # (and, when spawned in parallel, the entire batch). Stop consuming the
    # child stream once the budget is spent and keep whatever it produced.
    budget_s = int(getattr(settings, "subagent_timeout_s", 0) or 0)
    deadline = time.monotonic() + budget_s if budget_s > 0 else None
    timed_out = False
    stream = loop.run_subagent_stream(task, sub_mem)
    try:
        for event in stream:
            child_sink(event)
            if deadline is not None and time.monotonic() > deadline:
                timed_out = True
                break
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        logger.exception("subagent %s run failed", role)
        result = SubagentResult(
            role=role,
            task=task,
            success=False,
            summary="",
            error=str(exc),
            buffer=buffer,
            run_id=effective_run_id,
        )
        done_event = AgentEvent(
            type="subagent_done",
            content=result.error or "Subagent failed",
            metadata=_subagent_metadata(role, locale=_subagent_locale(parent_memory), depth=depth, success=False),
        )
        _record_subagent_event(parent_memory, buffer, done_event)
        return result, buffer, sub_mem
    finally:
        # Generators expose close(); duck-typed stand-ins in tests may not.
        close_stream = getattr(stream, "close", None)
        if callable(close_stream):
            close_stream()

    if timed_out:
        from agent.i18n.messages import agent_msg

        partial = (sub_mem.infer_final_answer() or "").strip()
        note = agent_msg(
            "subagent_timeout",
            _subagent_locale(parent_memory),
            seconds=budget_s,
        )
        summary = f"{note}\n{partial}".strip() if partial else note
        result = SubagentResult(
            role=role,
            task=task,
            success=False,
            summary=summary[: settings.tool_result_max_chars],
            error=note,
            buffer=buffer,
            run_id=child_trace_id or effective_run_id,
        )
        done_event = AgentEvent(
            type="subagent_done",
            content=note,
            metadata=_subagent_metadata(
                role,
                locale=_subagent_locale(parent_memory),
                depth=depth,
                success=False,
                timeout=True,
                run_id=child_trace_id or effective_run_id,
            ),
        )
        _record_subagent_event(parent_memory, buffer, done_event)
        return result, buffer, sub_mem

    if sub_mem.pending is not None:
        from agent.i18n.messages import agent_msg

        pending = sub_mem.pending
        call = pending.tool_call if isinstance(pending.tool_call, dict) else {}
        tool_name = str(call.get("name") or "")
        key = (
            "subagent_needs_input"
            if pending.kind == "ask_user"
            else "subagent_needs_approval"
        )
        note = agent_msg(key, _subagent_locale(parent_memory), tool=tool_name or "?")
        # Keep whatever the sub-agent already produced. Dropping it is why the
        # parent used to see nothing but "paused" and retry blindly.
        partial = (sub_mem.infer_final_answer() or "").strip()
        summary = f"{note}\n{partial}".strip() if partial else note
        blocked_reason = note
        raw_summary = summary
        success = False
    else:
        blocked_reason = None
        raw_summary = sub_mem.infer_final_answer()
        hit_step_limit = any(event.type == "step_limit" for event in sub_mem.events)
        if raw_summary and hit_step_limit and sub_mem.get_final_answer() is None:
            raw_summary = f"[Partial — step limit reached]\n{raw_summary}"
        success = bool(raw_summary and raw_summary.strip())
        if not success:
            raw_summary = "Subagent finished without a final answer."
        summary = raw_summary

    from agent.multi.handoff import parse_handoff

    # A failed run must not advertise a handoff: parse_handoff stamps any
    # non-empty text as status="done", which contradicted success=False and
    # misled the parent into treating a blocked child as finished.
    handoff = parse_handoff(raw_summary) if success else None
    if handoff is not None:
        summary = _truncate(str(handoff.get("summary") or summary), settings.tool_result_max_chars)
    else:
        summary = _truncate(summary, settings.tool_result_max_chars)
    result = SubagentResult(
        role=role,
        task=task,
        success=success,
        summary=summary,
        error=None if success else (blocked_reason or "Subagent did not produce a final answer."),
        buffer=buffer,
        run_id=child_trace_id or effective_run_id,
        handoff=handoff,
    )

    done_event = AgentEvent(
        type="subagent_done",
        content=summary[:200],
        metadata=_subagent_metadata(
            role,
            locale=_subagent_locale(parent_memory),
            depth=depth,
            success=success,
            run_id=child_trace_id or effective_run_id,
        ),
    )
    _record_subagent_event(parent_memory, buffer, done_event)
    return result, buffer, sub_mem


def run_subagent(
    *,
    task: str,
    role: str,
    parent_memory: TaskMemory,
    model: str | None = None,
    context: str | None = None,
    approval_callback: ApprovalCallback | None = None,
    ask_user_callback: Callable[[str], str | None] | None = None,
) -> SubagentResult:
    settings = get_settings()
    run_id: str | None = None
    if settings.multi_agent_bus_enabled:
        _ensure_message_bus(parent_memory)
        run_id = uuid.uuid4().hex[:12]
        parent_memory.current_subagent_run_id = run_id

    result, buffer, sub_mem = _execute_subagent(
        task=task,
        role=role,
        parent_memory=parent_memory,
        model=model,
        context=context,
        approval_callback=approval_callback,
        ask_user_callback=ask_user_callback,
        run_id=run_id,
    )
    merge_subagent_buffers(parent_memory, [buffer])
    from agent.goal.integration import accumulate_subagent_usage

    accumulate_subagent_usage(parent_memory, [sub_mem])
    _store_recent_run(parent_memory, result.run_id, [result])
    return result


def run_subagents_parallel(
    tasks: list[SubagentSpec],
    *,
    parent_memory: TaskMemory,
    approval_callback: ApprovalCallback | None = None,
    ask_user_callback: Callable[[str], str | None] | None = None,
) -> list[SubagentResult]:
    settings = get_settings()
    if not tasks:
        return []

    run_id: str | None = None
    if settings.multi_agent_bus_enabled:
        _ensure_message_bus(parent_memory)
        run_id = uuid.uuid4().hex[:12]
        parent_memory.current_subagent_run_id = run_id

    if len(tasks) == 1:
        results: list[SubagentResult] = []
        sub_memories: list[TaskMemory] = []
        for spec in tasks:
            result, buffer, sub_mem = _execute_subagent(
                task=spec.task,
                role=spec.role,
                context=spec.context,
                model=spec.model,
                parent_memory=parent_memory,
                approval_callback=approval_callback,
                ask_user_callback=ask_user_callback,
                run_id=run_id,
            )
            merge_subagent_buffers(parent_memory, [buffer])
            results.append(result)
            sub_memories.append(sub_mem)
        from agent.goal.integration import accumulate_subagent_usage

        accumulate_subagent_usage(parent_memory, sub_memories)
        _store_recent_run(parent_memory, run_id or (results[0].run_id if results else None), results)
        parent_memory.current_subagent_run_id = run_id
        return results

    workers = min(settings.subagent_max_parallel, len(tasks))
    results: list[SubagentResult | None] = [None] * len(tasks)
    buffers: list[SubagentRunBuffer | None] = [None] * len(tasks)
    sub_memories: list[TaskMemory | None] = [None] * len(tasks)

    def _run_index(index: int, spec: SubagentSpec) -> None:
        result, buffer, sub_mem = _execute_subagent(
            task=spec.task,
            role=spec.role,
            context=spec.context,
            model=spec.model,
            parent_memory=parent_memory,
            approval_callback=approval_callback,
            ask_user_callback=ask_user_callback,
            run_id=run_id,
        )
        results[index] = result
        buffers[index] = buffer
        sub_memories[index] = sub_mem

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(_run_index, index, spec)
            for index, spec in enumerate(tasks)
        ]
        for future in as_completed(futures):
            future.result()

    ordered_buffers = [b for b in buffers if b is not None]
    merge_subagent_buffers(parent_memory, ordered_buffers)

    from agent.goal.integration import accumulate_subagent_usage

    accumulate_subagent_usage(
        parent_memory,
        [m for m in sub_memories if m is not None],
    )

    final_results = [r for r in results if r is not None]
    _store_recent_run(parent_memory, run_id, final_results)
    parent_memory.current_subagent_run_id = run_id
    return final_results


def format_spawn_output(results: list[SubagentResult], parent: TaskMemory) -> str:
    from agent.multi.handoff import format_handoff_json

    lines: list[str] = []
    for result in results:
        if result.success:
            lines.append(f"[{result.role}] {result.summary}")
        else:
            detail = result.error or result.summary
            lines.append(f"[{result.role}] FAILED: {detail}")
            # Keep what the child actually finished; the failure reason alone
            # leaves the parent with nothing to build on.
            partial = (result.summary or "").strip()
            if partial and partial != (result.error or "").strip():
                lines.append(f"[{result.role}] partial output: {partial}")
        if result.success and isinstance(result.handoff, dict) and result.handoff:
            lines.append("--- Handoff (JSON) ---")
            lines.append(format_handoff_json(result.handoff))
    if results and results[0].run_id:
        lines.append(f"(run_id: {results[0].run_id})")
    arbitration = _maybe_auto_arbitrate(parent, results)
    if arbitration:
        lines.append(arbitration)
    return "\n\n".join(lines)
