from __future__ import annotations

from agent.config import get_settings
from agent.skills.init import init_skill as create_skill_template
from agent.skills.registry import get_skill_registry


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
    return create_skill_template(name, description)
