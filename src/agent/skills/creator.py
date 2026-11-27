from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from agent.config import get_settings
from agent.goal.models import GoalState
from agent.llm import LLMClient
from agent.memory import AgentEvent, TaskMemory
from agent.skills.registry import SkillRegistry, get_skill_registry
from agent.skills.writer import SKILL_NAME_RE, SkillWriteError, write_skill

SIMILAR_SKILL_SCORE_THRESHOLD = 6

_DRAFT_JSON_RE = re.compile(r"\{[\s\S]*\}")
_PERSIST_JSON_RE = re.compile(r"\{[\s\S]*\}")


@dataclass
class SkillDraft:
    name: str
    description: str
    body: str
    keywords: str | None = None


def count_tool_steps(memory: TaskMemory) -> int:
    return sum(1 for event in memory.events if event.type == "tool_call")


def count_tool_failure_events(memory: TaskMemory) -> int:
    return sum(
        1
        for event in memory.events
        if event.type == "tool_result" and not event.metadata.get("success", True)
    )


def total_tool_failure_count(memory: TaskMemory) -> int:
    return sum(memory.tool_failures.values())


def unique_tool_names(memory: TaskMemory) -> set[str]:
    names: set[str] = set()
    for event in memory.events:
        if event.type != "tool_call":
            continue
        names.add(event.content)
    return names


def last_event_type(memory: TaskMemory) -> str | None:
    if not memory.events:
        return None
    return memory.events[-1].type


def is_worth_auto_save(memory: TaskMemory) -> bool:
    settings = get_settings()
    if not settings.skills_auto_create:
        return False
    if memory.skill_saved:
        return False
    if last_event_type(memory) != "final":
        return False

    steps = count_tool_steps(memory)
    failure_events = count_tool_failure_events(memory)
    failure_count = total_tool_failure_count(memory)
    resume_count = 0
    goal_blocked = False
    if memory.session_goal is not None:
        resume_count = memory.session_goal.resume_count
        goal_blocked = memory.session_goal.state == GoalState.Blocked

    if steps < 2:
        return False

    if len(unique_tool_names(memory)) < settings.skills_auto_create_min_tools:
        return False

    if failure_count >= 2 or failure_events >= 2:
        return True

    if goal_blocked or resume_count >= 2:
        return True

    if steps >= settings.max_steps - 1 and settings.max_steps > 0:
        return True

    if steps >= settings.skills_auto_create_min_steps and failure_count >= 1:
        return True

    return False


def _first_user_goal(memory: TaskMemory) -> str:
    for message in memory.messages:
        if message.get("role") == "user":
            return str(message.get("content", "")).strip()
    return memory.title or ""


def _arg_brief(tool: str, args: dict[str, Any]) -> str:
    if tool in {"read_file", "write_file", "edit_file", "list_directory"}:
        return str(args.get("path", ""))
    if tool == "search_files":
        return str(args.get("pattern", ""))
    if tool == "run_command":
        return str(args.get("command", ""))[:80]
    if tool == "save_skill":
        return str(args.get("name", ""))
    if not args:
        return ""
    first = next(iter(args.items()))
    return f"{first[0]}={first[1]!r}"[:80]


def summarize_session(memory: TaskMemory) -> str:
    lines: list[str] = []
    goal = _first_user_goal(memory)
    if goal:
        lines.append(f"User goal: {goal}")

    if memory.loaded_skills:
        lines.append(f"Loaded skills: {', '.join(memory.loaded_skills)}")

    lines.append("Tool calls:")
    for event in memory.events:
        if event.type == "tool_call":
            args = event.metadata.get("arguments", {})
            if not isinstance(args, dict):
                args = {}
            brief = _arg_brief(event.content, args)
            line = f"  - {event.content}"
            if brief:
                line += f" ({brief})"
            lines.append(line)
        elif event.type == "tool_result" and not event.metadata.get("success", True):
            lines.append(f"  - FAILED: {_first_line(event.content)}")

    if memory.tool_failures:
        failures = ", ".join(f"{k} x{v}" for k, v in memory.tool_failures.items())
        lines.append(f"Tool failures: {failures}")

    for event in reversed(memory.events):
        if event.type == "final":
            lines.append(f"Final answer: {event.content[:500]}")
            break

    return "\n".join(lines)


def _first_line(content: str, max_len: int = 120) -> str:
    line = content.strip().splitlines()[0] if content.strip() else ""
    if len(line) > max_len:
        return line[: max_len - 3] + "..."
    return line


def similar_skill_exists(registry: SkillRegistry, draft: SkillDraft) -> bool:
    if registry.get(draft.name) is not None:
        return True
    match = registry.best_match(draft.description)
    if match is None:
        return False
    score = registry.match_score(draft.description, match)
    return score >= SIMILAR_SKILL_SCORE_THRESHOLD


def _parse_persist_decision(text: str) -> bool | None:
    match = _PERSIST_JSON_RE.search(text)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or "persist" not in data:
        return None
    return bool(data["persist"])


