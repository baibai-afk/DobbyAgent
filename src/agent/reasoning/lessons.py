from __future__ import annotations

import re
import time
from pathlib import Path

from agent.config import get_settings

DEFAULT_LESSONS = """# ToolFailure

# GoalBlocked

# WrongApproach

"""

VALID_CATEGORIES = frozenset({"ToolFailure", "GoalBlocked", "WrongApproach"})


def lessons_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "LESSONS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def read_lessons(*, category: str | None = None) -> str:
    path = lessons_path()
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    if not category:
        return text.strip()
    marker = f"# {category.strip()}"
    if marker not in text:
        return ""
    parts = text.split("# ")
    for part in parts:
        if part.startswith(category.strip()):
            body = part.split("\n", 1)
            return body[1].strip() if len(body) > 1 else ""
    return ""


def lessons_summary(goal: str, *, max_chars: int | None = None) -> str:
    settings = get_settings()
    limit = max_chars or settings.lessons_max_chars
    text = read_lessons()
    if not text:
        return ""
    goal_lower = goal.lower()
    lines = text.splitlines()
    hits: list[str] = []
    current_section = ""
    for line in lines:
        if line.startswith("# "):
            current_section = line[2:].strip()
            continue
        if not line.strip():
            continue
        if not goal_lower or _line_relevant(line, goal_lower):
            prefix = f"[{current_section}] " if current_section else ""
            hits.append(prefix + line.strip())
    if not hits:
        hits = [line.strip() for line in lines if line.strip() and not line.startswith("# ")]
    summary = "\n".join(hits[:12])
    if len(summary) <= limit:
        return summary
    return summary[: limit - 20].rstrip() + "\n...(truncated)"


def record_lesson(*, category: str, summary: str, context: str = "") -> None:
    cat = category.strip()
    if cat not in VALID_CATEGORIES:
        cat = "ToolFailure"
    path = lessons_path()
    if not path.is_file():
        path.write_text(DEFAULT_LESSONS, encoding="utf-8")
    stamp = time.strftime("%Y-%m-%d %H:%M")
    entry = f"- ({stamp}) {summary.strip()}"
    if context.strip():
        entry += f" — {context.strip()}"
    text = path.read_text(encoding="utf-8")
    marker = f"# {cat}"
    if marker not in text:
        text = text.rstrip() + f"\n\n{marker}\n\n{entry}\n"
        path.write_text(text, encoding="utf-8")
        return
    lines = text.splitlines()
    out: list[str] = []
    inserted = False
    for line in lines:
        out.append(line)
        if line.strip() == marker and not inserted:
            out.append("")
            out.append(entry)
            inserted = True
    if not inserted:
        out.append(entry)
    path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")


def _line_relevant(line: str, goal_lower: str) -> bool:
    tokens = re.findall(r"\w+", line.lower())
    return any(t in goal_lower for t in tokens if len(t) > 2)
