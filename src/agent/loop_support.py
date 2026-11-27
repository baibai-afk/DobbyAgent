"""Module-level helpers for :mod:`agent.loop`.

These read the task memory and decide/format things: step labels, gating
questions ("is this work actually finished?"), and plain-text answer handling.
They used to sit inside the (very long) ``agent.loop`` module; moving them out
keeps the loop body readable. ``agent.loop`` re-exports every name below, so
existing imports such as ``from agent.loop import _final_content`` keep working.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from agent.config import get_settings
from agent.goal.models import GoalState
from agent.memory import TaskMemory
from agent.prompts import FINAL_ANSWER_PREFIX


def _final_content(mem: TaskMemory, text: str) -> str:
    settings = get_settings()
    if settings.guardrails_enabled and settings.guardrails_block_output:
        from agent.security.audit import log_guardrail_block
        from agent.security.guardrails import check_output

        result = check_output(text)
        if not result.allowed:
            log_guardrail_block(layer=result.layer, reason=result.reason, session_id=mem.session_id)
            return f"Output blocked by guardrails: {result.reason}"

    from agent.output.engine import format_final_answer, resolve_output_format

    fmt = resolve_output_format(mem.output_format or settings.output_format, text)
    if fmt != "markdown":
        title = _latest_user_goal(mem) or "Result"
        return format_final_answer(text, fmt=fmt, title=title)
    return text


def _iter_steps(start_step: int, max_steps: int) -> Iterator[int]:
    if max_steps <= 0:
        step = start_step
        while True:
            yield step
            step += 1
    else:
        yield from range(start_step, max_steps + 1)


def _profile_score(mem: TaskMemory) -> int:
    """Complexity score from the task profile, or 0 when profiling is off."""
    profile = mem.execution_profile
    if profile is None:
        return 0
    return int(getattr(profile, "score", 0) or 0)


def _step_label(step: int, max_steps: int) -> str:
    if max_steps <= 0:
        return f"step {step}"
    return f"step {step}/{max_steps}"


def _step_status_metadata(
    mem: TaskMemory,
    step: int,
    max_steps: int,
    **extra: Any,
) -> dict[str, Any]:
    meta: dict[str, Any] = {"step": step, "max_steps": max_steps if max_steps > 0 else None, **extra}
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            node = active[0]
            meta["plan_node_id"] = node.id
            meta["plan_node_task"] = node.task
            meta["subtask"] = node.task
            meta["subtask_index"] = mem.plan_nodes.index(node) + 1
            meta["subtask_total"] = len(mem.plan_nodes)
            return meta
    if mem.subtasks:
        meta["subtask_index"] = (mem.plan_total_steps or len(mem.subtasks)) - len(mem.subtasks) + 1
        meta["subtask_total"] = mem.plan_total_steps or len(mem.subtasks)
        meta["subtask"] = mem.subtasks[0]
    return meta


def _step_status_content(
    mem: TaskMemory,
    step: int,
    max_steps: int,
    *,
    phase: str,
    tool: str | None = None,
) -> str:
    from agent.i18n.messages import agent_msg, locale_from_mem, step_label, tool_label

    loc = locale_from_mem(mem)
    prefix = ""
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            node = active[0]
            task = node.task
            if len(task) > 36:
                task = task[:33] + "..."
            prefix = agent_msg("plan_prefix", loc, node_id=node.id, task=task)
    elif mem.subtasks:
        task = mem.subtasks[0]
        if len(task) > 36:
            task = task[:33] + "..."
        idx = (mem.plan_total_steps or len(mem.subtasks)) - len(mem.subtasks) + 1
        total = mem.plan_total_steps or len(mem.subtasks)
        prefix = agent_msg("subtask_prefix", loc, index=idx, total=total, task=task)
    label = step_label(step, max_steps, loc)
    if phase == "tool" and tool:
        return agent_msg(
            "step_tool",
            loc,
            prefix=prefix,
            tool=tool_label(tool or "", loc),
            label=label,
        )
    if phase == "act":
        return agent_msg("step_act", loc, prefix=prefix, label=label)
    if phase == "observe":
        return agent_msg("step_observe", loc, prefix=prefix, label=label)
    if phase == "reflect":
        return agent_msg("step_reflect", loc, prefix=prefix, label=label)
    if phase == "replan":
        return agent_msg("step_replan", loc, prefix=prefix, label=label)
    return agent_msg("step_generic", loc, prefix=prefix, label=label)


def _recent_tool_names(mem: TaskMemory, limit: int = 6) -> list[str]:
    names: list[str] = []
    for event in reversed(mem.events):
        if event.type != "tool_call":
            continue
        name = str(event.content or event.metadata.get("tool", ""))
        if name:
            names.append(name)
        if len(names) >= limit:
            break
    return names


_SIMPLE_QA_HINTS = re.compile(
    r"(?:"
    r"\b(what|why|how|who|when|where|explain|meaning|difference|define)\b"
    r"|[？?]"
    r"|什么是|为什么|怎么|如何|谁是|何时|哪里|解释一下|是什么意思|有什么区别"
    r")",
    re.I,
)


def _looks_like_simple_qa(goal: str) -> bool:
    text = (goal or "").strip()
    if not text or len(text) > 240:
        return False
    from agent.tools.schema_selector import CODE_EDIT_VERBS, CODE_KEYWORDS, CODE_PATH_HINTS

    if CODE_KEYWORDS.search(text) or CODE_PATH_HINTS.search(text) or CODE_EDIT_VERBS.search(text):
        return False
    return bool(_SIMPLE_QA_HINTS.search(text))


def _is_cancelled(mem: TaskMemory) -> bool:
    event = mem.cancel_event
    return event is not None and event.is_set()


def _was_interrupted(mem: TaskMemory) -> bool:
    return bool(mem.events) and mem.events[-1].type == "interrupted"


def _step_had_failure(mem: TaskMemory, step: int) -> bool:
    return any(
        event.type == "tool_result"
        and event.metadata.get("step") == step
        and not event.metadata.get("success", True)
        for event in mem.events
    )


def _should_refresh_last_user_message(last_content: str, full_goal: str) -> bool:
    """True when the new goal is a retry/enrichment of the same user turn."""
    last = last_content.strip()
    goal = full_goal.strip()
    if last == goal:
        return True
    if goal.startswith(last) and len(goal) > len(last):
        suffix = goal[len(last) :]
        if suffix.startswith("\n\n"):
            return True
    return False


def _recall_include_l2(mem: TaskMemory) -> bool:
    settings = get_settings()
    if not settings.memory_recall_new_sessions:
        user_turns = sum(1 for msg in mem.messages if msg.get("role") == "user")
        if user_turns <= 1:
            return False
    return True


def _step_failures(mem: TaskMemory, step: int) -> list[str]:
    from agent.reasoning.reflect import step_failures

    return step_failures(mem, step)


def _should_finalize_task(mem: TaskMemory) -> bool:
    if mem.subagent_depth > 0:
        return not _has_incomplete_work(mem)
    if _has_incomplete_work(mem):
        return False
    goal = mem.session_goal
    if goal is not None and goal.state == GoalState.Active:
        return goal.complete_requested
    return True


def _has_incomplete_work(mem: TaskMemory) -> bool:
    if _has_pending_execution(mem):
        return True
    goal = mem.session_goal
    if goal is not None and goal.state == GoalState.Active and not goal.complete_requested:
        return True
    return False


def _had_tool_activity(mem: TaskMemory) -> bool:
    return any(event.type == "tool_call" for event in mem.events)


def _should_continue_after_text(mem: TaskMemory) -> bool:
    if _has_incomplete_work(mem):
        return True
    return _had_tool_activity(mem) and mem.get_final_answer() is None


def _plan_current_task(mem: TaskMemory) -> str:
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            return active[0].task
    if mem.subtasks:
        return mem.subtasks[0]
    return ""


def _latest_user_goal(mem: TaskMemory) -> str:
    """Most recent *real* user message — internal nudges are skipped on purpose."""
    from agent.memory import is_internal_user_message

    fallback = ""
    for message in reversed(mem.messages):
        if message.get("role") != "user":
            continue
        content = str(message.get("content", ""))
        if is_internal_user_message(content):
            if not fallback:
                fallback = content
            continue
        return content
    return fallback


def _is_final_answer(content: str) -> bool:
    return content.strip().startswith(FINAL_ANSWER_PREFIX)


def _extract_final_answer(content: str) -> str:
    text = content.strip()
    if text.startswith(FINAL_ANSWER_PREFIX):
        return text[len(FINAL_ANSWER_PREFIX) :].strip()
    return text


def _has_pending_execution(mem: TaskMemory) -> bool:
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes, ready_nodes

        if active_nodes(mem.plan_nodes) or ready_nodes(mem.plan_nodes):
            return True
        return any(n.status not in ("done", "skipped") for n in mem.plan_nodes)
    if mem.subtasks:
        return True
    return False


def _text_answer_body(content: str) -> str:
    text = content.strip()
    if _is_final_answer(text):
        return _extract_final_answer(text)
    return text


def _should_stop_with_goal(mem: TaskMemory, *, complete: bool) -> bool:
    if mem.subagent_depth > 0:
        return True
    goal = mem.session_goal
    if goal is None or goal.state != GoalState.Active:
        return True
    if complete and goal.complete_requested:
        return True
    return False
