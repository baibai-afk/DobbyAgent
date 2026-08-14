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
    "browser_snapshot",
    "browser_wait",
    "browser_scroll",
    "browser_close",
    "browser_click",
    "browser_type",
    "browser_press",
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
    r"(?:"
    r"\b(fix|implement|edit|write|code|refactor|bug|test|pytest|build)\b"
    r"|修复|实现|代码|重构|编写|改代码|写代码|修bug|修这个|写个脚本|写脚本|改文件|改下|改一下"
    r")",
    re.I,
)
RESEARCH_KEYWORDS = re.compile(
    r"(?:"
    r"\b(search|find|research|browse|read|explore|investigate|summarize|report)\b"
    r"|搜索|查找|调研|浏览|阅读|探索|调查|总结|报告|检索"
    r")",
    re.I,
)
SCHEDULE_KEYWORDS = re.compile(
    r"(?:"
    r"\b(schedule|cron|daily|weekly|recurring|automate)\b"
    r"|定时|周期|每天|每周|自动化|计划任务"
    r")",
    re.I,
)
RAG_KEYWORDS = re.compile(
    r"(?:"
    r"\b(documentation|docs|semantic|meaning|explain)\b"
    r"|文档|语义|含义|解释说明"
    r")",
    re.I,
)
MEMORY_KEYWORDS = re.compile(
    r"(?:"
    r"\b(remember|memory|preference|convention)\b"
    r"|记住|记忆|偏好|约定"
    r")",
    re.I,
)
TEMPLATE_KEYWORDS = re.compile(
    r"(?:"
    r"\b(template|pack|import)\b"
    r"|模板|导入模板"
    r")",
    re.I,
)
MATH_KEYWORDS = re.compile(
    r"(?:"
    r"\b(calculate|math|average|mean|median|statistics|sum|sqrt)\b"
    r"|计算|平均|中位数|统计|求和"
    r")",
    re.I,
)
SQL_KEYWORDS = re.compile(
    r"(?:"
    r"\b(sql|sqlite|database|query|select|table)\b"
    r"|数据库|查表|查询表"
    r")",
    re.I,
)
SPREADSHEET_KEYWORDS = re.compile(
    r"(?:"
    r"\b(excel|xlsx|csv|spreadsheet|worksheet)\b"
    r"|表格|电子表格|工作表"
    r")",
    re.I,
)

# Paths / extensions strongly imply coding work.
CODE_PATH_HINTS = re.compile(
    r"(?:"
    r"\.(?:py|ts|tsx|js|jsx|go|rs|java|kt|c|cpp|h|cs|rb|php|swift)"
    r"|[/\\]src[/\\]|[/\\]tests?[/\\]"
    r")",
    re.I,
)
# Short Chinese edit verbs when combined with file-ish context are handled via CODE_KEYWORDS;
# standalone short verbs that often mean "change code".
CODE_EDIT_VERBS = re.compile(r"(改|写|修|编)(一下|下|个|这个|那个)?(文件|代码|脚本|bug|函数|模块)?")

DELEGATION_KEYWORDS = re.compile(
    r"(?:"
    r"\b(parallel|separately|multiple|split|delegate|subtask)\b"
    r"|并行|分工|同时|多个|分别|子任务|调研|探索|实现|重构|全面|系统地"
    r")",
    re.I,
)


def prefers_subagent_delegation(
    goal: str,
    *,
    has_active_plan: bool = False,
    has_session_goal: bool = False,
) -> bool:
    if has_active_plan or has_session_goal:
        return True
    text = (goal or "").strip()
    if len(text) >= 80:
        return True
    return bool(DELEGATION_KEYWORDS.search(text))


FACTUAL_LOOKUP_KEYWORDS = re.compile(
    r"(?:"
    r"\b(game|movie|series|anime|brand|company|product|who is|what is)\b"
    r"|游戏|手游|端游|电影|动漫|电视剧|角色|公司|产品|品牌|新闻|事件|体育"
    r"|是什么|是哪个|介绍一下|了解一?下|听说过|干嘛的|做什么的|哪一款"
    r")",
    re.I,
)


def needs_factual_lookup(goal: str) -> bool:
    """True when the user likely asks about real-world entities the model should verify online."""
    text = (goal or "").strip()
    if not text:
        return False
    if CODE_KEYWORDS.search(text) or CODE_PATH_HINTS.search(text) or CODE_EDIT_VERBS.search(text):
        return False
    return bool(FACTUAL_LOOKUP_KEYWORDS.search(text))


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
    wants_code = (
        bool(CODE_KEYWORDS.search(goal_text))
        or bool(CODE_PATH_HINTS.search(goal_text))
        or bool(CODE_EDIT_VERBS.search(goal_text))
        or (step > 1 and any(n in CODE_TOOLS for n in recent_tool_names))
    )
    if wants_code:
        selected.update(CODE_TOOLS & available)

    if RESEARCH_KEYWORDS.search(goal_text) or needs_factual_lookup(goal_text) or any(
        n in WEB_TOOLS for n in recent_tool_names
    ):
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