def _parse_skill_decision(text: str) -> tuple[bool, SkillDraft | None]:
    match = _DRAFT_JSON_RE.search(text)
    if not match:
        return False, None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return False, None
    if not isinstance(data, dict) or "persist" not in data:
        return False, None
    if not bool(data["persist"]):
        return False, None

    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    body = str(data.get("body", "")).strip()
    keywords = data.get("keywords")
    keywords_str = str(keywords).strip() if keywords else None

    if not SKILL_NAME_RE.match(name) or not description or not body:
        return False, None
    return True, SkillDraft(name=name, description=description, body=body, keywords=keywords_str)


def evaluate_and_draft_skill(llm: LLMClient, summary: str) -> tuple[bool, SkillDraft | None]:
    messages = [
        {
            "role": "system",
            "content": (
                "Decide if a completed agent session should be saved as a reusable skill. "
                "Say persist=true only for non-trivial problems with reusable steps and lessons. "
                "Say persist=false for routine one-off tasks, simple lookups, or trivial edits. "
                "When persist=true, include a full skill draft. "
                "Respond with JSON only, no markdown fences:\n"
                '{"persist": true, "name": "skill-id", "description": "one line", '
                '"body": "# Title\\n\\n1. step...", "keywords": "optional"}'
            ),
        },
        {
            "role": "user",
            "content": f"Session summary:\n{summary}",
        },
    ]
    try:
        response = llm.complete(messages)
    except RuntimeError:
        return False, None
    return _parse_skill_decision(response.get("content", ""))


def should_persist_skill(llm: LLMClient, summary: str) -> bool:
    messages = [
        {
            "role": "system",
            "content": (
                "Decide if a completed agent session should be saved as a reusable skill. "
                "Say persist=true only for non-trivial problems with reusable steps and lessons. "
                "Say persist=false for routine one-off tasks, simple lookups, or trivial edits. "
                'Respond with JSON only: {"persist": true} or {"persist": false}'
            ),
        },
        {
            "role": "user",
            "content": f"Session summary:\n{summary}",
        },
    ]
    try:
        response = llm.complete(messages)
    except RuntimeError:
        return False
    decision = _parse_persist_decision(response.get("content", ""))
    return decision is True


def _parse_draft_json(text: str) -> SkillDraft | None:
    match = _DRAFT_JSON_RE.search(text)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    body = str(data.get("body", "")).strip()
    keywords = data.get("keywords")
    keywords_str = str(keywords).strip() if keywords else None

    if not SKILL_NAME_RE.match(name) or not description or not body:
        return None
    return SkillDraft(name=name, description=description, body=body, keywords=keywords_str)


def draft_skill(llm: LLMClient, summary: str) -> SkillDraft | None:
    messages = [
        {
            "role": "system",
            "content": (
                "You extract reusable agent workflow skills from completed tasks. "
                "Respond with JSON only, no markdown fences:\n"
                '{"name": "skill-id", "description": "one line for matching", '
                '"body": "# Title\\n\\n1. step...", "keywords": "optional, comma-separated"}'
            ),
        },
        {
            "role": "user",
            "content": (
                "Create a skill others can follow for similar tasks.\n"
                "name: lowercase with hyphens/underscores\n"
                "description: when to use this skill (one sentence)\n"
                "body: markdown steps, pitfalls, which tools to use\n\n"
                f"Session summary:\n{summary}"
            ),
        },
    ]
    try:
        response = llm.complete(messages)
    except RuntimeError:
        return None
    return _parse_draft_json(response.get("content", ""))


def draft_auto_skill(memory: TaskMemory, llm: LLMClient) -> SkillDraft | None:
    if not is_worth_auto_save(memory):
        return None

    summary = summarize_session(memory)
    persist, draft = evaluate_and_draft_skill(llm, summary)
    if not persist or draft is None:
        return None

    registry = get_skill_registry()
    if similar_skill_exists(registry, draft):
        return None
    return draft


def persist_skill_draft(draft: SkillDraft, memory: TaskMemory) -> AgentEvent | None:
    settings = get_settings()
    workspace = settings.resolve_workspace()
    try:
        path = write_skill(
            draft.name,
            draft.description,
            draft.body,
            workspace=workspace,
            keywords=draft.keywords,
        )
    except SkillWriteError:
        return None

    memory.skill_saved = draft.name
    from agent.i18n.messages import agent_msg, locale_from_mem

    return AgentEvent(
        type="skill_created",
        content=agent_msg("skill_saved", locale_from_mem(memory), name=draft.name),
        metadata={"name": draft.name, "path": str(path), "auto": True},
    )


def maybe_auto_create_skill(memory: TaskMemory, llm: LLMClient) -> AgentEvent | None:
    draft = draft_auto_skill(memory, llm)
    if draft is None:
        return None
    return persist_skill_draft(draft, memory)
