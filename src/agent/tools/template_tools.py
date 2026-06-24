from __future__ import annotations

import json
from typing import Any

from agent.config import get_settings
from agent.templates.packs import list_template_packs
from agent.tools.base import Tool, ToolResult


class ListTemplatesTool(Tool):
    name = "list_templates"
    description = "List available goal/schedule template packs."

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.templates_enabled:
            return ToolResult(success=False, output="Templates are disabled.")
        packs = list_template_packs()
        lines = [
            f"- {pack.get('name')}: {pack.get('description', '')}"
            + (" (builtin)" if pack.get("builtin") else "")
            for pack in packs
        ]
        return ToolResult(success=True, output="\n".join(lines) or "No templates.")


class ApplyTemplateTool(Tool):
    name = "apply_template"
    description = "Load a template pack goal or schedule definition."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Template pack name"},
                "mode": {
                    "type": "string",
                    "enum": ["goal", "schedule", "both"],
                    "default": "goal",
                },
            },
            "required": ["name"],
        }

    def run(self, name: str, mode: str = "goal", **_: Any) -> ToolResult:
        from agent.templates.packs import apply_template

        settings = get_settings()
        if not settings.templates_enabled:
            return ToolResult(success=False, output="Templates are disabled.")
        try:
            payload = apply_template(name, mode=mode)
        except ValueError as exc:
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=json.dumps(payload, ensure_ascii=False, indent=2))
