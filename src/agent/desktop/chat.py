from __future__ import annotations

import asyncio
import json
import threading
import time
from dataclasses import dataclass, field
from collections.abc import Awaitable, Callable
from typing import Any

from agent.interaction import apply_answer, apply_approval, apply_step_limit_continue, clear_pending
from agent.loop import AgentLoop, event_to_sse
from agent.memory import AgentEvent, TaskMemory
from agent.registry_factory import build_agent_registry
from agent.session_store import load_session, new_session_id, save_session


@dataclass
class SessionRuntime:
    memory: TaskMemory
    agent: AgentLoop
    lock: threading.Lock = field(default_factory=threading.Lock)
    running: bool = False


_runtimes: dict[str, SessionRuntime] = {}
_global_lock = threading.Lock()

SSE_POLL_TIMEOUT = 0.15
SSE_HEARTBEAT_INTERVAL = 5.0
RUN_CANCEL_WAIT_TIMEOUT = 30.0
RUN_CANCEL_POLL_INTERVAL = 0.05


def _queue_put_threadsafe(
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue[AgentEvent | None | dict[str, Any]],
    item: AgentEvent | None | dict[str, Any],
) -> None:
    """Put on the SSE queue from a worker thread; ignore closed/disconnected loops."""
    if loop.is_closed():
        return
    try:
        asyncio.run_coroutine_threadsafe(queue.put(item), loop).result(timeout=30.0)
    except RuntimeError:
        pass


def get_runtime(session_id: str) -> SessionRuntime | None:
    with _global_lock:
        return _runtimes.get(session_id)


def _build_draft_runtime(
    *,
    model: str | None = None,
    title: str = "新建任务",
    prompt_profile: str | None = None,
) -> SessionRuntime:
    sid = new_session_id()
    memory = TaskMemory(session_id=sid, title=title)
    runtime = SessionRuntime(
        memory=memory,
        agent=AgentLoop(model=model, registry=build_agent_registry(memory)),
    )
    if model:
        runtime.agent.llm.model = model
        runtime.memory.active_model = model
    if prompt_profile is not None:
        runtime.memory.prompt_profile = None if prompt_profile in {"", "default"} else prompt_profile
    return runtime


def create_draft_runtime(
    *,
    model: str | None = None,
    title: str = "新建任务",
    prompt_profile: str | None = None,
) -> SessionRuntime:
    runtime = _build_draft_runtime(model=model, title=title, prompt_profile=prompt_profile)
    with _global_lock:
        _runtimes[runtime.memory.session_id] = runtime
    from agent.session_store import register_draft_session

    if runtime.memory.session_id:
        register_draft_session(runtime.memory.session_id, title=title)
    return runtime


class SessionBusyError(RuntimeError):
    """Raised when a session already has an active agent stream."""


def claim_runtime_run(runtime: SessionRuntime) -> None:
    """Atomically mark a session as running, or raise if already busy."""
    with runtime.lock:
        if runtime.running:
            raise SessionBusyError("Session is already running")
        runtime.running = True


def prepare_runtime_for_turn(
    runtime: SessionRuntime,
    *,
    replace_running: bool = True,
    wait_timeout: float = RUN_CANCEL_WAIT_TIMEOUT,
) -> None:
    """Claim the session for a new turn, cancelling an in-flight run if needed."""
    with runtime.lock:
        if not runtime.running:
            runtime.running = True
            runtime.memory.cancel_event = threading.Event()
            return
        if not replace_running:
            raise SessionBusyError("Session is already running")
        if runtime.memory.cancel_event is None:
            runtime.memory.cancel_event = threading.Event()
        runtime.memory.cancel_event.set()

    deadline = time.monotonic() + wait_timeout
    while time.monotonic() < deadline:
        with runtime.lock:
            if not runtime.running:
                runtime.running = True
                runtime.memory.cancel_event = threading.Event()
                return
        time.sleep(RUN_CANCEL_POLL_INTERVAL)
    raise SessionBusyError("Session still busy after cancel")


def ensure_runtime_idle(runtime: SessionRuntime) -> None:
    prepare_runtime_for_turn(runtime, replace_running=False)


