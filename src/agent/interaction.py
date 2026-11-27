from __future__ import annotations

from typing import TYPE_CHECKING

from agent.memory import TaskMemory

if TYPE_CHECKING:
    from agent.tools.registry import ToolRegistry


def apply_approval(
    memory: TaskMemory,
    approved: bool,
    *,
    trust_session: bool = False,
    trust_all_commands: bool = False,
) -> None:
    if memory.pending is None or memory.pending.kind != "approval":
        raise ValueError("No pending approval on this session.")
    from agent.security.audit import log_approval_decision

    tool_name = str(memory.pending.tool_call.get("name", ""))
    log_approval_decision(
        tool=tool_name,
        approved=approved,
        session_id=memory.session_id,
        run_id=memory.trace_run_id,
    )
    if approved:
        from agent.config import get_settings

        if trust_all_commands:
            memory.trust_non_whitelist_commands = True
        elif trust_session and tool_name and get_settings().session_trust_approvals:
            memory.trust_tool(tool_name)
    memory.pending.approved = approved


def apply_answer(memory: TaskMemory, answer: str) -> None:
    if memory.pending is None or memory.pending.kind != "ask_user":
        raise ValueError("No pending question on this session.")
    memory.pending.answer = answer.strip()


def apply_skill_proposal(memory: TaskMemory, approved: bool) -> None:
    if memory.pending is None or memory.pending.kind != "skill_proposal":
        raise ValueError("No pending skill proposal on this session.")
    memory.pending.approved = approved


def apply_step_limit_continue(
    memory: TaskMemory,
    approved: bool,
    *,
    registry: ToolRegistry | None = None,
    extra_steps: int = 0,
) -> None:
    if memory.pending is None or memory.pending.kind != "step_limit":
        raise ValueError("No pending step limit on this session.")
    if not approved:
        clear_pending(memory)
        return

    from agent.goal.integration import (
        GoalContinuation,
        evaluate_continuation,
        inject_continuation_prompt,
        make_goal_event,
    )
    from agent.goal.models import GoalState

    goal = memory.session_goal
    if goal is not None and goal.state == GoalState.Active:
        decision = evaluate_continuation(
            memory,
            had_tool_calls=True,
            finish_called=False,
            premature_stop=True,
            step_limit_reached=True,
        )
        if decision == GoalContinuation.UsageLimited:
            from agent.goal.daily_usage import get_daily_usage

            usage = get_daily_usage()
            raise ValueError(
                f"Daily token limit reached ({usage['tokens_used']:,}/{usage['limit']:,}). "
                "Wait until tomorrow or use /goal resume --override-daily."
            )
        if decision == GoalContinuation.BudgetLimited:
            raise ValueError("Goal budget exhausted. Use /goal resume +500k to continue.")
        if decision in {GoalContinuation.Blocked, GoalContinuation.Complete, GoalContinuation.Stop}:
            raise ValueError("Goal cannot be resumed at this time.")

        inject_continuation_prompt(memory, goal)
        goal.resume_count += 1
        memory.resume_step = 1
        if registry is not None:
            from agent.loop import _refresh_system_prompt

            _refresh_system_prompt(memory, registry, goal=goal.description)
        event = make_goal_event(
            "goal_resume",
            f"Resuming session goal ({goal.resume_count}/{goal.max_auto_resumes})",
            goal=goal,
        )
        memory.record_event(event)
    else:
        memory.add_user_message("Continue the task from where you left off.", internal=True)
        memory.invalidate_llm_view()
        memory.resume_step = 1

    clear_pending(memory)


def clear_pending(memory: TaskMemory) -> None:
    memory.pending = None
