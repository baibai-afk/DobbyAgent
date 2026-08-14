from __future__ import annotations

OPERATOR_ROLES = frozenset({"readonly", "standard", "admin"})

ADMIN_ONLY_TOOLS = frozenset({
    "execute_sqlite",
    "forget_memory",
    "remove_schedule",
})

READONLY_OPERATOR_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "list_skills",
    "load_skill",
    "finish_task",
    "complete_plan_step",
    "ask_user",
    "semantic_search",
    "kb_search",
    "kb_answer",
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
    "parse_document",
    "ocr_image",
    "transcribe_audio",
    "analyze_video",
    "http_request",
    "list_agent_messages",
    "read_memory",
    "read_lessons",
    "list_templates",
    "fact_check",
    "collaborative_reason",
    "calculate",
    "calculate_stats",
    "query_sqlite",
})


def normalize_operator_role(role: str) -> str:
    cleaned = role.strip().lower()
    if cleaned not in OPERATOR_ROLES:
        return "standard"
    return cleaned


def tools_for_operator_role(role: str) -> frozenset[str] | None:
    """Return allowed tool names, or None if admin (no filter)."""
    role = normalize_operator_role(role)
    if role == "admin":
        return None
    if role == "readonly":
        return READONLY_OPERATOR_TOOLS
    return None


def is_tool_allowed_for_operator(tool_name: str, role: str) -> bool:
    role = normalize_operator_role(role)
    if role == "admin":
        return True
    if role == "standard":
        return tool_name not in ADMIN_ONLY_TOOLS
    allowed = tools_for_operator_role(role)
    if allowed is None:
        return True
    return tool_name in allowed


def operator_denied_message(tool_name: str, role: str) -> str:
    role = normalize_operator_role(role)
    if role == "readonly":
        return (
            f"Tool '{tool_name}' is not allowed for OPERATOR_ROLE=readonly. "
            "Switch to standard or admin to run mutating tools."
        )
    if role == "standard" and tool_name in ADMIN_ONLY_TOOLS:
        return (
            f"Tool '{tool_name}' requires OPERATOR_ROLE=admin "
            f"(restricted admin-only tools: {', '.join(sorted(ADMIN_ONLY_TOOLS))})."
        )
    return f"Tool '{tool_name}' is not allowed for operator role '{role}'."
