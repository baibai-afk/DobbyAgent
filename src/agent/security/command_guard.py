"""Hard deny for unambiguously destructive shell commands and Python snippets.

The approval flow is a *soft* gate — it warns and asks. That is the right
default for ordinary commands, but a handful of operations (wiping a disk,
dropping a database, running a fork bomb) are unrecoverable, so a single
mis-clicked "approve" is catastrophic. This module adds a hard deny that runs
*before* approval and cannot be waved through.

Design notes:
- Patterns are deliberately narrow. ``rm -rf /tmp/build`` must pass; only
  root-class targets are blocked. False positives here are far worse than a
  missed exotic case, because they break normal work.
- ``run_python`` is covered too, since ``os.system("rm -rf /")`` bypasses the
  shell tool entirely. Inline code is scanned both for direct destructive API
  calls and for embedded destructive shell strings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class CommandRisk:
    """A matched destructive pattern."""

    category: str
    reason_en: str
    reason_zh: str


_ROOT_CLASS = (
    r"(?:/(?:\s|\*|$)"
    r"|~(?:\s|\*|$)"
    r"|\$HOME|\$\{HOME\}"
    r"|\.\.?(?:\s|\*|$)"
    r"|/(?:bin|boot|dev|etc|home|lib|lib64|opt|proc|root|sbin|srv|sys|usr|var)(?:\s|\*|$)"
    r"|[a-zA-Z]:[\\/](?:\s|\*|$))"
)

# rm with both recursive and force flags targeting a root-class path.
# Lookaheads guarantee `-r` and `-f` appear (in any combination: -rf, -fr, -r -f).
_DESTRUCTIVE_RM = re.compile(
    r"\brm\s+"
    r"(?=[^|;&\n]*-[a-zA-Z]*r)"
    r"(?=[^|;&\n]*-[a-zA-Z]*f)"
    r"[^|;&\n]*?\s"
    + _ROOT_CLASS,
    re.IGNORECASE,
)

_WIN_DELETE = re.compile(
    r"\b(?:del|erase|rd|rmdir)\b[^|;&\n]*?/[a-z]*[sq][a-z]*[^|;&\n]*?\s+"
    r"[a-zA-Z]:[\\/]?(?:\s|\*|$)",
    re.IGNORECASE,
)

_WIN_FORMAT = re.compile(r"\bformat\s+[a-zA-Z]:", re.IGNORECASE)

_DISK_WRITE = re.compile(
    r"\b(?:mkfs(?:\.\w+)?|fdisk|diskpart|parted)\b"
    r"|\bdd\b[^|;&\n]*\bof\s*=\s*/dev/(?:sd|nvme|hd|vd|disk)"
    r"|>\s*/dev/(?:sd|nvme|hd|vd)",
    re.IGNORECASE,
)

_DB_DESTROY = re.compile(
    r"\bdrop\s+(?:database|schema)\b"
    r"|\btruncate\s+table\b",
    re.IGNORECASE,
)

_SYSTEM_CONTROL = re.compile(
    r"(?:^|[;&|]\s*|\bsudo\s+)(?:shutdown|reboot|halt|poweroff)\b"
    r"|\b(?:Stop-Computer|Restart-Computer)\b"
    r"|\bshutdown\.exe\b",
    re.IGNORECASE,
)

_FORK_BOMB = re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:")

_MASS_PERMISSION = re.compile(
    r"\bch(?:mod|own)\s+(?:-[a-zA-Z]+\s+)*\S+\s+/(?:\s|\*|$)",
    re.IGNORECASE,
)

# Python-level destructive calls that never touch the shell text.
_PY_DESTRUCTIVE = (
    re.compile(
        r"shutil\.rmtree\s*\(\s*['\"](?:/|~|[a-zA-Z]:[\\/])['\"]",
        re.IGNORECASE,
    ),
    re.compile(
        r"os\.(?:remove|unlink|rmdir|removedirs)\s*\(\s*['\"]/(?:bin|boot|dev|etc|home|lib|opt|root|sbin|usr|var)\b",
        re.IGNORECASE,
    ),
)

_SHELL_RULES: tuple[tuple[re.Pattern[str], CommandRisk], ...] = (
    (
        _DESTRUCTIVE_RM,
        CommandRisk(
            "filesystem_wipe",
            "recursive force-delete of a root-level path",
            "对根级路径执行递归强制删除",
        ),
    ),
    (
        _WIN_DELETE,
        CommandRisk(
            "filesystem_wipe",
            "recursive force-delete of a drive root",
            "对盘符根目录执行递归强制删除",
        ),
    ),
    (
        _WIN_FORMAT,
        CommandRisk(
            "disk_format",
            "formatting a drive",
            "格式化磁盘分区",
        ),
    ),
    (
        _DISK_WRITE,
        CommandRisk(
            "disk_format",
            "raw write or partition operation on a block device",
            "对块设备做裸写或分区操作",
        ),
    ),
    (
        _DB_DESTROY,
        CommandRisk(
            "data_destroy",
            "dropping/truncating a database or table",
            "删除或清空数据库/数据表",
        ),
    ),
    (
        _SYSTEM_CONTROL,
        CommandRisk(
            "system_control",
            "shutting down or rebooting the machine",
            "关机或重启本机",
        ),
    ),
    (
        _FORK_BOMB,
        CommandRisk(
            "resource_exhaustion",
            "fork bomb",
            "fork 炸弹",
        ),
    ),
    (
        _MASS_PERMISSION,
        CommandRisk(
            "permission_damage",
            "rewriting permissions/ownership of a root-level path",
            "重写根级路径的权限/属主",
        ),
    ),
)


def scan_command(command: str) -> CommandRisk | None:
    """Return the first matching risk for a shell command, or ``None``."""
    text = (command or "").strip()
    if not text:
        return None
    for pattern, risk in _SHELL_RULES:
        if pattern.search(text):
            return risk
    return None


def scan_python_code(code: str) -> CommandRisk | None:
    """Return the first matching risk for inline Python, or ``None``.

    Covers both direct destructive API calls and destructive shell strings
    passed to ``os.system`` / ``subprocess``.
    """
    text = code or ""
    if not text:
        return None
    for pattern in _PY_DESTRUCTIVE:
        if pattern.search(text):
            return CommandRisk(
                "filesystem_wipe",
                "destructive filesystem API call on a system path",
                "对系统路径调用破坏性文件操作",
            )
    # A destructive shell command embedded in a Python string literal. Quotes
    # would hide the end-of-string anchor ("rm -rf /"), and a call wrapper like
    # os.system(...) would hide the command-start anchor — normalise both to
    # separators before matching.
    normalized = re.sub(r"['\"`]", " ", text)
    normalized = re.sub(r"[()]", ";", normalized)
    return scan_command(normalized)


def block_message(risk: CommandRisk, locale: str = "en") -> str:
    """Human-readable block notice, bilingual by locale."""
    if locale == "zh":
        return (
            f"⛔ 已拦截高风险命令（{risk.reason_zh}）。该操作不可逆，"
            "系统禁止执行；如确需运行，请手动在终端完成。"
        )
    return (
        f"⛔ Blocked a high-risk command ({risk.reason_en}). "
        "This operation is irreversible and the agent is not allowed to run it — "
        "run it manually in a terminal if you really need it."
    )
