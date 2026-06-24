from __future__ import annotations

import json
from typing import Any

from agent.config import get_settings
from agent.rag.index import semantic_search
from agent.tools.base import Tool, ToolResult


class KbSearchTool(Tool):
    name = "kb_search"
    description = (
        "Semantic search over the knowledge base with optional collection filter. "
        "Returns citation blocks with path, chunk index, score, and content."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural language query"},
                "collection": {
                    "type": "string",
                    "description": "Optional collection name (e.g. ops, default, memory)",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results",
                    "default": 8,
                },
            },
            "required": ["query"],
        }

    def run(
        self,
        query: str,
        collection: str | None = None,
        top_k: int = 8,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.kb_enabled and not settings.rag_enabled:
            return ToolResult(
                success=False,
                output="Knowledge base is disabled. Set KB_ENABLED=true or RAG_ENABLED=true.",
            )
        results = semantic_search(
            query,
            top_k=top_k,
            collection=collection,
            include_content=True,
        )
        if not results:
            return ToolResult(success=True, output="No indexed results. Run `agent kb upload` or `agent index`.")
        return ToolResult(success=True, output=json.dumps(results, ensure_ascii=False, indent=2))


class KbAnswerTool(Tool):
    name = "kb_answer"
    description = (
        "Search the knowledge base and return evidence for answering a question. "
        "Returns insufficient-evidence message when top score is below threshold."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Question to answer from KB"},
                "collection": {
                    "type": "string",
                    "description": "Optional collection name",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of chunks to retrieve",
                    "default": 5,
                },
            },
            "required": ["question"],
        }

    def run(
        self,
        question: str,
        collection: str | None = None,
        top_k: int = 5,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.kb_enabled and not settings.rag_enabled:
            return ToolResult(
                success=False,
                output="Knowledge base is disabled. Set KB_ENABLED=true or RAG_ENABLED=true.",
            )
        results = semantic_search(
            question,
            top_k=top_k,
            collection=collection,
            include_content=True,
        )
        if not results:
            return ToolResult(
                success=True,
                output="证据不足：知识库中未找到相关内容。请上传文档或运行 `agent kb sync`。",
            )
        best_score = results[0]["score"]
        if best_score < settings.kb_qna_min_score:
            return ToolResult(
                success=True,
                output=(
                    f"证据不足：最高相关度 {best_score:.2f} 低于阈值 {settings.kb_qna_min_score}。"
                    "无法基于私有资料可靠作答。"
                ),
            )
        lines = [
            f"Top score: {best_score:.4f} (threshold {settings.kb_qna_min_score})",
            "Answer only from the citations below. Cite path and chunk_index.",
            "",
        ]
        for item in results:
            lines.append(
                f"[{item['collection']}] {item['path']}#{item['chunk_index']} "
                f"(score={item['score']})\n{item.get('content', item['excerpt'])}"
            )
            lines.append("")
        return ToolResult(success=True, output="\n".join(lines))
