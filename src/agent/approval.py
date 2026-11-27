from __future__ import annotations

import json
import logging
import re
from pathlib import PureWindowsPath
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

BROWSER_INTERACTION_TOOLS = frozenset({
    "browser_click",
    "browser_type",
    "browser_press",
    "browser_select",
    "browser_evaluate",
    "browser_fill_form",
})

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
    "browser_hover",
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
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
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
    "browser_hover",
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
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
})

DANGEROUS_TOOLS = frozenset({
    "write_file",
    "edit_file",
    "revert_file",
    "run_command",
    "run_python",
    "verify_project",
    "browser_click",
    "browser_type",
    "browser_press",
    "browser_select",
    "browser_evaluate",
    "browser_fill_form",
    "generate_image",
    "text_to_speech",
    "remove_schedule",
    "update_memory",
    "forget_memory",
    "record_lesson",
    "execute_sqlite",
    "write_spreadsheet",
    "git_add",
    "git_commit",
    "git_restore",
    "git_stash",
    "git_switch",
})

# File edits are still "dangerous" for audit, but can be auto-allowed via settings.
FILE_EDIT_TOOLS = frozenset({
    "write_file",
    "edit_file",
    "revert_file",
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

NAV_COMMANDS = frozenset({
    "cd",
    "chdir",
    "pushd",
    "popd",
    "set-location",
})


_SHELL_WRAPPER_PATTERNS = (
    re.compile(r"(?i)^cmd(?:\.exe)?(?:\s+/c)\s+(.+)$"),
    re.compile(r"(?i)^(?:powershell|pwsh)(?:\.exe)?\s+-(?:Command|c)\s+(.+)$"),
)


def _strip_outer_quotes(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1].strip()
    return text


def normalize_shell_command(command: str) -> str:
    command = command.strip()
    for pattern in _SHELL_WRAPPER_PATTERNS:
        match = pattern.match(command)
        if match:
            return _strip_outer_quotes(match.group(1).strip())
    ps_match = re.search(
        r"(?i)(?:powershell|pwsh)(?:\.exe)?(?:\s+[^\s\"]+)*\s+-(?:Command|c)\s+(.+)$",
        command,
    )
    if ps_match:
        return _strip_outer_quotes(ps_match.group(1).strip())
    return command


def _command_segments(command: str) -> list[str]:
    normalized = normalize_shell_command(command)
    parts = re.split(r"&&|;|\r\n|\n", normalized)
    return [part.strip() for part in parts if part.strip()]


def _first_command_token(command: str) -> str:
    command = normalize_shell_command(command).strip()
    if not command:
        return ""
    raw = command.split()[0].lower().lstrip(".")
    if raw.endswith(".exe"):
        raw = raw[:-4]
    if "/" in raw or "\\" in raw or ":" in raw:
        try:
            raw = PureWindowsPath(raw).stem.lower()
        except ValueError:
            raw = raw.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
            if raw.endswith(".exe"):
                raw = raw[:-4]
    return raw


def _segment_whitelisted(command: str) -> bool:
    from agent.config import get_settings

    token = _first_command_token(command)
    if not token:
        return True
    if token in NAV_COMMANDS:
        return True

    whitelist = get_settings().get_command_whitelist()
    if token not in whitelist:
        return False

    if token == "git":
        parts = normalize_shell_command(command).strip().split()
        if len(parts) < 2:
            return False
        if parts[1].lower() not in GIT_READONLY_SUBCOMMANDS:
            return False

    return True


def is_command_whitelisted(command: str) -> bool:
    segments = _command_segments(command)
    if not segments:
        return True
    return all(_segment_whitelisted(segment) for segment in segments)


def extract_run_command(arguments: dict[str, Any] | str | None) -> str:
    if arguments is None:
        return ""
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return ""
        if not isinstance(parsed, dict):
            return ""
        arguments = parsed
    command = arguments.get("command", "")
    return command if isinstance(command, str) else str(command or "")


def run_command_auto_approved(arguments: dict[str, Any] | str | None) -> bool:
    command = extract_run_command(arguments).strip()
    return bool(command) and is_command_whitelisted(command)


def extract_run_python(arguments: dict[str, Any] | str | None) -> tuple[str, str]:
    if arguments is None:
        return "", ""
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return "", ""
        if not isinstance(parsed, dict):
            return "", ""
        arguments = parsed
    code = arguments.get("code", "")
    path = arguments.get("path", "")
    code_str = code if isinstance(code, str) else str(code or "")
    path_str = path if isinstance(path, str) else str(path or "")
    return code_str.strip(), path_str.strip()


def run_python_equivalent_command(arguments: dict[str, Any] | str | None) -> str:
    code, path = extract_run_python(arguments)
    if path:
        return f"python {path}"
    if code:
        return "python -c"
    return ""


def run_python_auto_approved(arguments: dict[str, Any] | str | None) -> bool:
    command = run_python_equivalent_command(arguments).strip()
    return bool(command) and is_command_whitelisted(command)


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


def browser_page_host(memory: Any | None) -> str | None:
    if memory is None:
        return None
    browser_id = getattr(memory, "browser_session_id", None)
    if not browser_id:
        return None
    try:
        from agent.browser.session import browser_thread_call, get_browser_manager

        def _read() -> str | None:
            session = get_browser_manager().get(str(browser_id))
            if session is None:
                return None
            url = session.last_url or getattr(session.page, "url", "")
            return str(url) if url else None

        url = browser_thread_call(_read)
        if not url:
            return None
        parsed = urlparse(url)
        return (parsed.hostname or "").lower() or None
    except Exception:
        logger.debug("browser_page_host could not parse the page URL", exc_info=True)
        return None


def browser_trusted_host_allows_interaction(tool_name: str, memory: Any | None) -> bool:
    if tool_name not in BROWSER_INTERACTION_TOOLS:
        return False
    from agent.config import get_settings

    trusted = get_settings().get_browser_trusted_hosts()
    if not trusted:
        return False
    host = browser_page_host(memory)
    if not host:
        return False
    for entry in trusted:
        if host == entry or host.endswith(f".{entry}"):
            return True
    return False


def coder_cli_spawn_warning(task: str) -> str:
    preview = task.strip().replace("\n", " ")
    if len(preview) > 120:
        preview = preview[:117] + "..."
    return (
        "WARNING: Coder subagent uses an external CLI with full workspace read/write and shell access "
        "(outside Orion approval whitelist). "
        f"Task: {preview or '(empty)'}"
    )


def _normalize_tool_arguments(arguments: dict[str, Any] | str | None) -> dict[str, Any] | None:
    if arguments is None:
        return None
    if isinstance(arguments, dict):
        return arguments
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def requires_approval(
    tool_name: str,
    *,
    require_approval: bool,
    arguments: dict[str, Any] | str | None = None,
    trusted_tools: set[str] | frozenset[str] | None = None,
    trust_non_whitelist_commands: bool = False,
    memory: Any | None = None,
) -> bool:
    from agent.config import get_settings

    arguments = _normalize_tool_arguments(arguments)
    settings = get_settings()

    # Defence in depth: the session "approve all" flag also lives on memory, so a call
    # site that forgets to pass ``trust_non_whitelist_commands`` must not silently
    # re-prompt the user after they clicked "allow all commands this session".
    if not trust_non_whitelist_commands and memory is not None:
        trust_non_whitelist_commands = bool(
            getattr(memory, "trust_non_whitelist_commands", False)
        )

    # Session "approve all": auto-approve every subsequent tool in this session.
    if trust_non_whitelist_commands:
        return False

    if tool_name == "run_command":
        command = extract_run_command(arguments).strip()
        if command:
            if is_command_whitelisted(command):
                return False
            return True

    if tool_name == "run_python":
        code, path = extract_run_python(arguments)
        if code or path:
            if run_python_auto_approved(arguments):
                return False
            return True

    if (
        settings.session_trust_approvals
        and trusted_tools is not None
        and tool_name in trusted_tools
    ):
        if tool_name == "run_command":
            command = extract_run_command(arguments).strip()
            if command and not is_command_whitelisted(command):
                return True
        if tool_name == "run_python":
            code, path = extract_run_python(arguments)
            if (code or path) and not run_python_auto_approved(arguments):
                return True
        return False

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
        if tool_name == "run_command" and run_command_auto_approved(arguments):
            return False
        if tool_name == "run_python" and run_python_auto_approved(arguments):
            return False
        if browser_trusted_host_allows_interaction(tool_name, memory):
            return False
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


def _approval_reason_code(tool_name: str) -> str:
    """Machine-readable reason why a tool call needs approval (mapped to i18n on the UI)."""
    if tool_name == "run_command":
        return "command_not_whitelisted"
    if tool_name == "run_python":
        return "python_not_whitelisted"
    if tool_name in FILE_EDIT_TOOLS:
        return "file_edit"
    if tool_name in {"git_add", "git_commit", "git_restore", "git_stash", "git_switch"}:
        return "git_write"
    if tool_name == "http_request":
        return "http_request"
    if tool_name.startswith("mcp_"):
        return "mcp_tool"
    if tool_name in BROWSER_INTERACTION_TOOLS:
        return "browser_interaction"
    return "dangerous_tool"


def _risk_level(tool_name: str, reason: str) -> str:
    if reason in {"command_not_whitelisted", "python_not_whitelisted"}:
        return "high"
    if tool_name in FILE_EDIT_TOOLS:
        return "low"
    return "medium"


def approval_context(tool_name: str) -> dict[str, str]:
    """Reason code + risk level for an approval prompt, for display in the UI."""
    reason = _approval_reason_code(tool_name)
    return {"reason": reason, "risk": _risk_level(tool_name, reason)}


def approval_trust_scope(tool_name: str) -> str:
    """What an 'always allow this session' click can remember for this tool.

    Shell execution is only ever trusted session-wide (``trust_non_whitelist_commands``),
    because a trusted ``run_command`` still re-checks every new command against the whitelist.
    """
    if tool_name in {"run_command", "run_python"}:
        return "commands"
    return "tool"
