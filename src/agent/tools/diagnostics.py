"""Structured diagnosis for failed tool calls.

Turns a raw tool error string into a short, actionable diagnosis that is fed back to
the model, and (for a narrow, safe set of cases) proposes an alternative argument set
to retry once with.

Design rules:
- Never guess wildly: a retry is only proposed when we can verify the alternative
  exists (an executable on PATH, a unique file in the workspace).
- Retries must not bypass approval: the caller re-checks ``requires_approval`` for the
  rewritten arguments before executing.
- Diagnosis text is plain and short — it goes straight into the model's context.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_SCAN_ENTRIES = 4000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next"}

# (regex, code) in priority order — first match wins.
_ERROR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"blocked: same call failed twice", re.I), "repeated_call"),
    (
        re.compile(r"此时不应有\s*<<|<<\s*was unexpected at this time"),
        "heredoc_unsupported",
    ),
    (re.compile(r"user denied|user rejected", re.I), "denied"),
    (re.compile(r"^cancelled$|operation cancelled", re.I), "cancelled"),
    (re.compile(r"schema validation", re.I), "bad_arguments"),
    (re.compile(r"invalid json", re.I), "bad_json"),
    (re.compile(r"unknown tool", re.I), "unknown_tool"),
    (re.compile(r"has not been read yet|read .*before (editing|writing)", re.I), "read_before_edit"),
    (
        re.compile(
            r"old_?string.*not found|string to replace not found|no match found|"
            r"could not find the (text|string)|search text not found",
            re.I,
        ),
        "edit_anchor_missing",
    ),
    (
        re.compile(
            r"command not found|is not recognized as an internal or external command|"
            r"not recognized as the name of a cmdlet|"
            r"^\s*(?:bash|sh|zsh|dash|cmd|powershell|[\w./\\]*sh)\s*:\s*(?:\d+:\s*)?"
            r"\S+\s*:\s*(?:no such file or directory|not found)",
            re.I | re.M,
        ),
        "command_not_found",
    ),
    (re.compile(r"no module named ['\"]?([\w.\-]+)", re.I), "missing_dependency"),
    (re.compile(r"(syntaxerror|indentationerror)", re.I), "syntax_error"),
    (
        re.compile(r"permission denied|access is denied|errno 13|eperm", re.I),
        "permission_denied",
    ),
    (
        re.compile(r"address already in use|winerror 10048|wsaeaddrinuse", re.I),
        "port_in_use",
    ),
    (
        re.compile(r"timed out|timeout|deadline exceeded", re.I),
        "timeout",
    ),
    (
        re.compile(
            r"no such file or directory|cannot find the (file|path)|filenotfounderror|"
            r"file not found|does not exist|path does not exist|no such file",
            re.I,
        ),
        "file_not_found",
    ),
    (re.compile(r"is a directory|is not a file", re.I), "expected_file_got_dir"),
    (re.compile(r"traceback|keyerror|typeerror|valueerror|attributeerror", re.I), "runtime_error"),
)

_SUGGESTIONS: dict[str, str] = {
    "repeated_call": (
        "This exact call already failed twice and is blocked. Do not repeat it — "
        "change the arguments, the tool, or the approach."
    ),
    "denied": "The user denied this operation. Ask why or choose a different approach; do not retry as-is.",
    "cancelled": "The run was cancelled. Stop and report status instead of retrying.",
    "bad_arguments": "Arguments did not match the tool schema. Re-read the tool's parameters and pass only the declared fields.",
    "bad_json": "Arguments were not valid JSON. Emit strict JSON with double quotes.",
    "unknown_tool": "That tool is not registered. Pick a name from the available tool list.",
    "read_before_edit": "Read the file with read_file before editing it.",
    "edit_anchor_missing": (
        "The text to replace was not found verbatim. Re-read the file and copy the exact "
        "current snippet (watch whitespace/line endings), or write_file for a full rewrite."
    ),
    "command_not_found": "The executable is not on PATH. Find the correct binary name or use a different tool.",
    "heredoc_unsupported": (
        "cmd.exe on Windows cannot run bash heredocs (<<EOF). Write the content to a "
        "file with write_file and redirect: `python script.py` or `python - < input.txt`."
    ),
    "missing_dependency": "The module is not installed. Install it, or avoid that import.",
    "syntax_error": "The code has a syntax error. Fix the reported line and re-run.",
    "permission_denied": "Permission was refused. Check file locks, sandboxing, or ask the user to grant access.",
    "port_in_use": "The port is taken. Choose another port or stop the process holding it.",
    "timeout": "The operation exceeded its time budget. Narrow the scope or raise the timeout.",
    "file_not_found": "The path does not exist. Use list_directory or search_files to find the real path first.",
    "expected_file_got_dir": "A directory was passed where a file was expected (or the reverse).",
    "runtime_error": "The code raised at runtime. Read the traceback, fix the root cause, then re-run.",
}

_COMMAND_ALIASES: dict[str, tuple[str, ...]] = {
    "python3": ("python", "py"),
    "python": ("py", "python3"),
    "pip3": ("pip", "python -m pip"),
    "pip": ("pip3", "python -m pip"),
    "py": ("python",),
}

_PATH_ARG_TOOLS = {
    "read_file": "path",
    "list_directory": "path",
    "edit_file": "path",
    "write_file": "path",
    "parse_document": "path",
}


@dataclass
class Diagnosis:
    code: str
    suggestion: str
    retry_arguments: dict[str, Any] | None = None
    retry_reason: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def render(self) -> str:
        lines = [f"[diagnosis] {self.code}: {self.suggestion}"]
        if self.extra.get("detail"):
            lines.append(f"[detail] {self.extra['detail']}")
        if self.retry_arguments is not None:
            lines.append(f"[auto-retry] {self.retry_reason}")
        return "\n".join(lines)

    def to_metadata(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "suggestion": self.suggestion}
        if self.retry_arguments is not None:
            payload["auto_retry"] = True
            payload["retry_reason"] = self.retry_reason
        if self.extra:
            payload.update(self.extra)
        return payload


def classify(output: str) -> str:
    text = (output or "").strip()
    if not text:
        return "unknown"
    for pattern, code in _ERROR_PATTERNS:
        if pattern.search(text):
            return code
    return "unknown"


def _first_token(command: str) -> str:
    stripped = (command or "").strip()
    if not stripped:
        return ""
    # Skip leading env assignments like FOO=bar.
    for token in stripped.split():
        if "=" in token and not token.startswith("-"):
            continue
        return token
    return ""


def _command_alias_retry(arguments: dict[str, Any], output: str) -> tuple[dict[str, Any], str] | None:
    command = str(arguments.get("command") or "")
    token = _first_token(command)
    if not token:
        return None
    aliases = _COMMAND_ALIASES.get(token.lower())
    if not aliases:
        return None
    lowered = output.lower()
    if token.lower() not in lowered and "not found" not in lowered and "not recognized" not in lowered:
        return None
    for alias in aliases:
        binary = alias.split()[0]
        if shutil.which(binary) is None:
            continue
        rewritten = re.sub(
            rf"(?<![\w./\\]){re.escape(token)}(?![\w.-])",
            alias,
            command,
            count=1,
        )
        if rewritten != command:
            return (
                {**arguments, "command": rewritten},
                f"'{token}' was not found; retrying once with '{alias}' (verified on PATH).",
            )
    return None


def _scan_workspace_for_basename(root: Path, basename: str) -> list[str]:
    """Find workspace files whose name matches; returns workspace-relative POSIX paths."""
    matches: list[str] = []
    seen = 0
    try:
        for path in root.rglob(basename):
            seen += 1
            if seen > MAX_SCAN_ENTRIES:
                break
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            if not path.is_file():
                continue
            try:
                matches.append(path.relative_to(root).as_posix())
            except ValueError:
                continue
            if len(matches) > 5:
                break
    except (OSError, ValueError):
        return matches
    return matches


def _path_recovery_retry(
    tool_name: str, arguments: dict[str, Any], workspace: Path | None
) -> Diagnosis | None:
    arg_key = _PATH_ARG_TOOLS.get(tool_name)
    if arg_key is None or workspace is None:
        return None
    raw = str(arguments.get(arg_key) or "").strip()
    if not raw:
        return None
    target = Path(raw)
    if target.is_absolute():
        return None
    matches = _scan_workspace_for_basename(workspace, target.name)
    if len(matches) == 1 and matches[0] != raw:
        return Diagnosis(
            code="file_not_found",
            suggestion=_SUGGESTIONS["file_not_found"],
            retry_arguments={**arguments, arg_key: matches[0]},
            retry_reason=f"'{raw}' not found; found a unique match '{matches[0]}' in the workspace — retrying once.",
        )
    if len(matches) > 1:
        return Diagnosis(
            code="file_not_found",
            suggestion=_SUGGESTIONS["file_not_found"],
            extra={"detail": "Ambiguous matches: " + ", ".join(matches[:5])},
        )
    return None


def diagnose_tool_failure(
    tool_name: str,
    arguments: dict[str, Any] | str,
    output: str,
    *,
    workspace: Path | None = None,
    allow_retry: bool = True,
) -> Diagnosis | None:
    """Classify a failed tool call and optionally propose one safe retry."""
    if not isinstance(arguments, dict):
        arguments = {}
    code = classify(output)
    suggestion = _SUGGESTIONS.get(code)
    if suggestion is None:
        if code == "unknown":
            # Nothing structured to add — keep the raw error, no noise.
            return None
        suggestion = "Review the error and change the approach; do not repeat the same call."

    if allow_retry:
        if code == "command_not_found":
            alias_retry = _command_alias_retry(arguments, output)
            if alias_retry is not None:
                new_args, reason = alias_retry
                return Diagnosis(
                    code=code,
                    suggestion=suggestion,
                    retry_arguments=new_args,
                    retry_reason=reason,
                )
        if code == "file_not_found":
            recovered = _path_recovery_retry(tool_name, arguments, workspace)
            if recovered is not None:
                return recovered

    return Diagnosis(code=code, suggestion=suggestion)
