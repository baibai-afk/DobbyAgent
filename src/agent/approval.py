from __future__ import annotations

from typing import Any

READONLY_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "semantic_search",
    "read_memory",
    "list_templates",
    "apply_template",
    "http_request",
    "finish_task",
    "complete_plan_step",
    "list_skills",
    "load_skill",
    "update_goal",
    "list_schedules",
    "spawn_subagent",
    "spawn_subagents",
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
    "parse_document",
    "transcribe_audio",
    "ocr_image",
    "analyze_video",
    "export_report",
    "render_diagram",
    "update_plan_node",
    "read_lessons",
    "reason_alternatives",
    "fact_check",
    "calculate",
    "calculate_stats",
    "query_sqlite",
})

PARALLEL_SAFE_TOOLS = frozenset({
    "read_file",
    "list_directory",
    "search_files",
    "semantic_search",
    "read_memory",
    "list_templates",
    "list_skills",
    "list_schedules",
    "web_search",
    "extract_page",
    "browser_navigate",
    "browser_screenshot",
    "browser_extract",
    "browser_snapshot",
    "browser_wait",
    "browser_scroll",
    "analyze_image",
    "http_request",
    "collaborative_reason",
    "parse_document",
    "ocr_image",
    "fact_check",
    "reason_alternatives",
    "calculate",
    "calculate_stats",
    "query_sqlite",
})

DANGEROUS_TOOLS = frozenset({
    "write_file",
    "edit_file",
    "run_command",
    "run_python",
    "verify_project",
    "browser_click",
    "browser_type",
    "browser_press",
    "generate_image",
    "text_to_speech",
    "remove_schedule",
    "update_memory",
    "forget_memory",
    "record_lesson",
    "execute_sqlite",
    "write_spreadsheet",
})

# File edits are still "dangerous" for audit, but can be auto-allowed via settings.
FILE_EDIT_TOOLS = frozenset({
    "write_file",
    "edit_file",
})

ASK_USER_TOOL = "ask_user"

GIT_READONLY_SUBCOMMANDS = frozenset({
    "status",
    "log",
    "diff",
    "show",
    "branch",
    "rev-parse",
    "describe",
})


def _first_command_token(command: str) -> str:
    command = command.strip()
    if not command:
        return ""
    return command.split()[0].lower().lstrip(".")


def is_command_whitelisted(command: str) -> bool:
    from agent.config import get_settings

    token = _first_command_token(command)
    if not token:
        return True

    whitelist = get_settings().get_command_whitelist()
    if token not in whitelist:
        return False

    if token == "git":
        parts = command.strip().split()
        if len(parts) < 2:
            return False
        if parts[1].lower() not in GIT_READONLY_SUBCOMMANDS:
            return False

    return True


def command_risk_warning(command: str) -> str | None:
    from agent.config import get_settings

    command = command.strip()
    if not command:
        return None

    settings = get_settings()
    token = _first_command_token(command)
    whitelist = settings.get_command_whitelist()
    warnings: list[str] = []

    if token not in whitelist:
        allowed = ", ".join(whitelist)
        warnings.append(
            f"Command '{token}' is NOT on the whitelist "
            f"(allowed: {allowed}). Confirm only if you trust this operation."
        )
    elif token == "git":
        parts = command.strip().split()
        if len(parts) >= 2:
            sub = parts[1].lower()
            if sub not in GIT_READONLY_SUBCOMMANDS:
                readonly = ", ".join(sorted(GIT_READONLY_SUBCOMMANDS))
                warnings.append(
                    f"git subcommand '{sub}' can modify the repository "
                    f"(read-only: {readonly})."
                )

    if not warnings:
        return None
    return "WARNING: " + " ".join(warnings)


def coder_cli_spawn_warning(task: str) -> str:
    preview = task.strip().replace("\n", " ")
    if len(preview) > 120:
        preview = preview[:117] + "..."
    return (
        "WARNING: Coder subagent uses an external CLI with full workspace read/write and shell access "
        "(outside Orion approval whitelist). "
        f"Task: {preview or '(empty)'}"
    )


def requires_approval(
    tool_name: str,
    *,
    require_approval: bool,
    arguments: dict[str, Any] | None = None,
    trusted_tools: set[str] | frozenset[str] | None = None,
) -> bool:
    from agent.config import get_settings

    settings = get_settings()

    if (
        settings.session_trust_approvals
        and trusted_tools is not None
        and tool_name in trusted_tools
    ):
        if tool_name == "run_command" and arguments is not None:
            command = arguments.get("command", "")
            if isinstance(command, str) and command.strip() and not is_command_whitelisted(command):
                return True
        return False

    if tool_name == "run_command" and arguments is not None:
        command = arguments.get("command", "")
        if isinstance(command, str) and command.strip() and not is_command_whitelisted(command):
            return True

    if not require_approval:
        return False

    if (
        settings.approval_auto_allow_file_edits
        and tool_name in FILE_EDIT_TOOLS
    ):
        return False

    if tool_name == "http_request" and settings.http_require_approval:
        return True
    if tool_name in DANGEROUS_TOOLS:
        return True
    if tool_name.startswith("mcp_"):
        from agent.mcp.config import load_mcp_config, parse_mcp_tool_name

        parsed = parse_mcp_tool_name(tool_name)
        if parsed is not None:
            server_id, _ = parsed
            servers = load_mcp_config().parsed_servers()
            server_cfg = servers.get(server_id)
            if server_cfg is not None and server_cfg.require_approval is False:
                return False
        return True
    return False


def is_ask_user(tool_name: str) -> bool:
    return tool_name == ASK_USER_TOOL
