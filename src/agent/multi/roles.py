from __future__ import annotations

from agent.config import get_settings
from agent.prompts.coding import CODER_ROLE_GUIDELINES

ROLES = frozenset({
    "explorer",
    "coder",
    "reviewer",
    "planner",
    "general",
    "retriever",
    "validator",
    "creative",
    "ops",
})

SPAWN_TOOLS = frozenset({"spawn_subagent", "spawn_subagents"})

BUS_TOOLS = frozenset({"post_agent_message", "list_agent_messages"})

GIT_READONLY_TOOLS = frozenset({
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
})

EXPLORER_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "http_request",
    "list_skills",
    "load_skill",
    "finish_task",
    "web_search",
    "extract_page",
    "browser_navigate",
    "browser_screenshot",
    "browser_extract",
    "browser_snapshot",
    "browser_wait",
    "browser_scroll",
    "browser_hover",
    "browser_close",
    "analyze_image",
    "collaborative_reason",
})

EXPLORER_TOOLS = EXPLORER_TOOLS | GIT_READONLY_TOOLS

WEB_READONLY_TOOLS = frozenset({
    "web_search",
    "extract_page",
    "browser_navigate",
    "browser_screenshot",
    "browser_extract",
    "browser_snapshot",
    "browser_wait",
    "browser_scroll",
    "browser_hover",
    "browser_close",
    "analyze_image",
    "collaborative_reason",
})

CODER_TOOLS = EXPLORER_TOOLS | frozenset({
    "write_file",
    "edit_file",
    "revert_file",
    "run_command",
    "run_python",
    "verify_project",
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
    "git_add",
    "git_commit",
    "git_restore",
    "git_stash",
    "git_switch",
})

REVIEWER_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "http_request",
    "list_skills",
    "load_skill",
    "finish_task",
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
})

PLANNER_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "list_skills",
    "load_skill",
    "finish_task",
})

RETRIEVER_EXTRA = frozenset({"semantic_search", "kb_search"})

VALIDATOR_EXTRA = frozenset({"fact_check", "collaborative_reason"})

CREATIVE_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "http_request",
    "list_skills",
    "load_skill",
    "finish_task",
    "web_search",
    "extract_page",
    "browser_navigate",
    "browser_screenshot",
    "browser_extract",
    "browser_snapshot",
    "browser_wait",
    "browser_scroll",
    "browser_close",
    "analyze_image",
    "collaborative_reason",
    "generate_image",
    "text_to_speech",
    "write_file",
})

OPS_EXTRA = frozenset({"create_schedule", "list_schedules", "remove_schedule"})

ROLE_DESCRIPTIONS_EN: dict[str, str] = {
    "explorer": "Research and read-only investigation: find files, read code, gather facts. For web: web_search → extract_page or browser_navigate → browser_snapshot before any interaction.",
    "coder": "Implementation: read before edit, minimal diffs, run verify_project after code changes; uses external coder CLI when CODER_CLI_ENABLED.",
    "reviewer": "Review work: read files and provide feedback without making changes.",
    "planner": "Planning: read the codebase structure and return a concise step plan via finish_task.",
    "general": "General execution with most tools except spawning nested subagents.",
    "retriever": "Retrieval: search workspace and knowledge base; gather evidence with citations.",
    "validator": "Validation: cross-check claims, compare findings, flag conflicts with structured output.",
    "creative": "Creative: brainstorm options, drafts, media; propose multiple approaches without shell edits.",
    "ops": "Operations: run commands, configure schedules, deploy or maintain workspace infrastructure.",
}

ROLE_DESCRIPTIONS_ZH: dict[str, str] = {
    "explorer": "调研与只读探索：查找文件、阅读代码、收集信息。网页场景：先 web_search，再 extract_page 或 browser_navigate → browser_snapshot。",
    "coder": "实现：先读后改、最小 diff，改代码后运行 verify_project；启用 CODER_CLI 时使用外部编码 CLI。",
    "reviewer": "审查：阅读文件并给出反馈，不直接修改。",
    "planner": "规划：阅读代码结构，通过 finish_task 输出简洁步骤计划。",
    "general": "通用执行，可用大部分工具（不含嵌套子 Agent）。",
    "retriever": "检索：搜索工作区与知识库，收集可引用证据。",
    "validator": "验证：交叉核对结论，标记冲突并结构化输出。",
    "creative": "创意：头脑风暴、草稿与多媒体构思，不执行 shell 修改。",
    "ops": "运维：运行命令、配置定时任务、部署或维护工作区基础设施。",
}

ROLE_DISPLAY_NAMES_EN: dict[str, str] = {
    "explorer": "Explorer",
    "coder": "Coder",
    "reviewer": "Reviewer",
    "planner": "Planner",
    "general": "General agent",
    "retriever": "Retriever",
    "validator": "Validator",
    "creative": "Creative",
    "ops": "Ops",
}

ROLE_DISPLAY_NAMES_ZH: dict[str, str] = {
    "explorer": "探索者",
    "coder": "编码者",
    "reviewer": "审查者",
    "planner": "规划者",
    "general": "通用 Agent",
    "retriever": "检索者",
    "validator": "验证者",
    "creative": "创意者",
    "ops": "运维者",
}

