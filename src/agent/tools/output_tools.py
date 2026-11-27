from __future__ import annotations

from typing import Any

from agent.output.formats import export_report_markdown, render_mermaid
from agent.output.engine import OUTPUT_FORMATS, format_final_answer
from agent.tools.base import Tool, ToolResult


class ExportReportTool(Tool):
    name = "export_report"
    description = "Write a structured Markdown report to .agent/reports/."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string"},
                            "body": {"type": "string"},
                            "table": {
                                "type": "array",
                                "items": {"type": "object"},
                            },
                        },
                        "required": ["heading", "body"],
                    },
                },
            },
            "required": ["title", "sections"],
        }

    def run(self, title: str, sections: list[dict[str, Any]], **_: Any) -> ToolResult:
        path = export_report_markdown(title=title, sections=sections)
        return ToolResult(success=True, output=f"Report saved: {path}")


class RenderDiagramTool(Tool):
    name = "render_diagram"
    description = "Save a Mermaid diagram to .agent/diagrams/."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "mermaid": {"type": "string", "description": "Mermaid diagram source"},
            },
            "required": ["title", "mermaid"],
        }

    def run(self, title: str, mermaid: str, **_: Any) -> ToolResult:
        path = render_mermaid(title=title, mermaid=mermaid)
        return ToolResult(success=True, output=f"Diagram saved: {path}")


class FormatOutputTool(Tool):
    name = "format_output"
    description = "Convert text to json, mindmap (Mermaid), or markdown table format."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Source text to format"},
                "format": {
                    "type": "string",
                    "enum": sorted(OUTPUT_FORMATS - {"markdown"}),
                    "description": "Target format",
                },
                "title": {"type": "string", "description": "Optional title for mindmap"},
            },
            "required": ["text", "format"],
        }

    def run(self, text: str, format: str, title: str = "", **_: Any) -> ToolResult:
        try:
            result = format_final_answer(text, fmt=format, title=title)
        except Exception as exc:  # noqa: BLE001 - surfaced to caller
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=result)
