from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.memory import TaskMemory
from agent.skills.registry import get_skill_registry
from agent.skills.writer import SkillWriteError, write_skill
from agent.tools.base import Tool, ToolResult

SKILL_BODY_MAX_CHARS = 4000


class ListSkillsTool(Tool):
    name = "list_skills"
    description = "List available Agent Skills (workflow guides) with name and description."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional filter by name or description",
                },
            },
        }

    def run(self, query: str | None = None, **_: Any) -> ToolResult:
        registry = get_skill_registry()
        skills = registry.search(query) if query else registry.list()
        if not skills:
            return ToolResult(success=True, output="No skills found.")
        lines = [f"- {s.name}: {s.description} (source: {s.source})" for s in skills]
        return ToolResult(success=True, output="\n".join(lines))


class LoadSkillTool(Tool):
    name = "load_skill"
    description = (
        "Load a skill workflow guide into context. Use when a task matches a skill description."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Skill name from list_skills"},
            },
            "required": ["name"],
        }

    def run(self, name: str, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        registry = get_skill_registry()
        skill = registry.get(name)
        if skill is None:
            available = ", ".join(s.name for s in registry.list()) or "(none)"
            return ToolResult(
                success=False,
                output=f"Skill '{name}' not found. Available: {available}",
            )

        if memory is not None and name not in memory.loaded_skills:
            memory.loaded_skills.append(name)

        body = skill.body
        if len(body) > SKILL_BODY_MAX_CHARS:
            body = body[:SKILL_BODY_MAX_CHARS] + "\n...(truncated)"

        return ToolResult(
            success=True,
            output=f"Loaded skill '{skill.name}'.\n\n{body}",
        )


class SaveSkillTool(Tool):
    name = "save_skill"
    description = (
        "Save a reusable workflow skill to .agent/skills/ for future sessions. "
        "Use after solving a non-trivial problem with steps others can follow."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Skill id (lowercase, hyphens/underscores)",
                },
                "description": {
                    "type": "string",
                    "description": "One-line description for list_skills matching",
                },
                "body": {
                    "type": "string",
                    "description": "Markdown workflow: when to use, steps, pitfalls, tools",
                },
                "keywords": {
                    "type": "string",
                    "description": "Optional comma-separated keywords for search",
                },
            },
            "required": ["name", "description", "body"],
        }

    def run(
        self,
        name: str,
        description: str,
        body: str,
        keywords: str | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        try:
            path = write_skill(
                name,
                description,
                body,
                workspace=settings.resolve_workspace(),
                keywords=keywords,
            )
        except SkillWriteError as exc:
            return ToolResult(success=False, output=str(exc))

        if memory is not None:
            memory.skill_saved = name

        return ToolResult(
            success=True,
            output=f"Saved skill '{name}' to {path}. Future tasks can load it via list_skills / load_skill.",
        )


def maybe_auto_load_skill(goal: str, memory: TaskMemory) -> str | None:
    settings = get_settings()
    if not settings.skills_auto_match or memory.loaded_skills:
        return None
    registry = get_skill_registry()
    match = registry.best_match(goal)
    if match is None:
        return None
    if match.name not in memory.loaded_skills:
        memory.loaded_skills.append(match.name)
    return match.name
