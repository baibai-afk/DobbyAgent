from __future__ import annotations

from dataclasses import dataclass, field

from agent.config import get_settings
from agent.memory import TaskMemory


@dataclass
class StepObservation:
    step: int
    tool_calls: int = 0
    successes: int = 0
    failures: int = 0
    tool_names: list[str] = field(default_factory=list)
    failure_summaries: list[str] = field(default_factory=list)
    success_summaries: list[str] = field(default_factory=list)
    active_plan_node: str | None = None
    active_subtask: str | None = None
    goal_status: str | None = None
    had_tools: bool = False
    thought_only: bool = False


def _truncate(text: str, max_chars: int) -> str:
    stripped = text.strip()
    if len(stripped) <= max_chars:
        return stripped
    return stripped[: max_chars - 3] + "..."


def build_step_observation(mem: TaskMemory, step: int) -> StepObservation:
    settings = get_settings()
    max_chars = min(settings.tool_result_max_chars, 200)
    obs = StepObservation(step=step)

    for event in mem.events:
        if event.type == "tool_call" and event.metadata.get("step") == step:
            obs.tool_calls += 1
            name = str(event.content or event.metadata.get("tool", ""))
            if name and name not in obs.tool_names:
                obs.tool_names.append(name)
        if event.type == "tool_result" and event.metadata.get("step") == step:
            obs.had_tools = True
            tool = str(event.metadata.get("tool", "tool"))
            success = bool(event.metadata.get("success", True))
            snippet = _truncate(event.content, max_chars)
            if success:
                obs.successes += 1
                if len(obs.success_summaries) < 2:
                    obs.success_summaries.append(f"{tool}: {snippet}")
            else:
                obs.failures += 1
                obs.failure_summaries.append(f"{tool}: {snippet}")

    if obs.tool_calls == 0:
        for event in mem.events:
            if event.type == "thought" and event.metadata.get("step") == step:
                obs.thought_only = True
                break

    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            obs.active_plan_node = f"{active[0].id}: {active[0].task}"
    elif mem.subtasks:
        idx = min(max(step - 1, 0), len(mem.subtasks) - 1)
        obs.active_subtask = mem.subtasks[idx]

    if mem.session_goal is not None:
        obs.goal_status = mem.session_goal.state.value

    return obs


def format_observation_for_prompt(obs: StepObservation, *, max_chars: int = 200) -> str:
    parts: list[str] = [f"Step {obs.step} observation:"]
    if obs.had_tools:
        parts.append(
            f"tools={obs.tool_calls} ok={obs.successes} fail={obs.failures}"
        )
        if obs.tool_names:
            parts.append(f"called: {', '.join(obs.tool_names[:6])}")
        for item in obs.failure_summaries[:2]:
            parts.append(f"FAIL {item}")
        for item in obs.success_summaries[:1]:
            parts.append(f"OK {item}")
    elif obs.thought_only:
        parts.append("thought-only step (no tools)")
    else:
        parts.append("no tool activity recorded")

    if obs.active_plan_node:
        parts.append(f"plan focus: {obs.active_plan_node}")
    elif obs.active_subtask:
        parts.append(f"subtask: {_truncate(obs.active_subtask, 80)}")
    if obs.goal_status:
        parts.append(f"goal: {obs.goal_status}")

    text = " | ".join(parts)
    return _truncate(text, max_chars)


def format_observation_event(obs: StepObservation, locale: str = "en") -> str:
    """One-line, user-facing summary of a step observation (localized)."""
    from agent.i18n.messages import agent_msg

    if obs.had_tools:
        return agent_msg(
            "observe_tools",
            locale,
            step=obs.step,
            ok=obs.successes,
            fail=obs.failures,
            tools=", ".join(obs.tool_names[:4]) or agent_msg("observe_tools_generic", locale),
        )
    if obs.thought_only:
        return agent_msg("observe_thought_only", locale, step=obs.step)
    return agent_msg("observe_no_tools", locale, step=obs.step)
