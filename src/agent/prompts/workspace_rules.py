from __future__ import annotations

from pathlib import Path

WORKSPACE_RULE_FILES = (
    "AGENTS.md",
    ".agent/RULES.md",
    "CONTRIBUTING.md",
)

MAX_WORKSPACE_RULES_CHARS = 4000


def load_workspace_rules_section(workspace: Path) -> str:
    """Load project-local coding rules into the system prompt when present."""
    parts: list[str] = []
    for name in WORKSPACE_RULE_FILES:
        path = workspace / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if text:
            parts.append(f"### {name}\n{text}")

    if not parts:
        return ""

    combined = "\n\n".join(parts)
    if len(combined) > MAX_WORKSPACE_RULES_CHARS:
        combined = combined[:MAX_WORKSPACE_RULES_CHARS] + "\n...(truncated)"

    return f"\nWorkspace rules (must follow):\n{combined}\n"