def get_or_create_runtime(
    *,
    session_id: str | None,
    model: str | None = None,
    prompt_profile: str | None = None,
) -> SessionRuntime:
    with _global_lock:
        if session_id and session_id in _runtimes:
            runtime = _runtimes[session_id]
        elif session_id:
            memory = load_session(session_id)
            if memory is None:
                raise ValueError(f"Session not found: {session_id}")
            runtime = SessionRuntime(
                memory=memory,
                agent=AgentLoop(model=model, registry=build_agent_registry(memory)),
            )
            _runtimes[session_id] = runtime
        else:
            runtime = _build_draft_runtime(model=model, prompt_profile=prompt_profile)
            _runtimes[runtime.memory.session_id] = runtime
            from agent.session_store import register_draft_session

            if runtime.memory.session_id:
                register_draft_session(
                    runtime.memory.session_id,
                    title=runtime.memory.title or "新建任务",
                )

    if model:
        runtime.agent.llm.model = model
        runtime.memory.active_model = model
    if prompt_profile is not None:
        runtime.memory.prompt_profile = None if prompt_profile in {"", "default"} else prompt_profile
    return runtime


def remove_runtime(session_id: str) -> None:
    with _global_lock:
        _runtimes.pop(session_id, None)


def cancel_session(*, session_id: str) -> None:
    runtime = get_runtime(session_id)
    if runtime is None:
        memory = load_session(session_id)
        if memory is None:
            raise ValueError(f"Session not found: {session_id}")
        clear_pending(memory)
        save_session(memory, force=True)
        return
    with runtime.lock:
        if runtime.memory.cancel_event is None:
            runtime.memory.cancel_event = threading.Event()
        runtime.memory.cancel_event.set()
        clear_pending(runtime.memory)
    save_session(runtime.memory, force=True)


def cancel_all_sessions() -> int:
    with _global_lock:
        session_ids = list(_runtimes.keys())
    cancelled = 0
    for session_id in session_ids:
        try:
            cancel_session(session_id=session_id)
            cancelled += 1
        except ValueError:
            continue
    return cancelled


async def stream_agent_events(
    *,
    goal: str,
    runtime: SessionRuntime,
    resume: bool = False,
    goal_mode: bool = False,
    plan_mode: bool = False,
    disconnect: Callable[[], Awaitable[bool]] | None = None,
) -> Any:
    queue: asyncio.Queue[AgentEvent | None | dict[str, Any]] = asyncio.Queue()
    loop = asyncio.get_event_loop()

    def worker() -> None:
        try:
            with runtime.lock:
                if runtime.memory.cancel_event is None:
                    runtime.memory.cancel_event = threading.Event()
                runtime.memory.subagent_event_sink = lambda ev: _queue_put_threadsafe(loop, queue, ev)
                runtime.memory.tool_output_sink = lambda ev: _queue_put_threadsafe(loop, queue, ev)
            for event in runtime.agent.run_stream(
                goal,
                memory=runtime.memory,
                resume=resume,
                plan_mode=plan_mode,
                goal_mode=goal_mode,
            ):
                _queue_put_threadsafe(loop, queue, event)
                if runtime.memory.pending is not None:
                    pending = runtime.memory.pending
                    tool_call = pending.tool_call
                    tool_name = tool_call.get("name")
                    arguments = tool_call.get("arguments", {}) or {}
                    warning: str | None = None
                    approval_reason: str | None = None
                    approval_risk: str | None = None
                    approval_trust_scope: str | None = None
                    if pending.kind == "approval" and tool_name:
                        from agent.approval import (
                            approval_context,
                            approval_trust_scope as resolve_trust_scope,
                            command_risk_warning,
                        )

                        context = approval_context(str(tool_name))
                        approval_reason = context["reason"]
                        approval_risk = context["risk"]
                        approval_trust_scope = resolve_trust_scope(str(tool_name))
                        if tool_name == "run_command":
                            warning = command_risk_warning(str(arguments.get("command", "")))
                    if pending.kind == "skill_proposal":
                        paused = {
                            "type": "paused",
                            "kind": pending.kind,
                            "arguments": pending.tool_call if isinstance(pending.tool_call, dict) else {},
                        }
                    elif pending.kind == "step_limit":
                        tool_call = pending.tool_call if isinstance(pending.tool_call, dict) else {}
                        paused = {
                            "type": "paused",
                            "kind": pending.kind,
                            "arguments": tool_call,
                        }
                    else:
                        if pending.kind == "approval" and tool_name == "spawn_subagents":
                            from agent.tools.spawn_subagent import coder_tasks_from_arguments

                            coder_tasks = coder_tasks_from_arguments(
                                arguments if isinstance(arguments, dict) else {}
                            )
                            if coder_tasks:
                                arguments = {
                                    **(arguments if isinstance(arguments, dict) else {}),
                                    "coder_tasks": coder_tasks,
                                    "count": len(coder_tasks),
                                }
                        if pending.kind == "ask_user":
                            from agent.tools.ask_user import (
                                normalize_ask_user_arguments,
                                summarize_ask_user_arguments,
                            )

                            normalized = normalize_ask_user_arguments(arguments)
                            if normalized:
                                arguments = normalized
                            question_text = summarize_ask_user_arguments(arguments) or None
                        else:
                            question_text = (
                                arguments.get("question") if isinstance(arguments, dict) else None
                            )
                        paused = {
                            "type": "paused",
                            "kind": pending.kind,
                            "tool": tool_name,
                            "arguments": arguments,
                            "question": question_text,
                            "warning": warning,
                            "reason": approval_reason,
                            "risk": approval_risk,
                            "trust_scope": approval_trust_scope,
                        }
                    _queue_put_threadsafe(loop, queue, paused)
                    with runtime.lock:
                        runtime.running = False
                    break
            save_session(runtime.memory, force=True)
        except Exception as exc:
            err = AgentEvent(type="error", content=str(exc), metadata={})
            _queue_put_threadsafe(loop, queue, err)
        finally:
            runtime.memory.subagent_event_sink = None
            runtime.memory.tool_output_sink = None
            with runtime.lock:
                runtime.running = False
                runtime.memory.cancel_event = None
            _queue_put_threadsafe(loop, queue, None)

    threading.Thread(target=worker, daemon=True).start()

    session_id = runtime.memory.session_id or ""
    idle_seconds = 0.0
    client_gone = False
    while True:
        if not client_gone and disconnect is not None and await disconnect():
            # Client closed SSE (e.g. navigated away) — keep agent running in worker thread.
            client_gone = True
        try:
            item = await asyncio.wait_for(queue.get(), timeout=SSE_POLL_TIMEOUT)
            idle_seconds = 0.0
        except asyncio.TimeoutError:
            if client_gone:
                continue
            idle_seconds += SSE_POLL_TIMEOUT
            if idle_seconds >= SSE_HEARTBEAT_INTERVAL:
                yield ": keepalive\n\n"
                idle_seconds = 0.0
            continue
        if item is None:
            if not client_gone:
                yield "event: done\ndata: {}\n\n"
            break
        if client_gone:
            continue
        if isinstance(item, dict):
            payload = json.dumps(item, ensure_ascii=False)
            yield f"event: paused\ndata: {payload}\n\n"
            break
        yield event_to_sse(item)


