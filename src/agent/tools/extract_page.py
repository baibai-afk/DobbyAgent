from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.security.url_guard import UrlGuardError, validate_http_url
from agent.tools.base import Tool, ToolResult
from agent.web.extract import extract_page_content


def _truncate_web_output(output: str) -> str:
    settings = get_settings()
    max_chars = settings.web_extract_max_chars
    if len(output) <= max_chars:
        return output
    return output[: max_chars - 20] + "\n...(truncated)"


class ExtractPageTool(Tool):
    name = "extract_page"
    description = (
        "Fetch a URL and extract main article text. "
        "For JavaScript-heavy pages use browser_navigate + browser_extract."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Page URL to fetch"},
            },
            "required": ["url"],
        }

    def run(self, url: str, **_: Any) -> ToolResult:
        settings = get_settings()
        try:
            validate_http_url(url)
        except UrlGuardError as exc:
            return ToolResult(success=False, output=str(exc))
        try:
            title, extracted = extract_page_content(
                url,
                timeout=float(settings.web_search_timeout),
            )
        except RuntimeError as exc:
            return ToolResult(
                success=False,
                output=f"{exc}. Try browser_navigate + browser_extract.",
            )

        output = f"Title: {title}\nURL: {url}\n\n{extracted}"
        return ToolResult(success=True, output=_truncate_web_output(output))
