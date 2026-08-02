from __future__ import annotations

import re
from pathlib import Path

from agent.config import get_settings

DEFAULT_MEMORY = """# User

# Project

# Conventions

"""


def memory_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "MEMORY.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ensure_memory_file() -> Path:
    """Create .agent/MEMORY.md with default sections when missing."""
    path = memory_path()
    if not path.is_file():
        path.write_text(DEFAULT_MEMORY, encoding="utf-8")
    return path


def read_memory(*, section: str | None = None) -> str:
    path = memory_path()
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    if not section:
        return text.strip()
    marker = f"# {section.strip()}"
    if marker not in text:
        return ""
    parts = text.split("# ")
    for part in parts:
        if part.startswith(section.strip()):
            body = part.split("\n", 1)
            return body[1].strip() if len(body) > 1 else ""
    return ""


def memory_summary(max_chars: int | None = None) -> str:
    settings = get_settings()
    limit = max_chars or settings.memory_summary_max_chars
    text = read_memory()
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 20].rstrip() + "\n...(truncated)"


def update_memory(content: str, *, section: str | None = None, append: bool = True) -> None:
    path = memory_path()
    if not path.is_file():
        path.write_text(DEFAULT_MEMORY, encoding="utf-8")

    if section is None:
        existing = path.read_text(encoding="utf-8")
        if append and existing.strip():
            path.write_text(existing.rstrip() + "\n\n" + content.strip() + "\n", encoding="utf-8")
        else:
            path.write_text(content.strip() + "\n", encoding="utf-8")
        return

    text = path.read_text(encoding="utf-8")
    marker = f"# {section.strip()}"
    if marker not in text:
        text = text.rstrip() + f"\n\n{marker}\n\n{content.strip()}\n"
        path.write_text(text, encoding="utf-8")
        return

    lines = text.splitlines()
    out: list[str] = []
    in_section = False
    replaced = False
    for line in lines:
        if line.startswith("# ") and line.strip() != marker:
            if in_section and not replaced:
                out.append(content.strip())
                replaced = True
            in_section = False
        if line.strip() == marker:
            in_section = True
            out.append(line)
            if not append:
                out.append("")
            continue
        if in_section and not append:
            continue
        out.append(line)
    if in_section and not replaced:
        out.append(content.strip())
    path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")


def forget_memory(*, section: str | None = None) -> None:
    path = memory_path()
    if not path.is_file():
        return
    if section is None:
        path.write_text(DEFAULT_MEMORY, encoding="utf-8")
        return
    update_memory("", section=section, append=False)


_RECALL_SECTIONS = ("User", "Project", "Conventions")


def recall_cross_memory(goal: str, *, max_fallback_chars: int = 400) -> str:
    goal_lower = goal.lower()
    hits: list[str] = []
    for section in _RECALL_SECTIONS:
        if section.lower() in goal_lower or _section_relevant_for_goal(section, goal_lower):
            body = read_memory(section=section)
            if body:
                hits.append(f"## {section}\n{body}")
    if hits:
        return "\n\n".join(hits)
    summary = memory_summary(max_chars=max_fallback_chars)
    return summary if summary else ""


def _section_relevant_for_goal(section: str, goal_lower: str) -> bool:
    tokens = re.findall(r"\w+", section.lower())
    return any(t in goal_lower for t in tokens if len(t) > 2)
