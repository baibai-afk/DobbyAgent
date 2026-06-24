from __future__ import annotations

from typing import Any

from agent.prompts.profiles import list_prompt_profiles, load_prompt_profile
from agent.tools.base import Tool, ToolResult


class ListPromptProfilesTool(Tool):
    name = "list_prompt_profiles"
    description = "List installed prompt profiles for the main agent."

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, **_: Any) -> ToolResult:
        profiles = list_prompt_profiles()
        if not profiles:
            return ToolResult(success=True, output="No prompt profiles installed. Use `agent prompts init`.")
        lines = [f"- {p['name']}: {p.get('description', '')}" for p in profiles]
        return ToolResult(success=True, output="\n".join(lines))


class ApplyPromptProfileTool(Tool):
    name = "apply_prompt_profile"
    description = "Switch the session prompt profile overlay (does not change .env)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Profile name, or 'default' to clear overlay.",
                },
            },
            "required": ["name"],
        }

    def run(self, name: str, **_: Any) -> ToolResult:
        normalized = name.strip()
        if normalized == "default":
            return ToolResult(
                success=True,
                output="Prompt profile cleared for this session (use default).",
                metadata={"prompt_profile": "default"},
            )
        profile = load_prompt_profile(normalized)
        if profile is None:
            return ToolResult(success=False, output=f"Unknown prompt profile: {normalized}")
        return ToolResult(
            success=True,
            output=f"Applied prompt profile: {profile.name} — {profile.description}",
            metadata={"prompt_profile": profile.name},
        )
