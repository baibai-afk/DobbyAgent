from __future__ import annotations

import re
from dataclasses import dataclass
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
    "browser_hover",
    "browser_select",
    "browser_evaluate",
    "browser_fill_form",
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

CODE_PATH_HINTS = re.compile(
    r"(?:"
    r"\.(?:py|ts|tsx|js|jsx|go|rs|java|kt|c|cpp|h|cs|rb|php|swift)"
    r"|[/\\]src[/\\]|[/\\]tests?[/\\]"
    r")",
    re.I,
)
CODE_EDIT_VERBS = re.compile(r"(改|写|修|编)(一下|下|个|这个|那个)?(文件|代码|脚本|bug|函数|模块)?")

DELEGATION_KEYWORDS = re.compile(
    r"(?:"
    r"\b(parallel|separately|multiple|split|delegate|subtask|spawn)\b"
    r"|并行|分工|同时|多个|分别|子任务|子\s*agent|并行任务|调研|探索|实现|重构|全面|系统地"
    r")",
    re.I,
)

FACTUAL_LOOKUP_KEYWORDS = re.compile(
    r"(?:"
    r"\b(game|movie|series|anime|brand|company|product|who is|what is)\b"
    r"|游戏|手游|端游|电影|动漫|电视剧|角色|公司|产品|品牌|新闻|事件|体育"
    r"|是什么|是哪个|介绍一下|了解一?下|听说过|干嘛的|做什么的|哪一款"
    r")",
    re.I,
)

TOKEN_PATTERN = re.compile(r"[\w\u4e00-\u9fff]+")


@dataclass(frozen=True)
class ToolIntentProfile:
    aliases: frozenset[str]
    tags: frozenset[str] = frozenset()


TOOL_INTENT_PROFILES: dict[str, ToolIntentProfile] = {
    "search_files": ToolIntentProfile(
        aliases=frozenset({
            "grep", "rg", "ripgrep", "findstr", "find file", "search file",
            "locate", "which file", "搜索文件", "查找文件", "哪些文件", "全文搜索", "搜一下",
        }),
        tags=frozenset({"search", "find", "file", "pattern", "grep", "搜索", "查找"}),
    ),
    "read_file": ToolIntentProfile(
        aliases=frozenset({"read file", "open file", "view file", "cat", "type", "读取", "打开文件", "看看文件"}),
        tags=frozenset({"read", "file", "content", "查看", "阅读"}),
    ),
    "list_directory": ToolIntentProfile(
        aliases=frozenset({"list dir", "ls", "dir", "tree", "列出目录", "目录结构", "文件列表"}),
        tags=frozenset({"list", "directory", "folder", "目录"}),
    ),
    "write_file": ToolIntentProfile(
        aliases=frozenset({"write file", "create file", "new file", "写入", "创建文件", "新建文件"}),
        tags=frozenset({"write", "create", "file", "编写", "写入"}),
    ),
    "edit_file": ToolIntentProfile(
        aliases=frozenset({"edit file", "patch", "modify file", "replace", "修改文件", "改文件", "替换"}),
        tags=frozenset({"edit", "modify", "patch", "修改", "编辑"}),
    ),
    "run_command": ToolIntentProfile(
        aliases=frozenset({
            "shell", "terminal", "command line", "npm", "pytest", "git", "build", "test",
            "运行命令", "执行命令", "跑测试", "打包", "编译",
        }),
        tags=frozenset({"run", "command", "shell", "test", "build", "执行", "运行"}),
    ),
    "run_python": ToolIntentProfile(
        aliases=frozenset({"python script", "run script", "执行脚本", "跑脚本"}),
        tags=frozenset({"python", "script", "脚本"}),
    ),
    "web_search": ToolIntentProfile(
        aliases=frozenset({"google", "bing", "duckduckgo", "online search", "联网搜索", "网上查"}),
        tags=frozenset({"web", "search", "online", "搜索", "联网"}),
    ),
    "extract_page": ToolIntentProfile(
        aliases=frozenset({"fetch url", "download page", "抓取网页", "提取网页"}),
        tags=frozenset({"url", "page", "extract", "网页"}),
    ),
    "browser_navigate": ToolIntentProfile(
        aliases=frozenset({"open browser", "browse site", "打开网站", "浏览器"}),
        tags=frozenset({"browser", "navigate", "website", "浏览"}),
    ),
    "browser_fill_form": ToolIntentProfile(
        aliases=frozenset({"fill form", "submit form", "填表", "表单"}),
        tags=frozenset({"browser", "form", "fill", "表单", "填写"}),
    ),
    "browser_select": ToolIntentProfile(
        aliases=frozenset({"dropdown", "select option", "下拉", "选择框"}),
        tags=frozenset({"browser", "select", "dropdown", "下拉"}),
    ),
    "semantic_search": ToolIntentProfile(
        aliases=frozenset({"semantic", "vector search", "相似文档", "语义搜索"}),
        tags=frozenset({"semantic", "rag", "document", "文档"}),
    ),
    "spawn_subagent": ToolIntentProfile(
        aliases=frozenset({"subagent", "delegate", "子 agent", "分工", "并行任务"}),
        tags=frozenset({"subagent", "delegate", "parallel", "分工"}),
    ),
    "spawn_subagents": ToolIntentProfile(
        aliases=frozenset({"parallel agents", "多个 agent", "并行 agent"}),
        tags=frozenset({"subagent", "parallel", "并行"}),
    ),
    "query_sqlite": ToolIntentProfile(
        aliases=frozenset({"sql query", "select from", "查数据库", "查询表"}),
        tags=frozenset({"sql", "sqlite", "query", "database"}),
    ),
    "calculate": ToolIntentProfile(
        aliases=frozenset({"math", "compute", "算一下", "计算"}),
        tags=frozenset({"math", "calculate", "计算"}),
    ),
}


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


