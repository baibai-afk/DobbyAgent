"""Progress-nudging helpers split out of ``agent.loop``.

These are the "the run is going nowhere" rules: repeated failures, delegation
hints, and the system-prompt refresh that keeps recalled context current.  They
are plain functions over ``TaskMemory`` — no ``AgentLoop`` state — so they live
here instead of inside the already large loop module.

``agent.loop`` re-exports every name below, so ``from agent.loop import ...``
keeps working.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING

from agent.config import get_settings
from agent.i18n.messages import agent_msg, locale_from_mem
from agent.memory import AgentEvent, TaskMemory
from agent.prompts import build_system_prompt
from agent.task_complexity import effective_bool
from agent.tools.base import ToolRegistry

from agent.loop_support import (
    _final_content,
    _has_pending_execution,
    _latest_user_goal,
    _recall_include_l2,
    _step_had_failure,
)

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids a circular import
    from agent.loop import AgentLoop
    from agent.llm import LLMClient

logger = logging.getLogger(__name__)

# Consecutive no-progress steps before escalating. Kept here with the code that
# reads them; agent.loop re-exports all three.
STUCK_WARN_STEPS = 3
STUCK_REPORT_STEPS = 6
STUCK_ABORT_STEPS = 9


def _stuck_nudge(kind: str, count: int) -> str:
    if kind == "report":
        return (
            f"[stuck] {count} consecutive steps produced no successful tool call. "
            "Stop retrying the same approach. Either switch to a fundamentally different "
            "strategy now, or call finish_task explaining exactly what you tried, what failed, "
            "and what you need from the user to continue."
        )
    return (
        f"[stuck] The last {count} steps made no measurable progress (failures, no successes). "
        "Change your approach: re-read the relevant files, pick different arguments or a "
        "different tool, and avoid repeating the same failing call."
    )


def _stuck_report_body(mem: TaskMemory, step: int) -> str:
    """Build a blocker report so a stuck run never ends in silence."""

    loc = locale_from_mem(mem)
    failed: list[str] = []
    succeeded: list[str] = []
    for event in mem.events:
        if event.type != "tool_result":
            continue
        tool = str((event.metadata or {}).get("tool") or "tool")
        if (event.metadata or {}).get("success"):
            succeeded.append(tool)
        else:
            failed.append(
                f"{tool}: {event.content.strip().splitlines()[0][:160] if event.content.strip() else 'failed'}"
            )
    goal = _latest_user_goal(mem)
    if loc == "zh":
        lines = [
            agent_msg("stuck_abort", loc, count=mem.stuck_steps),
            "",
            f"任务目标：{goal or '（未记录）'}",
            f"已尝试的工具：{', '.join(dict.fromkeys(succeeded + [f.split(':', 1)[0] for f in failed])) or '无'}",
        ]
        if failed:
            lines.append("")
            lines.append("最近的失败：")
            lines.extend(f"- {item}" for item in dict.fromkeys(failed[-5:]))
        lines.append("")
        lines.append("需要你确认：是否调整目标或提供缺失的信息（凭据、路径、期望输出）？")
        return "\n".join(lines)
    lines = [
        agent_msg("stuck_abort", loc, count=mem.stuck_steps),
        "",
        f"Goal: {goal or '(not recorded)'}",
        f"Tools attempted: {', '.join(dict.fromkeys(succeeded + [f.split(':', 1)[0] for f in failed])) or 'none'}",
    ]
    if failed:
        lines.append("")
        lines.append("Most recent failures:")
        lines.extend(f"- {item}" for item in dict.fromkeys(failed[-5:]))
    lines.append("")
    lines.append(
        "Next step needs your input: adjust the goal, or provide what is missing "
        "(credentials, paths, expected output)."
    )
    return "\n".join(lines)


def _maybe_report_stuck(
    mem: TaskMemory,
    step: int,
    goal: str,
    registry: ToolRegistry | None,
) -> Iterator[AgentEvent]:
    """Escalate when consecutive steps make no progress, so runs never die silently."""
    if mem.subagent_depth > 0 or mem.stuck_aborted:
        return
    from agent.reasoning.observe import build_step_observation

    try:
        observation = build_step_observation(mem, step)
    except Exception:  # noqa: BLE001 - diagnostics must never break the loop
        logger.debug("_maybe_report_stuck suppressed exception", exc_info=True)
        return None
    if observation.failures > 0 and observation.successes == 0:
        mem.stuck_steps += 1
    else:
        mem.stuck_steps = 0
        return

    loc = locale_from_mem(mem)

    if mem.stuck_steps >= STUCK_ABORT_STEPS:
        mem.stuck_aborted = True
        abort_event = AgentEvent(
            type="status",
            content=agent_msg("stuck_abort", loc, count=mem.stuck_steps),
            metadata={"phase": "stuck", "step": step, "aborted": True},
        )
        mem.record_event(abort_event)
        yield abort_event
        final_event = AgentEvent(
            type="final",
            content=_final_content(mem, _stuck_report_body(mem, step)),
            metadata={"step": step, "via": "stuck_report"},
        )
        mem.record_event(final_event)
        yield final_event
        return

    if mem.stuck_steps >= STUCK_REPORT_STEPS and mem.stuck_reports < 2:
        mem.stuck_reports += 1
        nudge = _stuck_nudge("report", mem.stuck_steps)
        mem.add_user_message(nudge, internal=True)
        event = AgentEvent(
            type="status",
            content=agent_msg("stuck_report", loc, count=mem.stuck_steps),
            metadata={"phase": "stuck", "step": step, "reports": mem.stuck_reports},
        )
        mem.record_event(event)
        yield event
        if registry is not None:
            _refresh_system_prompt(mem, registry, goal=goal or None)
        return

    if mem.stuck_steps >= STUCK_WARN_STEPS and mem.stuck_steps % STUCK_WARN_STEPS == 0:
        nudge = _stuck_nudge("warn", mem.stuck_steps)
        mem.add_user_message(nudge, internal=True)
        event = AgentEvent(
            type="status",
            content=agent_msg("stuck_warn", loc, count=mem.stuck_steps),
            metadata={"phase": "stuck", "step": step},
        )
        mem.record_event(event)
        yield event
        if registry is not None:
            _refresh_system_prompt(mem, registry, goal=goal or None)


def _after_act_step(
    mem: TaskMemory,
    step: int,
    goal: str,
    registry: ToolRegistry,
    llm: LLMClient,
    loop: AgentLoop | None = None,
) -> Iterator[bool]:
    if loop is not None:
        yield from loop._maybe_emit_deferred_plan(mem, goal)
    err = _step_had_failure(mem, step)
    settings = get_settings()
    yield from _maybe_report_stuck(mem, step, goal, registry)
    if settings.plan_fast_exec and _has_pending_execution(mem) and not err:
        mem.last_observation = ""
        return err
    if effective_bool(mem, "paor_enabled") and (
        effective_bool(mem, "reflection_enabled") or effective_bool(mem, "replan_enabled")
    ):
        from agent.reasoning.paor import run_post_act_paor

        yield from run_post_act_paor(mem, step, goal, registry, llm)
        _refresh_system_prompt(mem, registry, goal=goal)
    return err


def _delegation_hint_already_sent(mem: TaskMemory) -> bool:
    return any(
        event.type == "status" and (event.metadata or {}).get("phase") == "delegate_hint"
        for event in mem.events
    )


def _should_nudge_subagent_delegation(mem: TaskMemory, goal: str) -> bool:
    settings = get_settings()
    if not settings.multi_agent_enabled or mem.subagent_depth > 0:
        return False
    from agent.tools.schema_selector import prefers_subagent_delegation

    return prefers_subagent_delegation(
        goal,
        has_active_plan=bool(mem.subtasks or mem.plan_nodes),
        has_session_goal=mem.session_goal is not None,
    )


def _refresh_system_prompt(
    mem: TaskMemory,
    registry: ToolRegistry,
    subtasks: list[str] | None = None,
    *,
    goal: str | None = None,
) -> None:
    from agent.prompts.client_context import format_client_context_block

    settings = get_settings()
    recall = mem.recall_context_cache
    if goal and (
        effective_bool(mem, "memory_auto_recall")
        or settings.rag_auto_recall
        or effective_bool(mem, "lessons_auto_recall")
        or settings.memory_tiered_recall_enabled
    ):
        if goal != mem.last_recall_goal:
            from agent.recall_context import build_recall_context

            recall = build_recall_context(
                goal=goal,
                memory=mem,
                include_l2=_recall_include_l2(mem),
            )
            mem.recall_context_cache = recall
            mem.last_recall_goal = goal

    if mem.messages and mem.messages[0].get("role") == "system":
        mem.messages[0]["content"] = build_system_prompt(
            subtasks or mem.subtasks or None,
            registry=registry,
            loaded_skills=mem.loaded_skills,
            session_goal=mem.session_goal,
            recall_context=recall or None,
            plan_nodes=mem.plan_nodes or None,
            plan_reasoning=mem.plan_reasoning,
            plan_total_steps=mem.plan_total_steps,
            reflection_snippet=mem.reflection_snippet or None,
            observation_snippet=mem.last_observation or None,
            prompt_profile=mem.prompt_profile,
            output_format=mem.output_format,
            client_context=format_client_context_block(mem.client_context),
        )
