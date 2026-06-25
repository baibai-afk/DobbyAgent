from __future__ import annotations

from pathlib import Path

from agent.config import get_settings
from agent.skills.registry import get_skill_registry
from agent.skills.writer import SkillWriteError, write_skill


def init_skill(name: str, description: str, *, workspace: Path | None = None) -> tuple[str | None, str | None]:
    name = name.strip()
    if not name:
        return None, "Enter a skill name."
    ws = workspace or get_settings().resolve_workspace()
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
            workspace=ws,
        )
    except SkillWriteError as exc:
        return None, str(exc)
    except OSError as exc:
        return None, f"Failed to write skill: {exc}"
    try:
        get_skill_registry(reload=True)
    except (OSError, ValueError):
        pass
    return str(path), None
