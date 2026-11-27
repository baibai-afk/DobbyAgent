"""Single-step progression helpers split out of ``agent.loop``.

Everything here answers "what should happen after the model replied?": nudge it
back to the current plan step, keep executing when it answered with prose,
emit checkpoints, promote a text reply into a final answer, or auto-resume a
long-running goal.

Plain functions over ``TaskMemory`` — no ``AgentLoop`` state — so they live
outside the loop module.  ``agent.loop`` re-exports them all.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from agent.config import get_settings
from agent.goal.integration import (
    GoalContinuation,
    evaluate_continuation,
    inject_continuation_prompt,
    make_goal_event,
)
from agent.i18n.messages import agent_msg, locale_from_mem
from agent.memory import AgentEvent, TaskMemory
from agent.tools.base import ToolRegistry

from agent.loop_nudges import _refresh_system_prompt
from agent.loop_support import (
    _final_content,
    _had_tool_activity,
    _has_pending_execution,
    _plan_current_task,
    _should_continue_after_text,
    _text_answer_body,
)

_EXECUTION_NUDGE = (
    "Continue the task using tools until it is fully complete. "
    "Call finish_task only when everything requested is done."
)


def _make_plan_progress_event(mem: TaskMemory, step: int) -> AgentEvent:
    total = mem.plan_total_steps or len(mem.subtasks) or len(mem.plan_nodes)
    if mem.plan_nodes:
        done = sum(1 for n in mem.plan_nodes if n.status in {"done", "skipped"})
    else:
        done = max(0, total - len(mem.subtasks))
    metadata: dict[str, Any] = {
        "step": step,
        "subtasks": list(mem.subtasks),
        "completed_index": done,
        "subtask_total": total,
    }
    if mem.plan_nodes:
        metadata["plan_nodes"] = [n.to_dict() for n in mem.plan_nodes]
        metadata["reasoning"] = mem.plan_reasoning
        from agent.reasoning.plan import active_nodes, topological_order

        active = active_nodes(mem.plan_nodes)
        if active:
            metadata["active_node_id"] = active[0].id
            ordered = topological_order(mem.plan_nodes)
            if ordered:
                try:
                    metadata["active_step_number"] = ordered.index(active[0]) + 1
                except ValueError:
                    metadata["active_step_number"] = done + 1
            else:
                metadata["active_step_number"] = done + 1
    return AgentEvent(type="plan_progress", content="", metadata=metadata)


def _inject_plan_nudge(mem: TaskMemory, *, force: bool = False) -> None:
    task = _plan_current_task(mem)
    if not task:
        _inject_execution_nudge(mem)
        return
    nudge = (
        f"Focus on the CURRENT plan step only: {task}. "
        "Use tools to complete it, then call complete_plan_step with a brief summary. "
        "Do not skip ahead or call finish_task until ALL plan steps are done."
    )
    if not force and mem.messages:
        last = mem.messages[-1]
        if last.get("role") == "user" and task in str(last.get("content", "")):
            return
    mem.add_user_message(nudge, internal=True)
    mem.invalidate_llm_view()


def _inject_execution_nudge(mem: TaskMemory) -> None:
    if mem.messages:
        last = mem.messages[-1]
        if last.get("role") == "user" and _EXECUTION_NUDGE in str(last.get("content", "")):
            return
    mem.add_user_message(_EXECUTION_NUDGE, internal=True)
    mem.invalidate_llm_view()


def _maybe_continue_executing(
    mem: TaskMemory,
    step: int,
    goal: str,
    registry: ToolRegistry,
    llm: Any,
    *,
    content: str,
) -> Iterator[AgentEvent]:
    if not _should_continue_after_text(mem):
        return False
    if _has_pending_execution(mem):
        _inject_plan_nudge(mem)
    else:
        _inject_execution_nudge(mem)
    _refresh_system_prompt(mem, registry, goal=goal)
    mem.resume_step = step + 1

    status = AgentEvent(
        type="status",
        content=agent_msg("agent_continue", locale_from_mem(mem)),
        metadata={"step": step, "auto_continue": True},
    )
    mem.record_event(status)
    yield status
    yield from _yield_checkpoint_helper(mem, step)
    return True


def _yield_checkpoint_helper(mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
    settings = get_settings()
    interval = settings.session_checkpoint_steps
    if interval <= 0 or step % interval != 0:
        return
    event = AgentEvent(type="checkpoint", content="", metadata={"step": step})
    mem.record_event(event)
    yield event


def _emit_text_as_final(
    mem: TaskMemory,
    step: int,
    content: str,
    *,
    via: str = "text_reply",
) -> Iterator[AgentEvent]:
    """Promote a plain-text model reply into a user-visible final answer."""
    body = _text_answer_body(content)
    if mem.subagent_depth == 0 and mem.has_unverified_changes():
        from agent.delivery import build_unverified_caveat

        caveat = build_unverified_caveat(sorted(mem.files_changed), mem.verification_detail)
        body = f"{caveat}\n\n{body}" if body else caveat
    if mem.subagent_depth == 0:
        from agent.provenance import build_delivery_audit_caveat

        audit_caveat = build_delivery_audit_caveat(mem, get_settings().resolve_workspace())
        if audit_caveat:
            body = f"{audit_caveat}\n\n{body}" if body else audit_caveat
    event = AgentEvent(
        type="final",
        content=_final_content(mem, body),
        metadata={"step": step, "via": via},
    )
    mem.record_event(event)
    yield event


def _goal_auto_resume(
    mem: TaskMemory,
    registry: ToolRegistry,
    *,
    finish_called: bool,
    step_limit_reached: bool = False,
) -> Iterator[AgentEvent]:
    decision = evaluate_continuation(
        mem,
        had_tool_calls=_had_tool_activity(mem) or bool(mem.last_step_tool_names),
        finish_called=finish_called,
        premature_stop=True,
        step_limit_reached=step_limit_reached,
    )
    goal = mem.session_goal
    if goal is None:
        return False

    if decision == GoalContinuation.UsageLimited:
        from agent.goal.daily_usage import get_daily_usage

        usage = get_daily_usage()
        event = make_goal_event(
            "goal_status",
            (
                f"Daily token limit reached ({usage['tokens_used']:,}/{usage['limit']:,}). "
                "Wait until tomorrow or use /goal resume --override-daily."
            ),
            goal=goal,
        )
        mem.record_event(event)
        yield event
        return False

    if decision == GoalContinuation.BudgetLimited:
        event = make_goal_event(
            "goal_status",
            "Goal budget exhausted. Use /goal resume +500k to continue.",
            goal=goal,
        )
        mem.record_event(event)
        yield event
        return False

    if decision == GoalContinuation.Blocked:
        event = make_goal_event(
            "goal_status",
            f"Goal blocked: {goal.blocker_fingerprint or 'unknown'}",
            goal=goal,
        )
        mem.record_event(event)
        yield event
        return False

    if decision != GoalContinuation.AutoResume:
        return False

    inject_continuation_prompt(mem, goal)
    goal.resume_count += 1
    _refresh_system_prompt(mem, registry, goal=goal.description)
    event = make_goal_event(
        "goal_resume",
        f"Auto-resuming session goal ({goal.resume_count}/{goal.max_auto_resumes})",
        goal=goal,
    )
    mem.record_event(event)
    yield event
    return True
