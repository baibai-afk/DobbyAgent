from __future__ import annotations

import re
from pathlib import Path

from agent.skills.registry import get_skill_registry

SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class SkillWriteError(ValueError):
    pass


def validate_skill_name(name: str) -> None:
    if not SKILL_NAME_RE.match(name):
        raise SkillWriteError(
            "Invalid skill name. Use lowercase letters, digits, hyphens, underscores."
        )


def format_skill_markdown(
    name: str,
    description: str,
    body: str,
    *,
    keywords: str | None = None,
) -> str:
    lines = [
        "---",
        f"name: {name}",
        f"description: {description}",
    ]
    if keywords:
        lines.append(f"keywords: {keywords}")
    lines.extend(["---", "", body.strip(), ""])
    return "\n".join(lines)


def write_skill(
    name: str,
    description: str,
    body: str,
    *,
    workspace: Path,
    keywords: str | None = None,
    overwrite: bool = False,
) -> Path:
    validate_skill_name(name)
    description = description.strip()
    body = body.strip()
    if not description:
        raise SkillWriteError("Skill description is required.")
    if not body:
        raise SkillWriteError("Skill body is required.")

    skill_dir = workspace / ".agent" / "skills" / name
    skill_file = skill_dir / "SKILL.md"
    if skill_file.exists() and not overwrite:
        raise SkillWriteError(f"Skill already exists: {skill_file}")

    skill_dir.mkdir(parents=True, exist_ok=True)
    content = format_skill_markdown(name, description, body, keywords=keywords)
    skill_file.write_text(content, encoding="utf-8")
    get_skill_registry(reload=True)
    return skill_file
