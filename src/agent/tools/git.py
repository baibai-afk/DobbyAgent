"""Native Git tools.

Structured access to the repository the agent is working in, so it does not have to
hand-assemble ``git ...`` strings through ``run_command`` (which loses structure and
needs approval). Read-only tools run without approval; ``git_add`` / ``git_commit``
are write operations and go through the normal approval path.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.tools.base import Tool, ToolResult

MAX_OUTPUT_CHARS = 20_000
DEFAULT_TIMEOUT = 60

# Refs/paths handed to git must never start with "-" (option injection).
_UNSAFE_ARG = re.compile(r"^-\S")
# Very defensive ref check: no whitespace, no shell metacharacters, no leading dash.
_SAFE_REF = re.compile(r"^[A-Za-z0-9_./^~@{}\-]*$")


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + f"\n...[truncated, {len(text)} chars total]"


def _reject_unsafe(value: str, *, what: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if _UNSAFE_ARG.match(value):
        return f"Invalid {what}: '{value}' must not start with '-'."
    return None


def _split_paths(raw: str) -> list[str]:
    if not raw:
        return []
    parts: list[str] = []
    for chunk in re.split(r"[,\n]", raw):
        item = chunk.strip()
        if item:
            parts.append(item)
    return parts


def _run_git(args: list[str], *, timeout: int = DEFAULT_TIMEOUT) -> ToolResult:
    """Run git in the workspace and return a ToolResult."""
    workspace = get_settings().resolve_workspace()
    if not git_available():
        return ToolResult(
            success=False,
            output="git is not installed or not on PATH. Install Git, or use run_command instead.",
        )
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ToolResult(success=False, output=f"git {' '.join(args)} timed out after {timeout}s")
    except OSError as exc:  # pragma: no cover - platform dependent
        return ToolResult(success=False, output=f"Failed to run git: {exc}")

    stdout = (proc.stdout or "").rstrip()
    stderr = (proc.stderr or "").rstrip()
    body = stdout
    if stderr:
        body = f"{body}\n[stderr]\n{stderr}" if body else f"[stderr]\n{stderr}"
    if proc.returncode != 0:
        hint = ""
        if "not a git repository" in (stderr + stdout).lower():
            hint = "\nHint: workspace is not a git repository. Run `git init` first if intended."
        return ToolResult(
            success=False,
            output=_truncate(f"git {' '.join(args)} failed (exit {proc.returncode})\n{body}{hint}"),
        )
    if not body:
        body = "(no output)"
    return ToolResult(success=True, output=_truncate(body))


_available_cache: bool | None = None


def git_available() -> bool:
    """True when a usable ``git`` binary is on PATH (cached)."""
    global _available_cache
    if _available_cache is not None:
        return _available_cache
    try:
        proc = subprocess.run(
            ["git", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        _available_cache = proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        _available_cache = False
    return _available_cache


def reset_git_availability_cache() -> None:
    """Test helper: force the next ``git_available`` call to re-probe."""
    global _available_cache
    _available_cache = None


class GitStatusTool(Tool):
    name = "git_status"
    description = (
        "Show the repository working-tree status (branch + changed/untracked files). "
        "Read-only, no approval needed. Use it before committing or when reporting what changed."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    def run(self, **_: Any) -> ToolResult:
        res = _run_git(["status", "--porcelain=v1", "--branch"])
        if not res.success:
            return res
        lines = [line for line in res.output.splitlines()]
        if len(lines) <= 1:
            return ToolResult(success=True, output=f"{res.output}\n\nWorking tree clean.")
        changed = sum(1 for line in lines[1:] if line.strip())
        return ToolResult(
            success=True,
            output=f"{res.output}\n\n{changed} changed/untracked path(s).",
        )


class GitDiffTool(Tool):
    name = "git_diff"
    description = (
        "Show a unified diff (unstaged by default, staged=true for the index). "
        "Read-only, no approval needed. Use stat_only=true for a quick file-level summary."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Optional single path to limit the diff"},
                "staged": {"type": "boolean", "description": "Diff the staged index instead"},
                "stat_only": {"type": "boolean", "description": "Only show the diffstat"},
                "ref": {"type": "string", "description": "Optional ref/range, e.g. HEAD~1 or main..HEAD"},
            },
            "required": [],
        }

    def run(
        self,
        path: str = "",
        staged: bool = False,
        stat_only: bool = False,
        ref: str = "",
        **_: Any,
    ) -> ToolResult:
        args = ["diff"]
        if staged:
            args.append("--staged")
        if stat_only:
            args.append("--stat")
        if ref:
            ref = ref.strip()
            if _UNSAFE_ARG.match(ref) or not _SAFE_REF.match(ref):
                return ToolResult(success=False, output=f"Invalid ref: '{ref}'.")
            args.append(ref)
        if path:
            bad = _reject_unsafe(path, what="path")
            if bad:
                return ToolResult(success=False, output=bad)
            args.extend(["--", path.strip()])
        return _run_git(args)


class GitLogTool(Tool):
    name = "git_log"
    description = (
        "Show recent commit history (oneline by default). "
        "Read-only, no approval needed."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "How many commits (default 20, max 100)"},
                "path": {"type": "string", "description": "Optional path filter"},
                "full": {"type": "boolean", "description": "Show full commit messages instead of oneline"},
            },
            "required": [],
        }

    def run(self, limit: int = 20, path: str = "", full: bool = False, **_: Any) -> ToolResult:
        try:
            count = int(limit)
        except (TypeError, ValueError):
            count = 20
        count = max(1, min(count, 100))
        args = ["log", f"-n{count}"]
        if full:
            args.append("--stat")
        else:
            args.append("--oneline")
        if path:
            bad = _reject_unsafe(path, what="path")
            if bad:
                return ToolResult(success=False, output=bad)
            args.extend(["--", path.strip()])
        return _run_git(args)


class GitShowTool(Tool):
    name = "git_show"
    description = (
        "Show a single object (commit, tag, or ref). Defaults to HEAD. "
        "Read-only, no approval needed."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "Ref to show (default HEAD)"},
                "stat_only": {"type": "boolean", "description": "Only show the diffstat"},
            },
            "required": [],
        }

    def run(self, ref: str = "HEAD", stat_only: bool = False, **_: Any) -> ToolResult:
        target = (ref or "HEAD").strip()
        if _UNSAFE_ARG.match(target) or not _SAFE_REF.match(target):
            return ToolResult(success=False, output=f"Invalid ref: '{target}'.")
        args = ["show", target]
        if stat_only:
            args.append("--stat")
        return _run_git(args)


class GitBranchTool(Tool):
    name = "git_branch"
    description = (
        "List local (and remote) branches with tracking info and show the current branch. "
        "Read-only, no approval needed."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "all": {"type": "boolean", "description": "Include remote branches"},
            },
            "required": [],
        }

    def run(self, all: bool = False, **_: Any) -> ToolResult:  # noqa: A002 - schema key
        current = _run_git(["rev-parse", "--abbrev-ref", "HEAD"])
        args = ["branch", "-vv"]
        if all:
            args.append("-a")
        res = _run_git(args)
        if not res.success:
            return res
        header = current.output.strip() if current.success else "unknown"
        return ToolResult(success=True, output=f"Current branch: {header}\n\n{res.output}")


class GitAddTool(Tool):
    name = "git_add"
    description = (
        "Stage paths for commit. Pass a comma/newline separated list, or '.' for everything. "
        "Modifies the index, so it requires user approval."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "paths": {"type": "string", "description": "Paths to stage, e.g. 'src/a.py, tests/b.py' or '.'"},
            },
            "required": ["paths"],
        }

    def run(self, paths: str, **_: Any) -> ToolResult:
        items = _split_paths(paths)
        if not items:
            return ToolResult(success=False, output="No paths given to stage.")
        for item in items:
            bad = _reject_unsafe(item, what="path")
            if bad:
                return ToolResult(success=False, output=bad)
        res = _run_git(["add", "--", *items])
        if not res.success:
            return res
        status = _run_git(["status", "--porcelain=v1"])
        staged = 0
        if status.success:
            staged = sum(1 for line in status.output.splitlines() if line and line[0] not in (" ", "?"))
        return ToolResult(
            success=True,
            output=f"Staged: {', '.join(items)}\n{staged} path(s) currently staged.\n\n{res.output}".rstrip(),
        )


class GitCommitTool(Tool):
    name = "git_commit"
    description = (
        "Create a commit with the given message. Optionally stage paths first (same syntax as git_add). "
        "Does not push. Modifies repository history, so it requires user approval."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Commit message"},
                "paths": {"type": "string", "description": "Optional paths to stage before committing"},
            },
            "required": ["message"],
        }

    def run(self, message: str, paths: str = "", **_: Any) -> ToolResult:
        text = (message or "").strip()
        if not text:
            return ToolResult(success=False, output="Commit message is required.")
        if paths:
            items = _split_paths(paths)
            for item in items:
                bad = _reject_unsafe(item, what="path")
                if bad:
                    return ToolResult(success=False, output=bad)
            if items:
                add_res = _run_git(["add", "--", *items])
                if not add_res.success:
                    return add_res
        # Keep the message as a single argv entry (no shell involved).
        res = _run_git(["commit", "-m", text])
        if not res.success:
            low = res.output.lower()
            if "user.email" in low or "please tell me who you are" in low:
                return ToolResult(
                    success=False,
                    output=(
                        f"{res.output}\nHint: git identity is not configured. Ask the user to set it:\n"
                        "  git config user.email \"you@example.com\"\n"
                        "  git config user.name \"Your Name\""
                    ),
                )
            if "nothing to commit" in low or "no changes added" in low:
                return ToolResult(
                    success=False,
                    output=f"{res.output}\nHint: stage changes first with git_add, or pass paths= to git_commit.",
                )
            return res
        head = _run_git(["log", "-n1", "--oneline"])
        summary = head.output.strip() if head.success else ""
        return ToolResult(success=True, output=f"{res.output}\n\n{summary}".strip())


class GitRestoreTool(Tool):
    name = "git_restore"
    description = (
        "Discard local changes by restoring working-tree files to a committed state "
        "(like `git restore`). Pass paths, or '.' for everything. "
        "Destructive: overwrites local edits, so it requires user approval."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "paths": {"type": "string", "description": "Paths to restore, e.g. 'src/a.py' or '.'"},
                "ref": {"type": "string", "description": "Source revision (default HEAD)"},
                "staged": {
                    "type": "boolean",
                    "description": "Also restore the index (unstage the paths)",
                    "default": False,
                },
            },
            "required": ["paths"],
        }

    def run(
        self, paths: str, ref: str = "HEAD", staged: bool = False, **_: Any
    ) -> ToolResult:
        items = _split_paths(paths)
        if not items:
            return ToolResult(success=False, output="No paths given to restore.")
        for item in items:
            bad = _reject_unsafe(item, what="path")
            if bad:
                return ToolResult(success=False, output=bad)
        if ref:
            bad = _reject_unsafe(ref, what="ref")
            if bad:
                return ToolResult(success=False, output=bad)
        args = ["restore"]
        if ref:
            args += ["--source", ref]
        if staged:
            args += ["--staged", "--worktree"]
        args += ["--", *items]
        res = _run_git(args)
        if not res.success:
            return res
        status = _run_git(["status", "--porcelain=v1"])
        tail = status.output if status.success else ""
        return ToolResult(success=True, output=f"{res.output}\n\n{tail}".strip())


class GitStashTool(Tool):
    name = "git_stash"
    description = (
        "Manage the stash: action='push' (save changes, default), 'pop' (restore the "
        "latest), 'list', or 'drop'. push/pop/drop change the working tree, so they "
        "require user approval; list is read-only."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["push", "pop", "list", "drop"],
                    "default": "push",
                },
                "message": {"type": "string", "description": "Optional stash message (for push)"},
            },
            "required": [],
        }

    def run(self, action: str = "push", message: str = "", **_: Any) -> ToolResult:
        act = (action or "push").strip().lower()
        if act == "list":
            return _run_git(["stash", "list"])
        if act == "push":
            args = ["stash", "push"]
            if (message or "").strip():
                args += ["-m", message.strip()]
            return _run_git(args)
        if act == "pop":
            return _run_git(["stash", "pop"])
        if act == "drop":
            return _run_git(["stash", "drop"])
        return ToolResult(
            success=False,
            output=f"Unknown stash action '{action}'. Use push|pop|list|drop.",
        )


class GitSwitchTool(Tool):
    name = "git_switch"
    description = (
        "Switch to a branch, or create and switch with create=true. Uses `git switch`. "
        "Changes the working tree, so it requires user approval."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "branch": {"type": "string", "description": "Branch name"},
                "create": {
                    "type": "boolean",
                    "description": "Create the branch if it does not exist",
                    "default": False,
                },
            },
            "required": ["branch"],
        }

    def run(self, branch: str, create: bool = False, **_: Any) -> ToolResult:
        name = (branch or "").strip()
        if not name:
            return ToolResult(success=False, output="Branch name is required.")
        bad = _reject_unsafe(name, what="branch")
        if bad:
            return ToolResult(success=False, output=bad)
        args = ["switch"]
        if create:
            args.append("-c")
        args.append(name)
        res = _run_git(args)
        if not res.success:
            low = res.output.lower()
            if "unknown subcommand" in low or "is not a git command" in low:
                fallback = ["checkout", "-b" if create else "", name]
                return _run_git([item for item in fallback if item])
            return res
        current = _run_git(["rev-parse", "--abbrev-ref", "HEAD"])
        head = current.output.strip() if current.success else name
        return ToolResult(success=True, output=f"{res.output}\nNow on: {head}".strip())


GIT_TOOL_CLASSES: list[type[Tool]] = [
    GitStatusTool,
    GitDiffTool,
    GitLogTool,
    GitShowTool,
    GitBranchTool,
    GitAddTool,
    GitCommitTool,
    GitRestoreTool,
    GitStashTool,
    GitSwitchTool,
]

GIT_READONLY_TOOL_NAMES = frozenset({
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
})

GIT_WRITE_TOOL_NAMES = frozenset({
    "git_add",
    "git_commit",
    "git_restore",
    "git_stash",
    "git_switch",
})


def git_repo_present(workspace: Path | None = None) -> bool:
    """Cheap check so the registry can skip git tools outside a repository."""
    root = workspace or get_settings().resolve_workspace()
    try:
        return (Path(root) / ".git").exists()
    except OSError:  # pragma: no cover - defensive
        return False
