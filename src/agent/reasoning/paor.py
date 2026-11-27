from __future__ import annotations

from collections.abc import Iterator
from enum import Enum
from typing import TYPE_CHECKING

from agent.config import get_settings
from agent.task_complexity import effective_bool
from agent.memory import AgentEvent

if TYPE_CHECKING:
    from agent.llm import LLMClient
    from agent.memory import TaskMemory
    from agent.tools.base import ToolRegistry


class LoopPhase(str, Enum):
    PLAN = "plan"
    ACT = "act"
    OBSERVE = "observe"
    REFLECT = "reflect"
    REPLAN = "replan"


def should_run_paor(settings, mem: TaskMemory | None = None) -> bool:
    return effective_bool(mem, "paor_enabled")


def next_phases_after_act(settings, mem: TaskMemory | None = None) -> list[LoopPhase]:
    phases = [LoopPhase.OBSERVE]
    if effective_bool(mem, "reflection_enabled"):
        phases.append(LoopPhase.REFLECT)
    return phases


def run_post_act_paor(
    mem: TaskMemory,
    step: int,
    goal: str,
    registry: ToolRegistry,
    llm: LLMClient,
) -> Iterator[AgentEvent]:
    from agent.reasoning.observe import (
        build_step_observation,
        format_observation_event,
        format_observation_for_prompt,
    )
    from agent.reasoning.reflect import assess_step
    from agent.reasoning.replan import replan_full, replan_incremental

    settings = get_settings()
    if not should_run_paor(settings, mem):
        return

    from agent.i18n.messages import agent_msg, locale_from_mem

    loc = locale_from_mem(mem)
    observation = build_step_observation(mem, step)
    mem.loop_phase = LoopPhase.OBSERVE.value
    obs_text = format_observation_for_prompt(observation)
    mem.last_observation = obs_text
    observe_event = AgentEvent(
        type="observe",
        content=format_observation_event(observation, loc),
        metadata={"step": step, "phase": LoopPhase.OBSERVE.value},
    )
    mem.record_event(observe_event)
    yield observe_event

    if effective_bool(mem, "reflection_enabled") and settings.reflection_llm_enabled:
        yield AgentEvent(
            type="status",
            content=agent_msg("reflect_running", loc),
            metadata={"phase": "reflect", "step": step, "transient": True},
        )

    verdict = assess_step(observation, mem, step=step, llm=llm)
    if verdict is not None:
        mem.loop_phase = LoopPhase.REFLECT.value
        mem.reflection_snippet = verdict.summary
        mem.last_reflection = verdict.summary
        reflect_event = AgentEvent(
            type="reflect",
            content=verdict.summary,
            metadata={
                "step": step,
                "phase": LoopPhase.REFLECT.value,
                "action": verdict.action,
                "reason": verdict.reason,
            },
        )
        mem.record_event(reflect_event)
        yield reflect_event

        if effective_bool(mem, "replan_enabled") and verdict.action in {"replan_incremental", "replan_full"}:
            mem.loop_phase = LoopPhase.REPLAN.value
            result = None
            if verdict.action == "replan_full":
                result = replan_full(goal, mem, observation, verdict, llm)
            if result is None and verdict.action in {"replan_incremental", "replan_full"}:
                result = replan_incremental(mem, verdict, observation)
            if result is not None:
                replan_event = AgentEvent(
                    type="replan",
                    content=result.message,
                    metadata={
                        "step": step,
                        "phase": LoopPhase.REPLAN.value,
                        "mode": result.mode,
                        "added_nodes": result.added_nodes,
                        **result.metadata,
                    },
                )
                mem.record_event(replan_event)
                yield replan_event
    else:
        mem.reflection_snippet = ""

    mem.loop_phase = LoopPhase.ACT.value

