from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any

from agent.config import get_settings
from agent.approval import is_command_whitelisted, run_python_auto_approved
from agent.interaction import apply_answer, apply_approval
from agent.loop import AgentLoop
from agent.memory import TaskMemory
from agent.push.dispatcher import dispatch_push
from agent.push.models import PushMessage
from agent.schedule.models import JobRunResult, ScheduledJob
from agent.schedule.store import append_run, is_job_running, update_job_status
from agent.goal.integration import session_total_tokens
from agent.session_store import create_session, save_session


def _build_unattended_agent(job: ScheduledJob) -> AgentLoop:
    settings = get_settings()

    def approval_callback(tool_name: str, arguments: dict[str, Any]) -> bool:
        if tool_name == "run_command" and not is_command_whitelisted(
            str(arguments.get("command", ""))
        ):
            return False
        if tool_name == "run_python" and not run_python_auto_approved(arguments):
            return False
        if settings.schedule_auto_approve:
            return True
        return not settings.require_tool_approval

    def ask_user_callback(_question: str) -> str | None:
        return None

    model = job.model or settings.schedule_default_model or settings.default_model
    max_steps = job.max_steps if job.max_steps is not None else settings.loop_max_steps()
    return AgentLoop(
        model=model,
        max_steps=max_steps,
        approval_callback=approval_callback,
        ask_user_callback=ask_user_callback,
    )


def _run_agent_loop(agent: AgentLoop, prompt: str, memory: TaskMemory) -> None:
    resume = False
    current_goal = prompt
    while True:
        for _event in agent.run_stream(current_goal, memory=memory, resume=resume):
            pass

        if memory.pending is None:
            break

        if memory.pending.kind == "approval":
            call = memory.pending.tool_call
            if call["name"] == "run_command" and not is_command_whitelisted(
                str(call.get("arguments", {}).get("command", ""))
            ):
                apply_approval(memory, False)
            elif call["name"] == "run_python" and not run_python_auto_approved(
                call.get("arguments", {})
            ):
                apply_approval(memory, False)
            else:
                approved = (
                    get_settings().schedule_auto_approve
                    or not get_settings().require_tool_approval
                )
                apply_approval(memory, approved)
        elif memory.pending.kind == "ask_user":
            apply_answer(memory, "[scheduled: skipped user question]")

        resume = True
        current_goal = ""


def run_scheduled_job(job: ScheduledJob) -> JobRunResult:
    settings = get_settings()
    started_at = time.time()

    if is_job_running(job.id):
        result = JobRunResult(
            job_id=job.id,
            status="skipped",
            summary="",
            error="Previous run still marked running",
            started_at=started_at,
            finished_at=time.time(),
        )
        append_run(result)
        return result

    update_job_status(job.id, status="running", last_run_at=started_at)
    cancel_event = threading.Event()
    memory = TaskMemory(session_id=create_session(f"schedule:{job.name}"[:40]))
    memory.cancel_event = cancel_event
    agent = _build_unattended_agent(job)

    error: str | None = None
    summary = ""
    status = "failed"

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_run_agent_loop, agent, job.prompt, memory)
            try:
                future.result(timeout=settings.schedule_max_job_runtime)
            except FuturesTimeoutError:
                cancel_event.set()
                error = f"Job exceeded {settings.schedule_max_job_runtime}s timeout"
                status = "failed"
                try:
                    future.result(timeout=30)
                except FuturesTimeoutError:
                    error += " (agent thread did not stop in time)"

        if error is None:
            summary = memory.get_final_answer() or ""
            if summary:
                status = "success"
            elif memory.pending is not None:
                status = "failed"
                error = "Job paused waiting for user interaction"
            else:
                status = "failed"
                error = "No final answer produced"
    except Exception as exc:  # noqa: BLE001 - intentional fallback
        error = str(exc)
        status = "failed"

    finished_at = time.time()
    tokens = session_total_tokens(memory)

    push_results: list[dict[str, Any]] = []
    if job.push_channel_ids and summary:
        push_message = PushMessage(
            title=f"[{job.name}] {status}",
            body=summary,
            metadata={"job_id": job.id, "status": status, "tokens": tokens},
        )
        results = dispatch_push(job.push_channel_ids, push_message)
        push_results = [r.to_dict() for r in results]
    elif job.push_channel_ids and error:
        push_message = PushMessage(
            title=f"[{job.name}] failed",
            body=error,
            metadata={"job_id": job.id, "status": status},
        )
        results = dispatch_push(job.push_channel_ids, push_message)
        push_results = [r.to_dict() for r in results]

    try:
        save_session(memory)
    except OSError:
        pass

    result = JobRunResult(
        job_id=job.id,
        status=status,
        summary=summary,
        error=error,
        tokens=tokens,
        push_results=push_results,
        started_at=started_at,
        finished_at=finished_at,
    )
    append_run(result)
    update_job_status(job.id, status=status, last_run_at=started_at)
    return result
