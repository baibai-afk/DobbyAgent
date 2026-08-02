from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.tools.base import Tool, ToolResult
from agent.web.search import search_web


def _truncate_web_output(output: str) -> str:
    settings = get_settings()
    max_chars = settings.web_extract_max_chars
    if len(output) <= max_chars:
        return output
    return output[: max_chars - 20] + "\n...(truncated)"


class WebSearchTool(Tool):
    name = "web_search"
    description = (
        "Search the web and return titles, URLs, and snippets. "
        "Runs duckduckgo/bing/google in parallel and returns the first good hit."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "max_results": {
                    "type": "integer",
                    "description": "Maximum results (default from settings)",
                },
            },
            "required": ["query"],
        }

    def run(self, query: str, max_results: int | None = None, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.web_search_enabled:
            return ToolResult(success=False, output="Web search is disabled.")

        limit = max_results or settings.web_search_max_results
        try:
            results = search_web(
                query,
                max_results=limit,
                backends=settings.web_search_backends,
                timeout=settings.web_search_timeout,
                retries=settings.web_search_retries,
                region=settings.web_search_region,
            )
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))

        if not results:
            return ToolResult(
                success=False,
                output=(
                    "No results found. Check network/proxy or set WEB_SEARCH_BACKENDS "
                    "(e.g. bing,google). Install deps: pip install -e \".[web]\""
                ),
            )

        lines: list[str] = []
        for index, item in enumerate(results, start=1):
            title = item.get("title", "")
            href = item.get("href", item.get("link", item.get("url", "")))
            body = item.get("body", item.get("snippet", ""))
            lines.append(f"{index}. {title}\n   URL: {href}\n   {body}")

        return ToolResult(success=True, output=_truncate_web_output("\n\n".join(lines)))
