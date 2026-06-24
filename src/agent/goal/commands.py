from __future__ import annotations

from agent.config import get_settings
from agent.goal.daily_usage import get_daily_usage, is_daily_limit_enabled, is_daily_limit_exceeded, reset_daily_usage_override
from agent.goal.integration import session_total_tokens
from agent.goal.models import GoalState, SessionGoal
from agent.goal.parser import GoalCommand
from agent.goal.service import GoalService, GoalTransitionError
from agent.memory import TaskMemory


def format_goal_status(goal: SessionGoal | None) -> str:
    if goal is None:
        return "No session goal."
    parts = [
        f"Goal [{goal.state.value}] {goal.description}",
        f"tokens {goal.tokens_used:,}/{goal.token_budget:,} ({goal.budget_pct}%)",
        f"resumes {goal.resume_count}/{goal.max_auto_resumes}",
    ]
    if is_daily_limit_enabled():
        daily = get_daily_usage()
        parts.append(f"daily {daily['tokens_used']:,}/{daily['limit']:,}")
    return " | ".join(parts)


def execute_goal_command(memory: TaskMemory, cmd: GoalCommand) -> str:
    settings = get_settings()
    service = GoalService(memory.session_goal)

    if cmd.action == "start":
        if memory.session_goal and memory.session_goal.state != GoalState.Complete:
            raise GoalTransitionError("A goal is already active. Cancel it first.")
        if not memory.session_id:
            raise GoalTransitionError("Session id is required to start a goal.")
        baseline = session_total_tokens(memory)
        budget = cmd.extra_budget or settings.goal_default_budget
        goal = service.start(
            memory.session_id,
            cmd.description,
            token_baseline=baseline,
            token_budget=budget,
        )
        memory.session_goal = goal
        return f"Goal started: {goal.description} (budget {goal.token_budget:,} tokens)"

    if cmd.action == "pause":
        goal = service.pause()
        memory.session_goal = goal
        return f"Goal paused: {goal.description}"

    if cmd.action == "resume":
        goal = memory.session_goal
        if goal is None:
            raise GoalTransitionError("No goal to resume.")
        if goal.state == GoalState.UsageLimited:
            if cmd.override_daily:
                reset_daily_usage_override()
            elif is_daily_limit_enabled() and is_daily_limit_exceeded():
                daily = get_daily_usage()
                raise GoalTransitionError(
                    f"Daily token limit reached ({daily['tokens_used']:,}/{daily['limit']:,}). "
                    "Use /goal resume --override-daily to reset today's counter."
                )
        goal = service.resume(extra_budget=cmd.extra_budget)
        memory.session_goal = goal
        extra = f" (+{cmd.extra_budget:,} budget)" if cmd.extra_budget else ""
        override = " [daily override]" if cmd.override_daily else ""
        return f"Goal resumed: {goal.description}{extra}{override}"

    if cmd.action == "status":
        return format_goal_status(memory.session_goal)

    if cmd.action == "cancel":
        service.cancel()
        memory.session_goal = None
        return "Goal cancelled."

    raise GoalTransitionError(f"Unsupported goal command: {cmd.action}")
