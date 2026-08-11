from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent.browser import actions
from agent.browser.errors import BrowserNotAvailableError, BrowserSessionError
from agent.browser.session import (
    browser_thread_call,
    get_browser_manager,
    is_playwright_thread_error,
    reset_browser_manager,
    resolve_session,
)
from agent.config import get_settings
from agent.memory import TaskMemory
from agent.security.url_guard import UrlGuardError, validate_http_url
from agent.tools.base import Tool, ToolResult


def _browser_error_result(exc: Exception) -> ToolResult:
    return ToolResult(success=False, output=str(exc))


def _thread_error_in_result(result: ToolResult) -> bool:
    if is_playwright_thread_error(Exception(result.output)):
        return True
    lowered = result.output.lower()
    return "cannot switch to a different thread" in lowered


def _browser_tool_call(build_output: Callable[[], str]) -> ToolResult:
    """Run a full browser operation on the Playwright thread."""

    def attempt() -> ToolResult:
        try:
            return ToolResult(success=True, output=build_output())
        except (BrowserNotAvailableError, BrowserSessionError) as exc:
            return _browser_error_result(exc)

    result = browser_thread_call(attempt)
    if result.success or not _thread_error_in_result(result):
        return result
    reset_browser_manager()
    retry = browser_thread_call(attempt)
    if retry.success or not _thread_error_in_result(retry):
        return retry
    return _browser_error_result(
        BrowserSessionError(
            "Browser thread error persisted after reset. Try browser_close then navigate again."
        )
    )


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

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.navigate(session, url)
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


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
        target = Path(path) if path else None

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            saved = actions.screenshot(session, target, full_page=full_page)
            return f"Screenshot saved: {saved}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserExtractTool(Tool):
    name = "browser_extract"
    description = "Extract visible text from the current browser page."

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            text = actions.extract_text(session, max_chars=settings.web_extract_max_chars)
            return f"Session: {session_id}\n\n{text}"

        return _browser_tool_call(build_output)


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

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.click(session, selector)
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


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

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.type_text(session, selector, text, clear=clear)
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserCloseTool(Tool):
    name = "browser_close"
    description = "Close the browser session for this task."

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        if memory is None or not memory.browser_session_id:
            return ToolResult(success=True, output="No browser session to close.")
        session_id = memory.browser_session_id

        def build_output() -> str:
            get_browser_manager().close(session_id)
            return "Browser session closed."

        result = _browser_tool_call(build_output)
        if result.success:
            memory.browser_session_id = None
        return result
