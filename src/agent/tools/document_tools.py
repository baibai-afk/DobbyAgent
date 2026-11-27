from __future__ import annotations
import logging


from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.ingest.parsers import parse_document
from agent.tools.base import Tool, ToolResult

logger = logging.getLogger(__name__)


def _resolve_path(path: str) -> Path:
    settings = get_settings()
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    return settings.resolve_workspace() / candidate


class ParseDocumentTool(Tool):
    name = "parse_document"
    description = "Parse PDF, DOCX, XLSX, or HTML into text (requires docs extra for binary formats)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to document in workspace"},
            },
            "required": ["path"],
        }

    def run(self, path: str, **_: Any) -> ToolResult:
        target = _resolve_path(path)
        if not target.is_file():
            return ToolResult(success=False, output=f"File not found: {path}")
        try:
            result = parse_document(target)
        except (ValueError, RuntimeError) as exc:
            return ToolResult(success=False, output=str(exc))
        header = f"Format: {result.format}"
        if result.pages is not None:
            header += f", pages: {result.pages}"
        if result.warnings:
            header += f"\nWarnings: {'; '.join(result.warnings)}"
        settings = get_settings()
        if settings.rag_enabled:
            try:
                from agent.rag.index import index_file

                index_file(path)
            except Exception:
                logger.debug("run suppressed exception", exc_info=True)
        return ToolResult(success=True, output=f"{header}\n\n{result.text}")
