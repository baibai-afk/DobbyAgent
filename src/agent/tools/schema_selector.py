from __future__ import annotations

import re
from typing import Any

from agent.config import get_settings
from agent.tools.base import ToolRegistry

CORE_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "finish_task",
    "complete_plan_step",
    "ask_user",
})

CODE_TOOLS = frozenset({
    "write_file",
    "edit_file",
    "run_command",
    "run_python",
})

WEB_TOOLS = frozenset({
    "web_search",
    "extract_page",
    "browser_navigate",
    "browser_screenshot",
    "browser_extract",
    "browser_close",
    "browser_click",
    "browser_type",
    "analyze_image",
    "collaborative_reason",
    "generate_image",
    "text_to_speech",
})

SKILL_TOOLS = frozenset({"list_skills", "load_skill", "save_skill"})
SCHEDULE_TOOLS = frozenset({"create_schedule", "list_schedules", "remove_schedule"})
SPAWN_TOOLS = frozenset({"spawn_subagent", "spawn_subagents"})
GOAL_TOOLS = frozenset({"update_goal"})
OPTIONAL_TOOLS = frozenset({
    "semantic_search",
    "read_memory",
    "update_memory",
    "list_templates",
    "apply_template",
})
MATH_TOOLS = frozenset({"calculate", "calculate_stats"})
SQLITE_TOOLS = frozenset({"query_sqlite", "execute_sqlite"})
SPREADSHEET_TOOLS = frozenset({"write_spreadsheet"})

CODE_KEYWORDS = re.compile(
    r"\b(fix|implement|edit|write|code|refactor|bug|test|pytest|build)\b",
    re.I,
)
RESEARCH_KEYWORDS = re.compile(
    r"\b(search|find|research|browse|read|explore|investigate|summarize|report)\b",
    re.I,
)
SCHEDULE_KEYWORDS = re.compile(r"\b(schedule|cron|daily|weekly|recurring|automate)\b", re.I)
RAG_KEYWORDS = re.compile(r"\b(documentation|docs|semantic|meaning|explain)\b", re.I)
MEMORY_KEYWORDS = re.compile(r"\b(remember|memory|preference|convention)\b", re.I)
TEMPLATE_KEYWORDS = re.compile(r"\b(template|pack|import)\b", re.I)
MATH_KEYWORDS = re.compile(r"\b(calculate|math|average|mean|median|statistics|sum|sqrt)\b", re.I)
SQL_KEYWORDS = re.compile(r"\b(sql|sqlite|database|query|select|table)\b", re.I)
SPREADSHEET_KEYWORDS = re.compile(r"\b(excel|xlsx|csv|spreadsheet|worksheet)\b", re.I)


def select_tool_names(
    *,
    registry: ToolRegistry,
    step: int,
    goal: str,
    loaded_skills: list[str],
    recent_tool_names: list[str],
    subagent_depth: int,
    has_session_goal: bool,
    has_active_plan: bool = False,
) -> frozenset[str]:
    settings = get_settings()
    available = {tool.name for tool in registry.list_tools()}
    selected: set[str] = set(CORE_TOOLS & available)

    if has_active_plan and "complete_plan_step" in available:
        selected.add("complete_plan_step")

    if has_session_goal:
        selected.update(GOAL_TOOLS & available)

    if loaded_skills:
        selected.update(SKILL_TOOLS & available)

    goal_text = goal or ""
    if CODE_KEYWORDS.search(goal_text) or step > 1 and any(n in CODE_TOOLS for n in recent_tool_names):
        selected.update(CODE_TOOLS & available)

    if RESEARCH_KEYWORDS.search(goal_text) or any(n in WEB_TOOLS for n in recent_tool_names):
        if settings.web_search_enabled or settings.browser_enabled:
            selected.update(WEB_TOOLS & available)

    if SCHEDULE_KEYWORDS.search(goal_text) and settings.schedule_enabled:
        selected.update(SCHEDULE_TOOLS & available)

    if settings.multi_agent_enabled and subagent_depth == 0:
        selected.update(SPAWN_TOOLS & available)

    if settings.rag_enabled and (RAG_KEYWORDS.search(goal_text) or "semantic_search" in recent_tool_names):
        selected.add("semantic_search")

    if settings.cross_memory_enabled and MEMORY_KEYWORDS.search(goal_text):
        selected.update({"read_memory", "update_memory"} & available)

    if settings.templates_enabled and TEMPLATE_KEYWORDS.search(goal_text):
        selected.update({"list_templates", "apply_template"} & available)

    if settings.math_tools_enabled and MATH_KEYWORDS.search(goal_text):
        selected.update(MATH_TOOLS & available)

    if settings.sqlite_tools_enabled and SQL_KEYWORDS.search(goal_text):
        selected.update(SQLITE_TOOLS & available)

    if SPREADSHEET_KEYWORDS.search(goal_text):
        selected.update(SPREADSHEET_TOOLS & available)

    mcp_tools = sorted(name for name in available if name.startswith("mcp_"))
    if mcp_tools:
        selected.update(_select_mcp_tools(mcp_tools, registry, goal_text, recent_tool_names, settings.schema_mcp_max_tools))

    for name in recent_tool_names:
        if name in available:
            selected.add(name)

    if not selected:
        return frozenset(available)
    return frozenset(selected)


def _select_mcp_tools(
    mcp_tools: list[str],
    registry: ToolRegistry,
    goal_text: str,
    recent_tool_names: list[str],
    max_tools: int,
) -> set[str]:
    if len(mcp_tools) <= max_tools:
        return set(mcp_tools)

    goal_tokens = {t.lower() for t in re.findall(r"\w+", goal_text) if len(t) > 2}

    def score(name: str) -> tuple[int, str]:
        tool = registry.get(name)
        desc = (tool.description if tool else "").lower()
        overlap = sum(1 for token in goal_tokens if token in desc)
        recent_boost = 100 if name in recent_tool_names else 0
        return (recent_boost + overlap, name)

    ranked = sorted(mcp_tools, key=score, reverse=True)
    return set(ranked[:max_tools])
