from __future__ import annotations

from enum import Enum

from agent.goal.daily_usage import add_daily_tokens, is_daily_limit_enabled, is_daily_limit_exceeded
from agent.goal.models import GoalState, SessionGoal
from agent.goal.service import GoalService
from agent.memory import AgentEvent, TaskMemory


class GoalContinuation(str, Enum):
    Stop = "stop"
    AutoResume = "auto_resume"
    Complete = "complete"
    BudgetLimited = "budget_limited"
    UsageLimited = "usage_limited"
    Blocked = "blocked"


CONTINUATION_PROMPT = (
    '[Goal continuation] Session goal not complete: "{description}".\n'
    "Continue remaining work. Call update_goal(status=\"complete\") only when fully done."
)


def session_total_tokens(memory: TaskMemory) -> int:
    total = 0
    for event in memory.events:
        if event.type != "usage":
            continue
        total += int(event.metadata.get("completion_tokens", 0))
    return total


def subagent_usage_tokens(memory: TaskMemory) -> int:
    return session_total_tokens(memory)


def record_usage_tokens(memory: TaskMemory, completion_tokens: int) -> None:
    if completion_tokens <= 0:
        return
    if is_daily_limit_enabled():
        add_daily_tokens(completion_tokens)


def update_goal_tokens(memory: TaskMemory) -> None:
    goal = memory.session_goal
    if goal is None:
        return
    GoalService(goal).update_tokens_used(session_total_tokens(memory))


def accumulate_subagent_usage(parent: TaskMemory, sub_memories: list[TaskMemory]) -> None:
    delta = sum(subagent_usage_tokens(sub_mem) for sub_mem in sub_memories)
    if delta <= 0:
        return
    parent.record_event(
        AgentEvent(
            type="usage",
            content="",
            metadata={"completion_tokens": delta, "source": "subagents"},
        )
    )
    record_usage_tokens(parent, delta)
    update_goal_tokens(parent)


def inject_continuation_prompt(memory: TaskMemory, goal: SessionGoal) -> None:
    memory.add_user_message(
        CONTINUATION_PROMPT.format(description=goal.description), internal=True
    )
    memory.invalidate_llm_view()


def make_goal_event(
    event_type: str,
    content: str,
    *,
    goal: SessionGoal,
    extra: dict | None = None,
) -> AgentEvent:
    metadata = {
        "goal_state": goal.state.value,
        "description": goal.description,
        "tokens_used": goal.tokens_used,
        "token_budget": goal.token_budget,
        "resume_count": goal.resume_count,
    }
    if extra:
        metadata.update(extra)
    return AgentEvent(type=event_type, content=content, metadata=metadata)


def evaluate_continuation(
    memory: TaskMemory,
    *,
    had_tool_calls: bool,
    finish_called: bool,
    premature_stop: bool,
    step_limit_reached: bool = False,
) -> GoalContinuation:
    goal = memory.session_goal
    if goal is None or goal.state != GoalState.Active:
        return GoalContinuation.Stop

    service = GoalService(goal)
    service.update_tokens_used(session_total_tokens(memory))

    if goal.complete_requested or goal.state == GoalState.Complete:
        return GoalContinuation.Complete

    if is_daily_limit_enabled() and is_daily_limit_exceeded():
        service.apply_usage_limit()
        return GoalContinuation.UsageLimited

    if goal.tokens_used >= goal.token_budget:
        service.apply_budget_limit()
        return GoalContinuation.BudgetLimited

    if goal.resume_count >= goal.max_auto_resumes:
        service.apply_blocked(reason="max_auto_resumes")
        return GoalContinuation.Blocked

    if goal.state == GoalState.Blocked:
        return GoalContinuation.Blocked

    if not premature_stop:
        return GoalContinuation.Stop

    if step_limit_reached:
        return GoalContinuation.AutoResume

    if finish_called:
        return GoalContinuation.Stop

    if not had_tool_calls:
        return GoalContinuation.AutoResume

    return GoalContinuation.Stop


def record_tool_blocker(memory: TaskMemory, fingerprint: str) -> AgentEvent | None:
    goal = memory.session_goal
    if goal is None or goal.state != GoalState.Active:
        return None
    service = GoalService(goal)
    before = goal.state
    service.record_blocker(fingerprint)
    if goal.state != before:
        return make_goal_event(
            "goal_status",
            f"Goal blocked: {fingerprint}",
            goal=goal,
        )
    return None
