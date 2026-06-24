from __future__ import annotations

import json
from typing import Any

from agent.config import get_settings
from agent.rag.index import semantic_search
from agent.tools.base import Tool, ToolResult


class SemanticSearchTool(Tool):
    name = "semantic_search"
    description = "Semantic search over indexed workspace documents (.agent/rag index)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language query"},
                "top_k": {
                    "type": "integer",
                    "description": "Number of results",
                    "default": 8,
                },
                "collection": {
                    "type": "string",
                    "description": "Optional collection name to filter results",
                },
            },
            "required": ["query"],
        }

    def run(
        self,
        query: str,
        top_k: int = 8,
        collection: str | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.rag_enabled and not settings.kb_enabled:
            return ToolResult(
                success=False,
                output="RAG is disabled. Run `agent index` after enabling RAG or KB.",
            )
        results = semantic_search(query, top_k=top_k, collection=collection)
        if not results:
            return ToolResult(success=True, output="No indexed results. Run `agent index` first.")
        return ToolResult(success=True, output=json.dumps(results, ensure_ascii=False, indent=2))