def needs_factual_lookup(goal: str) -> bool:
    text = (goal or "").strip()
    if not text:
        return False
    if CODE_KEYWORDS.search(text) or CODE_PATH_HINTS.search(text) or CODE_EDIT_VERBS.search(text):
        return False
    return bool(FACTUAL_LOOKUP_KEYWORDS.search(text))


def _goal_tokens(goal: str) -> set[str]:
    return {token.lower() for token in TOKEN_PATTERN.findall(goal or "") if len(token) >= 2}


def _alias_hit(goal_lower: str, alias: str) -> bool:
    alias = alias.strip().lower()
    if not alias:
        return False
    if " " in alias or any("\u4e00" <= ch <= "\u9fff" for ch in alias):
        return alias in goal_lower
    return re.search(rf"\b{re.escape(alias)}\b", goal_lower) is not None


def score_tool_intent(
    tool_name: str,
    tool_description: str,
    goal: str,
    *,
    recent_tool_names: list[str],
    step: int,
) -> float:
    goal_text = goal or ""
    goal_lower = goal_text.lower()
    tokens = _goal_tokens(goal_text)
    score = 0.0

    profile = TOOL_INTENT_PROFILES.get(tool_name)
    if profile:
        for alias in profile.aliases:
            if _alias_hit(goal_lower, alias):
                score += 5.0
        for tag in profile.tags:
            if tag.lower() in goal_lower or tag in goal_text:
                score += 1.5

    name_tokens = _goal_tokens(tool_name.replace("_", " "))
    desc_tokens = _goal_tokens(tool_description)
    score += len(tokens & name_tokens) * 2.5
    score += len(tokens & desc_tokens) * 0.75

    if tool_name in recent_tool_names:
        score += 6.0
    elif step > 1 and tool_name in CODE_TOOLS and any(n in CODE_TOOLS for n in recent_tool_names):
        score += 2.0

    if tool_name in CODE_TOOLS and (
        CODE_KEYWORDS.search(goal_text)
        or CODE_PATH_HINTS.search(goal_text)
        or CODE_EDIT_VERBS.search(goal_text)
    ):
        score += 3.0
    if tool_name in WEB_TOOLS and (
        RESEARCH_KEYWORDS.search(goal_text) or needs_factual_lookup(goal_text)
    ):
        score += 3.0
    if tool_name in SCHEDULE_TOOLS and SCHEDULE_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name == "semantic_search" and RAG_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name in {"read_memory", "update_memory"} and MEMORY_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name in {"list_templates", "apply_template"} and TEMPLATE_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name in MATH_TOOLS and MATH_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name in SQLITE_TOOLS and SQL_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name in SPREADSHEET_TOOLS and SPREADSHEET_KEYWORDS.search(goal_text):
        score += 4.0
    if tool_name in SPAWN_TOOLS and prefers_subagent_delegation(goal_text):
        score += 3.0

    if tool_name == "search_files" and re.search(
        r"\b(grep|rg|ripgrep|findstr)\b|搜索|查找|哪些文件",
        goal_text,
        re.I,
    ):
        score += 4.0

    return score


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

    if settings.schema_intent_match_enabled:
        min_score = settings.schema_intent_min_score
        scored: list[tuple[float, str]] = []
        for name in available:
            if name in selected:
                continue
            tool = registry.get(name)
            desc = tool.description if tool else ""
            score = score_tool_intent(
                name,
                desc,
                goal_text,
                recent_tool_names=recent_tool_names,
                step=step,
            )
            if score >= min_score:
                scored.append((score, name))
        scored.sort(reverse=True)
        for _, name in scored:
            if name in WEB_TOOLS and not (settings.web_search_enabled or settings.browser_enabled):
                continue
            if name in SCHEDULE_TOOLS and not settings.schedule_enabled:
                continue
            if name == "semantic_search" and not settings.rag_enabled:
                continue
            if name in {"read_memory", "update_memory"} and not settings.cross_memory_enabled:
                continue
            if name in {"list_templates", "apply_template"} and not settings.templates_enabled:
                continue
            if name in MATH_TOOLS and not settings.math_tools_enabled:
                continue
            if name in SQLITE_TOOLS and not settings.sqlite_tools_enabled:
                continue
            selected.add(name)
    else:
        _apply_keyword_buckets(
            selected,
            available,
            goal_text=goal_text,
            step=step,
            recent_tool_names=recent_tool_names,
            subagent_depth=subagent_depth,
            settings=settings,
        )

    if settings.multi_agent_enabled and subagent_depth == 0:
        selected.update(SPAWN_TOOLS & available)

    mcp_tools = sorted(name for name in available if name.startswith("mcp_"))
    if mcp_tools:
        selected.update(_select_mcp_tools(mcp_tools, registry, goal_text, recent_tool_names, settings.schema_mcp_max_tools))

    for name in recent_tool_names:
        if name in available:
            selected.add(name)

    if any(n in WEB_TOOLS for n in recent_tool_names):
        if settings.web_search_enabled or settings.browser_enabled:
            selected.update(WEB_TOOLS & available)

    if has_active_plan or has_session_goal:
        selected.update(CODE_TOOLS & available)

    if not selected:
        return frozenset(available)
    return frozenset(selected)


def _apply_keyword_buckets(
    selected: set[str],
    available: set[str],
    *,
    goal_text: str,
    step: int,
    recent_tool_names: list[str],
    subagent_depth: int,
    settings: Any,
) -> None:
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


def _select_mcp_tools(
    mcp_tools: list[str],
    registry: ToolRegistry,
    goal_text: str,
    recent_tool_names: list[str],
    max_tools: int,
) -> set[str]:
    if len(mcp_tools) <= max_tools:
        return set(mcp_tools)

    goal_tokens = _goal_tokens(goal_text)

    def score(name: str) -> tuple[float, str]:
        tool = registry.get(name)
        desc = (tool.description if tool else "").lower()
        overlap = sum(1 for token in goal_tokens if token in desc or token in name.lower())
        recent_boost = 100.0 if name in recent_tool_names else 0.0
        alias_boost = score_tool_intent(
            name,
            tool.description if tool else "",
            goal_text,
            recent_tool_names=recent_tool_names,
            step=1,
        )
        return (recent_boost + alias_boost + overlap, name)

    ranked = sorted(mcp_tools, key=score, reverse=True)
    return set(ranked[:max_tools])
