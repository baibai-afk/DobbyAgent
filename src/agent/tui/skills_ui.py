from __future__ import annotations

from agent.config import get_settings
from agent.skills.registry import get_skill_registry
from agent.skills.writer import SkillWriteError, write_skill


def load_skill_rows() -> list[dict[str, str]]:
    registry = get_skill_registry(reload=True)
    rows: list[dict[str, str]] = []
    for skill in registry.list():
        rows.append(
            {
                "name": skill.name,
                "source": skill.source,
                "description": skill.description,
                "path": str(skill.path),
            }
        )
    return sorted(rows, key=lambda item: item["name"])


def format_skill_row(row: dict[str, str]) -> str:
    return f"{row['name']} ({row['source']}): {row['description']}"


def init_skill(name: str, description: str) -> tuple[str | None, str | None]:
    name = name.strip()
    if not name:
        return None, "Enter a skill name."
    settings = get_settings()
    body = f"""# {name.replace("-", " ").title()}

Describe the workflow steps the agent should follow when this skill applies.

1. Step one
2. Step two
3. Call `finish_task` with a summary when done.
"""
    try:
        path = write_skill(
            name,
            description.strip() or "Describe when the agent should use this skill",
            body,
            workspace=settings.resolve_workspace(),
        )
    except SkillWriteError as exc:
        return None, str(exc)
    return str(path), None
