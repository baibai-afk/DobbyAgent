"""Delivery evidence tracking — the "did you actually finish it?" check.

A tool-using agent can declare victory after editing files without ever checking that
the result works. This module defines what counts as *evidence* that work was verified,
and builds the nudge / caveat text used by the finish-task gate in ``agent.loop``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# Tools that count as verification when they succeed.
VERIFICATION_TOOLS = frozenset({"verify_project"})

# Shell commands that count as verification when they exit 0.
VERIFY_COMMAND_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bpytest\b"),
    re.compile(r"\bpython\s+-m\s+pytest\b"),
    re.compile(r"\bnpm\s+(run\s+)?test\b"),
    re.compile(r"\bpnpm\s+(run\s+)?test\b"),
    re.compile(r"\byarn\s+(run\s+)?test\b"),
    re.compile(r"\bvitest\b"),
    re.compile(r"\bjest\b"),
    re.compile(r"\bcargo\s+(test|check|clippy)\b"),
    re.compile(r"\bgo\s+(test|vet|build)\b"),
    re.compile(r"\bdotnet\s+(test|build)\b"),
    re.compile(r"\bmvn\s+\S*(test|verify)\b"),
    re.compile(r"\bgradle\w*\s+\S*test\b"),
    re.compile(r"\bmake\s+(test|check|lint)\b"),
    re.compile(r"\btox\b"),
    re.compile(r"\bruff\s+(check|format)\b"),
    re.compile(r"\bmypy\b"),
    re.compile(r"\beslint\b"),
    re.compile(r"\btsc\b\s*$|\btsc\s+--noEmit\b"),
    re.compile(r"\bpyright\b"),
    re.compile(r"\bflake8\b"),
    re.compile(r"\bpylint\b"),
    re.compile(r"\bblack\s+--check\b"),
    re.compile(r"\bnpm\s+run\s+(lint|typecheck|build)\b"),
)

# Tools whose success means a workspace file changed.
# ``write_spreadsheet`` was missing here for a long time, so deliverables produced
# as CSV/XLSX never entered ``files_changed`` — the finish gate and the delivery
# reviewer were silently skipped for exactly the artifacts that carry facts (rows
# of data) and therefore most need checking.
FILE_MUTATION_TOOLS = frozenset({"write_file", "edit_file", "write_spreadsheet"})

_FILE_PATH_ARG = "path"

# Deliverables whose content is *data*, not code: static code review cannot judge
# these, so they get a data-oriented reviewer prompt instead.
DATA_SUFFIXES = frozenset({".csv", ".tsv", ".xlsx", ".xls", ".json", ".jsonl"})


def is_data_deliverable(path: str) -> bool:
    """True when ``path`` holds rows of data rather than source code."""
    return Path(path).suffix.lower() in DATA_SUFFIXES


def command_of(arguments: dict[str, Any] | None) -> str:
    if not isinstance(arguments, dict):
        return ""
    value = arguments.get("command") or arguments.get("code") or ""
    return value if isinstance(value, str) else str(value or "")


def is_verification_call(tool_name: str, arguments: dict[str, Any] | None) -> bool:
    """True when this successful call is evidence that changes were verified."""
    if tool_name in VERIFICATION_TOOLS:
        return True
    if tool_name not in {"run_command", "run_python"}:
        return False
    command = command_of(arguments).strip()
    if not command:
        return False
    return any(pattern.search(command) for pattern in VERIFY_COMMAND_PATTERNS)


def changed_path(tool_name: str, arguments: dict[str, Any] | None) -> str | None:
    if tool_name not in FILE_MUTATION_TOOLS or not isinstance(arguments, dict):
        return None
    path = arguments.get(_FILE_PATH_ARG)
    if isinstance(path, str) and path.strip():
        return path.strip()
    return None


def build_gate_nudge(changed: list[str], *, auto_verified: bool, verify_failed: bool) -> str:
    """Instruction injected as a user turn when the finish gate blocks completion."""
    listing = ", ".join(changed[:6]) or "the edited files"
    if verify_failed:
        return (
            f"You edited {listing} but the verification run reported failures. "
            "Fix the failures (or explain precisely why they are unrelated and unavoidable), "
            "then re-run the verification. Do not call finish_task again until the check passes."
        )
    if auto_verified:
        return (
            f"Verification was run for the changes in {listing} and passed. "
            "State the verification command and its result in your summary, then call finish_task."
        )
    return (
        f"You edited {listing} but never verified the result. "
        "Run the project's tests/lint (verify_project, or the explicit test command) before finishing. "
        "If no test runner exists, verify with a direct run of the changed artifact and say so explicitly in the summary."
    )


def build_unverified_caveat(changed: list[str], detail: str = "") -> str:
    """Prefix appended to the final answer when the gate was bypassed."""
    listing = ", ".join(sorted(changed)[:6]) or "files"
    suffix = f" Last check: {detail}" if detail else ""
    return (
        f"> ⚠️ 未验证完成：本次修改了 {listing}，但收尾前未能确认验证通过。"
        f"结论可能不完整，建议自行运行测试确认。{suffix}"
    )


def evidence_summary(*, verification_passed: bool, verification_detail: str) -> str:
    if verification_passed:
        return "verification: passed" + (f" ({verification_detail})" if verification_detail else "")
    return "verification: none"


def summarize_verification(output: str) -> str:
    """Compact, quotable evidence line from a verify_project result.

    "verify_project (auto)" told a reviewer nothing about *what* ran, so it could
    not judge whether the check covered the change. Keep the real command and the
    most informative result line instead.
    """
    import json

    command = ""
    preview = output or ""
    try:
        payload = json.loads(output)
    except (TypeError, ValueError):
        payload = None
    if isinstance(payload, dict):
        command = str(payload.get("command") or "")
        preview = str(payload.get("preview") or "")

    lines = [line.strip() for line in preview.splitlines() if line.strip()]
    result = ""
    for line in reversed(lines):
        lowered = line.lower()
        if any(token in lowered for token in ("passed", "failed", "error", "ok", "success")):
            result = line
            break
    if not result and lines:
        result = lines[-1]

    parts: list[str] = []
    if command:
        parts.append(f"`{command}`")
    if result:
        parts.append(result[:160])
    return "verify_project (auto) → " + (" · ".join(parts) if parts else "passed")


# --- Independent pre-delivery review ---------------------------------------------

REVIEW_VERDICT_RE = re.compile(r"VERDICT\s*[:：]\s*(PASS|FAIL)", re.IGNORECASE)


def build_review_task(changed: list[str], *, verification_detail: str = "") -> str:
    """Task text handed to the ``reviewer`` sub-agent before delivery."""
    listing = ", ".join(changed[:8]) or "the edited files"
    evidence = verification_detail or "unknown"
    return (
        "Independent pre-delivery review. Another agent just edited these files: "
        f"{listing}.\nVerification reported: {evidence}.\n\n"
        "Read the changed files and use git_diff to inspect the actual changes. Look for: "
        "obvious bugs, broken references or imports, unfinished TODO/FIXME left behind, "
        "missing error handling on new code paths, and whether the claimed verification "
        "really exercises the change.\n\n"
        "Do NOT modify anything. End your reply with exactly one final line:\n"
        "VERDICT: PASS\n"
        "or\n"
        "VERDICT: FAIL — <one-sentence reason and the concrete problem>"
    )


def parse_review_verdict(text: str | None) -> str:
    """Return 'pass', 'fail', or 'unknown' from a reviewer reply."""
    match = REVIEW_VERDICT_RE.search(text or "")
    if not match:
        return "unknown"
    return match.group(1).lower()


def review_reason(text: str | None) -> str:
    """Extract the one-line reason after a FAIL verdict (best effort)."""
    match = re.search(r"VERDICT\s*[:：]\s*FAIL\s*[—\-–:]?\s*(.*)", text or "", re.IGNORECASE)
    reason = match.group(1).strip() if match else ""
    if not reason:
        return "the reviewer reported problems; see its notes above."
    return reason[:200]


def build_review_nudge(changed: list[str], *, reason: str) -> str:
    """Instruction injected as a user turn when the review blocks delivery."""
    listing = ", ".join(changed[:6]) or "the edited files"
    return (
        f"An independent review of {listing} found problems before delivery: {reason} "
        "Fix the reported issues, re-run the verification, then call finish_task again."
    )

