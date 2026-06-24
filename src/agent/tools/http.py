from __future__ import annotations

from typing import Any

import httpx

from agent.config import get_settings
from agent.security.url_guard import UrlGuardError, validate_http_url
from agent.tools.base import Tool, ToolResult


class HttpRequestTool(Tool):
    name = "http_request"
    description = "Send an HTTP GET or POST request and return the response body (truncated)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Request URL"},
                "method": {
                    "type": "string",
                    "enum": ["GET", "POST"],
                    "description": "HTTP method",
                    "default": "GET",
                },
                "body": {
                    "type": "string",
                    "description": "Optional request body for POST",
                },
                "headers": {
                    "type": "object",
                    "description": "Optional HTTP headers",
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["url"],
        }

    def run(
        self,
        url: str,
        method: str = "GET",
        body: str | None = None,
        headers: dict[str, str] | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.http_enabled:
            return ToolResult(success=False, output="HTTP requests are disabled.")

        method = method.upper()
        if method not in {"GET", "POST"}:
            return ToolResult(success=False, output=f"Unsupported method: {method}")

        try:
            validate_http_url(url)
        except UrlGuardError as exc:
            return ToolResult(success=False, output=str(exc))

        def _redirect_hook(response: httpx.Response) -> None:
            try:
                validate_http_url(str(response.url))
            except UrlGuardError as exc:
                raise httpx.RequestError(str(exc), request=response.request) from exc

        try:
            with httpx.Client(
                timeout=30.0,
                follow_redirects=True,
                event_hooks={"response": [_redirect_hook]},
            ) as client:
                if method == "GET":
                    response = client.get(url, headers=headers)
                else:
                    response = client.post(url, content=body or "", headers=headers)

            content = response.text
            max_bytes = settings.http_max_response_bytes
            if len(content.encode("utf-8")) > max_bytes:
                content = content[:max_bytes] + "\n...[truncated]"

            output = (
                f"[status] {response.status_code}\n"
                f"[headers] {dict(response.headers)}\n"
                f"[body]\n{content}"
            )
            success = 200 <= response.status_code < 400
            return ToolResult(success=success, output=output)
        except httpx.HTTPError as exc:
            return ToolResult(success=False, output=f"HTTP request failed: {exc}")
