from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field
from collections.abc import Awaitable, Callable, Iterator

from agent.interaction import apply_answer, apply_approval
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


def ensure_runtime_idle(runtime: SessionRuntime) -> None:
    claim_runtime_run(runtime)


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
        raise ValueError(f"Session not found: {session_id}")
    with runtime.lock:
        if runtime.memory.cancel_event is None:
            runtime.memory.cancel_event = threading.Event()
        runtime.memory.cancel_event.set()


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
                runtime.memory.subagent_event_sink = lambda ev: asyncio.run_coroutine_threadsafe(
                    queue.put(ev), loop
                ).result()
                runtime.memory.tool_output_sink = lambda ev: asyncio.run_coroutine_threadsafe(
                    queue.put(ev), loop
                ).result()
            for event in runtime.agent.run_stream(
                goal,
                memory=runtime.memory,
                resume=resume,
                plan_mode=plan_mode,
            ):
                asyncio.run_coroutine_threadsafe(queue.put(event), loop).result()
                if runtime.memory.pending is not None:
                    pending = runtime.memory.pending
                    tool_call = pending.tool_call
                    tool_name = tool_call.get("name")
                    arguments = tool_call.get("arguments", {}) or {}
                    warning: str | None = None
                    if pending.kind == "approval" and tool_name == "run_command":
                        from agent.approval import command_risk_warning

                        warning = command_risk_warning(str(arguments.get("command", "")))
                    if pending.kind == "skill_proposal":
                        paused = {
                            "type": "paused",
                            "kind": pending.kind,
                            "arguments": pending.tool_call if isinstance(pending.tool_call, dict) else {},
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
                        paused = {
                            "type": "paused",
                            "kind": pending.kind,
                            "tool": tool_name,
                            "arguments": arguments,
                            "question": arguments.get("question") if isinstance(arguments, dict) else None,
                            "warning": warning,
                        }
                    asyncio.run_coroutine_threadsafe(queue.put(paused), loop).result()
                    with runtime.lock:
                        runtime.running = False
                    break
            save_session(runtime.memory, force=True)
        except Exception as exc:
            err = AgentEvent(type="error", content=str(exc), metadata={})
            asyncio.run_coroutine_threadsafe(queue.put(err), loop).result()
        finally:
            runtime.memory.subagent_event_sink = None
            runtime.memory.tool_output_sink = None
            with runtime.lock:
                runtime.running = False
                runtime.memory.cancel_event = None
            asyncio.run_coroutine_threadsafe(queue.put(None), loop).result()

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
) -> SessionRuntime:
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
        apply_approval(runtime.memory, approved, trust_session=trust_tool)
    elif pending.kind == "ask_user":
        if not answer:
            raise ValueError("answer is required for ask_user resume.")
        apply_answer(runtime.memory, answer)
    elif pending.kind == "skill_proposal":
        if approved is None:
            raise ValueError("approved is required for skill_proposal resume.")
        from agent.interaction import apply_skill_proposal

        apply_skill_proposal(runtime.memory, approved)
    return runtime