def resume_session(
    *,
    session_id: str,
    approved: bool | None,
    answer: str | None,
    trust_tool: bool = False,
    trust_all_commands: bool = False,
    extra_steps: int = 0,
) -> tuple[SessionRuntime, bool]:
    runtime = get_runtime(session_id)
    if runtime is None:
        memory = load_session(session_id)
        if memory is None:
            raise ValueError(f"Session not found: {session_id}")
        runtime = SessionRuntime(
            memory=memory,
            agent=AgentLoop(registry=build_agent_registry(memory)),
        )
        with _global_lock:
            _runtimes[session_id] = runtime

    pending = runtime.memory.pending
    if pending is None:
        raise ValueError("No pending interaction on this session.")

    if pending.kind == "approval":
        if approved is None:
            raise ValueError("approved is required for approval resume.")
        apply_approval(
            runtime.memory,
            approved,
            trust_session=trust_tool,
            trust_all_commands=trust_all_commands,
        )
        save_session(runtime.memory, force=True)
    elif pending.kind == "ask_user":
        if not answer:
            raise ValueError("answer is required for ask_user resume.")
        apply_answer(runtime.memory, answer)
    elif pending.kind == "skill_proposal":
        if approved is None:
            raise ValueError("approved is required for skill_proposal resume.")
        from agent.interaction import apply_skill_proposal

        apply_skill_proposal(runtime.memory, approved)
    elif pending.kind == "step_limit":
        if approved is None:
            raise ValueError("approved is required for step_limit resume.")
        if approved and extra_steps > 0:
            if runtime.agent.max_steps > 0:
                runtime.agent.max_steps += extra_steps
            else:
                runtime.agent.max_steps = extra_steps
        apply_step_limit_continue(
            runtime.memory,
            approved,
            registry=runtime.agent.registry,
            extra_steps=extra_steps,
        )
        save_session(runtime.memory, force=True)
        return runtime, bool(approved)
    return runtime, True