# Backward-compatible aliases (English defaults)
ROLE_DESCRIPTIONS = ROLE_DESCRIPTIONS_EN
ROLE_DISPLAY_NAMES = ROLE_DISPLAY_NAMES_EN


def role_display_name(role: str, locale: str = "en") -> str:
    normalized = normalize_role(role)
    names = ROLE_DISPLAY_NAMES_ZH if locale == "zh" else ROLE_DISPLAY_NAMES_EN
    return names.get(normalized, normalized)


def role_description(role: str, locale: str = "en") -> str:
    normalized = normalize_role(role)
    descriptions = ROLE_DESCRIPTIONS_ZH if locale == "zh" else ROLE_DESCRIPTIONS_EN
    return descriptions.get(normalized, descriptions["general"])


def normalize_role(role: str) -> str:
    normalized = role.strip().lower()
    if normalized not in ROLES:
        return "general"
    return normalized


def _retrieval_tools() -> set[str]:
    settings = get_settings()
    tools: set[str] = set()
    if settings.rag_enabled:
        tools.add("semantic_search")
    if settings.kb_enabled or settings.kb_qna_enabled:
        tools.add("kb_search")
    return tools


def tools_for_role(role: str, *, depth: int, max_depth: int) -> frozenset[str]:
    role = normalize_role(role)
    settings = get_settings()

    if role == "explorer":
        allowed = set(EXPLORER_TOOLS)
    elif role == "coder":
        allowed = set(CODER_TOOLS)
    elif role == "reviewer":
        allowed = set(REVIEWER_TOOLS)
    elif role == "planner":
        allowed = set(PLANNER_TOOLS)
    elif role == "retriever":
        allowed = set(EXPLORER_TOOLS) | _retrieval_tools()
    elif role == "validator":
        allowed = set(REVIEWER_TOOLS) | set(VALIDATOR_EXTRA)
        if settings.web_search_enabled:
            allowed.add("fact_check")
    elif role == "creative":
        allowed = set(CREATIVE_TOOLS)
    elif role == "ops":
        allowed = set(CODER_TOOLS)
        if settings.schedule_enabled:
            allowed |= OPS_EXTRA
    else:
        allowed = set(CODER_TOOLS) | {"ask_user", "http_request", "save_skill"} | set(WEB_READONLY_TOOLS) | {
            "browser_click",
            "browser_type",
            "browser_press",
            "generate_image",
            "text_to_speech",
        }

    if settings.multi_agent_bus_enabled:
        allowed |= BUS_TOOLS

    allowed.discard("update_goal")
    allowed -= SPAWN_TOOLS
    return frozenset(allowed)


def mcp_allowed_for_role(role: str, tool_name: str) -> bool:
    if not tool_name.startswith("mcp_"):
        return True
    role = normalize_role(role)
    if tool_name.startswith("mcp_chrome_devtools__"):
        return role in {"explorer", "retriever"}
    if role in {"explorer", "reviewer", "planner", "retriever", "validator"}:
        return False
    return True


def build_role_system_prompt(role: str, task: str, context: str | None = None) -> str:
    settings = get_settings()
    workspace = settings.resolve_workspace()
    role = normalize_role(role)
    description = ROLE_DESCRIPTIONS[role]

    context_section = ""
    if context and context.strip():
        context_section = f"\nBackground from parent agent:\n{context.strip()}\n"

    bus_section = ""
    if settings.multi_agent_bus_enabled:
        bus_section = """
Message bus: use post_agent_message to share findings under a topic; list_agent_messages to read peers.
"""

    role_hints = ""
    if role == "explorer":
        role_hints = "\nCall finish_task as soon as you have enough findings; do not exhaust all steps on exploration.\n"
    elif role == "validator":
        role_hints = "\nOutput structured findings: agreements, conflicts, and confidence in finish_task summary.\n"
    elif role == "creative":
        role_hints = "\nPropose 2-3 distinct creative options before recommending one.\n"
    elif role == "retriever":
        role_hints = "\nCite paths and sources; prefer kb_search/semantic_search when available.\n"
    elif role == "ops":
        role_hints = "\nFocus on runnable ops steps; prefer idempotent commands and verify outcomes.\n"
    elif role == "coder":
        role_hints = CODER_ROLE_GUIDELINES

    return f"""You are a specialized subagent with role: {role}.
{description}

Workspace root: {workspace}
{context_section}{bus_section}{role_hints}
Your assigned subtask:
{task.strip()}

Guidelines:
1. Focus only on this subtask; do not expand scope.
2. Use available tools step by step.
3. When done, call finish_task with JSON handoff:
   {{"status":"done|partial|blocked","summary":"...","files_changed":[],"commands_run":[],"artifacts":[],"blockers":[],"verify_suggestions":[]}}
4. Do not call update_goal or spawn_subagent.
5. Keep outputs concise; the parent agent will integrate your result.

Work efficiently and report concrete results."""
