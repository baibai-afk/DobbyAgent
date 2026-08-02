from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.browser import actions
from agent.browser.errors import BrowserNotAvailableError, BrowserSessionError
from agent.browser.session import get_browser_manager, resolve_session
from agent.config import get_settings
from agent.memory import TaskMemory
from agent.security.url_guard import UrlGuardError, validate_http_url
from agent.tools.base import Tool, ToolResult


def _browser_error_result(exc: Exception) -> ToolResult:
    return ToolResult(success=False, output=str(exc))


class BrowserNavigateTool(Tool):
    name = "browser_navigate"
    description = "Open a URL in a headless browser session."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL to open"},
            },
            "required": ["url"],
        }

    def run(self, url: str, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        try:
            validate_http_url(url)
        except UrlGuardError as exc:
            return ToolResult(success=False, output=str(exc))
        try:
            session, session_id = resolve_session(memory)
            message = actions.navigate(session, url)
            return ToolResult(success=True, output=f"{message}\nSession: {session_id}")
        except (BrowserNotAvailableError, BrowserSessionError) as exc:
            return _browser_error_result(exc)


class BrowserScreenshotTool(Tool):
    name = "browser_screenshot"
    description = (
        "Capture a screenshot of the current browser session "
        "(viewport by default; set full_page=true for the entire page)."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Optional save path"},
                "full_page": {
                    "type": "boolean",
                    "description": "Capture the full scrollable page (default false = viewport only)",
                },
            },
        }

    def run(
        self,
        path: str | None = None,
        full_page: bool = False,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        try:
            session, session_id = resolve_session(memory)
            target = Path(path) if path else None
            saved = actions.screenshot(session, target, full_page=full_page)
            return ToolResult(
                success=True,
                output=f"Screenshot saved: {saved}\nSession: {session_id}",
            )
        except (BrowserNotAvailableError, BrowserSessionError) as exc:
            return _browser_error_result(exc)


class BrowserExtractTool(Tool):
    name = "browser_extract"
    description = "Extract visible text from the current browser page."

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        try:
            session, session_id = resolve_session(memory)
            text = actions.extract_text(session, max_chars=settings.web_extract_max_chars)
            return ToolResult(success=True, output=f"Session: {session_id}\n\n{text}")
        except (BrowserNotAvailableError, BrowserSessionError) as exc:
            return _browser_error_result(exc)


class BrowserClickTool(Tool):
    name = "browser_click"
    description = "Click an element by CSS selector in the browser session."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector"},
            },
            "required": ["selector"],
        }

    def run(self, selector: str, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        try:
            session, session_id = resolve_session(memory)
            message = actions.click(session, selector)
            return ToolResult(success=True, output=f"{message}\nSession: {session_id}")
        except (BrowserNotAvailableError, BrowserSessionError) as exc:
            return _browser_error_result(exc)


class BrowserTypeTool(Tool):
    name = "browser_type"
    description = "Type text into an input element by CSS selector."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector"},
                "text": {"type": "string", "description": "Text to type"},
                "clear": {
                    "type": "boolean",
                    "description": "Clear field before typing (default true)",
                },
            },
            "required": ["selector", "text"],
        }

    def run(
        self,
        selector: str,
        text: str,
        clear: bool = True,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        try:
            session, session_id = resolve_session(memory)
            message = actions.type_text(session, selector, text, clear=clear)
            return ToolResult(success=True, output=f"{message}\nSession: {session_id}")
        except (BrowserNotAvailableError, BrowserSessionError) as exc:
            return _browser_error_result(exc)


class BrowserCloseTool(Tool):
    name = "browser_close"
    description = "Close the browser session for this task."

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        if memory is None or not memory.browser_session_id:
            return ToolResult(success=True, output="No browser session to close.")
        get_browser_manager().close(memory.browser_session_id)
        memory.browser_session_id = None
        return ToolResult(success=True, output="Browser session closed.")
