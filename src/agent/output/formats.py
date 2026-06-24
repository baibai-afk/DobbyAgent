from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from agent.config import get_settings


def reports_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def diagrams_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "diagrams"
    path.mkdir(parents=True, exist_ok=True)
    return path


def export_report_markdown(
    *,
    title: str,
    sections: list[dict[str, Any]],
) -> Path:
    lines = [f"# {title.strip()}", "", f"_Generated {time.strftime('%Y-%m-%d %H:%M')}_", "", "## Contents"]
    for index, section in enumerate(sections, start=1):
        lines.append(f"{index}. {section.get('heading', f'Section {index}')}")
    lines.append("")
    for section in sections:
        heading = section.get("heading", "Section")
        body = section.get("body", "")
        lines.append(f"## {heading}")
        lines.append("")
        lines.append(str(body).strip())
        lines.append("")
        table = section.get("table")
        if isinstance(table, list) and table:
            lines.append(_markdown_table(table))
            lines.append("")
    target = reports_dir() / f"report-{int(time.time())}.md"
    target.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return target


def render_mermaid(*, title: str, mermaid: str) -> Path:
    safe = re.sub(r"[^\w\-]+", "-", title.strip().lower()) or "diagram"
    target = diagrams_dir() / f"{safe}-{int(time.time())}.mmd"
    content = mermaid.strip()
    if not content.startswith("```"):
        content = f"```mermaid\n{content}\n```\n"
    target.write_text(content, encoding="utf-8")
    return target


def _markdown_table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    headers = list(rows[0].keys())
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(h, "")) for h in headers) + " |")
    return "\n".join(lines)
