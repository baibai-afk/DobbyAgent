from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from agent.config import get_settings
from agent.reasoning.observe import StepObservation, format_observation_for_prompt

if TYPE_CHECKING:
    from agent.llm import LLMClient
    from agent.memory import TaskMemory


@dataclass
class ReflectionVerdict:
    action: str  # continue | replan_incremental | replan_full | blocked
    summary: str = ""
    reason: str = ""


def step_failures(mem: object, step: int) -> list[str]:
    from agent.memory import TaskMemory

    if not isinstance(mem, TaskMemory):
        return []
    failures: list[str] = []
    for event in mem.events:
        if event.type != "tool_result":
            continue
        if event.metadata.get("step") != step:
            continue
        if event.metadata.get("success", True):
            continue
        tool = str(event.metadata.get("tool", "tool"))
        output = event.content.strip()
        if len(output) > 160:
            output = output[:157] + "..."
        failures.append(f"{tool}: {output}")
    return failures


def build_reflection_prompt(*, step: int, failures: list[str]) -> str | None:
    settings = get_settings()
    if not settings.reflection_enabled or not failures:
        return None
    joined = "; ".join(failures[:3])
    return (
        f"Reflection (step {step}): previous tool call(s) failed — {joined}. "
        "Analyze the root cause, change strategy, and avoid repeating the same failing call."
    )


def build_reflection_llm_prompt(*, failures: list[str], observation: StepObservation | None = None) -> str:
    joined = "\n".join(f"- {item}" for item in failures[:5])
    obs_line = ""
    if observation is not None:
        obs_line = f"\nObservation:\n{format_observation_for_prompt(observation, max_chars=400)}\n"
    return (
        "Assess progress and respond with JSON only: "
        '{"action":"continue|replan_incremental|replan_full|blocked",'
        '"summary":"2-3 sentences","reason":"short trigger"}.\n'
        f"{obs_line}"
        f"Failures:\n{joined}"
    )


def _consecutive_failure_steps(mem: TaskMemory, through_step: int) -> int:
    count = 0
    for step in range(through_step, 0, -1):
        if not step_failures(mem, step) and not _step_had_failure(mem, step):
            break
        if _step_had_failure(mem, step):
            count += 1
    return count


def _step_had_failure(mem: TaskMemory, step: int) -> bool:
    return any(
        event.type == "tool_result"
        and event.metadata.get("step") == step
        and not event.metadata.get("success", True)
        for event in mem.events
    )


def _heuristic_verdict(
    mem: TaskMemory,
    observation: StepObservation,
    *,
    step: int,
) -> ReflectionVerdict:
    settings = get_settings()
    failures = step_failures(mem, step)

    if failures:
        summary = build_reflection_prompt(step=step, failures=failures) or (
            f"Reflection (step {step}): tool failures detected."
        )
        consecutive = _consecutive_failure_steps(mem, step)
        if settings.replan_enabled and consecutive >= settings.replan_failure_threshold:
            return ReflectionVerdict(
                action="replan_incremental",
                summary=summary,
                reason=f"consecutive_failures={consecutive}",
            )
        blocked_tools = [
            name for name, count in mem.tool_failures.items() if count >= 2
        ]
        if settings.replan_enabled and blocked_tools:
            return ReflectionVerdict(
                action="replan_incremental",
                summary=summary,
                reason=f"blocked_tools={','.join(blocked_tools[:3])}",
            )
        return ReflectionVerdict(
            action="continue",
            summary=summary,
            reason="failures_present",
        )

    if observation.successes and not observation.failures:
        progress = f"Reflection (step {step}): step completed successfully."
        if observation.active_plan_node:
            progress += f" Active plan: {observation.active_plan_node}."
        return ReflectionVerdict(action="continue", summary=progress, reason="success")

    if observation.thought_only:
        return ReflectionVerdict(
            action="continue",
            summary=f"Reflection (step {step}): model responded without tools.",
            reason="thought_only",
        )

    return ReflectionVerdict(
        action="continue",
        summary=f"Reflection (step {step}): proceeding.",
        reason="default",
    )


def _parse_llm_verdict(content: str) -> ReflectionVerdict | None:
    stripped = content.strip()
    match = re.search(r"\{[\s\S]*\}", stripped)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    action = str(data.get("action", "continue")).strip()
    if action not in {"continue", "replan_incremental", "replan_full", "blocked"}:
        action = "continue"
    return ReflectionVerdict(
        action=action,
        summary=str(data.get("summary", "")).strip(),
        reason=str(data.get("reason", "")).strip(),
    )


def assess_step(
    observation: StepObservation,
    mem: TaskMemory,
    *,
    step: int,
    llm: LLMClient | None = None,
) -> ReflectionVerdict | None:
    settings = get_settings()
    if not settings.reflection_enabled:
        return None

    if settings.reflection_llm_enabled and llm is not None:
        failures = step_failures(mem, step)
        try:
            response = llm.complete([
                {"role": "system", "content": "You are a concise planning assistant."},
                {
                    "role": "user",
                    "content": build_reflection_llm_prompt(
                        failures=failures or ["(no tool failures)"],
                        observation=observation,
                    ),
                },
            ])
            parsed = _parse_llm_verdict(str(response.get("content", "")))
            if parsed is not None:
                if not parsed.summary:
                    parsed.summary = f"Reflection (step {step}): {parsed.reason or parsed.action}"
                return parsed
        except RuntimeError:
            pass

    return _heuristic_verdict(mem, observation, step=step)
