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
                "wait_until": {
                    "type": "string",
                    "enum": ["domcontentloaded", "load", "networkidle"],
                    "description": "Navigation wait strategy (default domcontentloaded, then settle)",
                },
            },
            "required": ["url"],
        }

    def run(
        self,
        url: str,
        wait_until: str = "domcontentloaded",
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        try:
            validate_http_url(url)
        except UrlGuardError as exc:
            return ToolResult(success=False, output=str(exc))
        strategy = wait_until if wait_until in {"domcontentloaded", "load", "networkidle"} else "domcontentloaded"

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.navigate(session, url, wait_until=strategy)  # type: ignore[arg-type]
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
    description = (
        "Extract visible text and interactive elements (links, buttons, inputs) "
        "from the current browser page."
    )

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


class BrowserSnapshotTool(Tool):
    name = "browser_snapshot"
    description = (
        "List clickable links, buttons, and form fields on the current page with CSS selectors."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "max_items": {
                    "type": "integer",
                    "description": "Maximum elements to return (default 40)",
                },
            },
        }

    def run(self, max_items: int = 40, memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        limit = max(5, min(max_items, 80))

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            snapshot = actions.page_snapshot(session, max_items=limit)
            return f"Session: {session_id}\n\n{snapshot}"

        return _browser_tool_call(build_output)


class BrowserWaitTool(Tool):
    name = "browser_wait"
    description = "Wait for a selector, visible text, or network idle before the next browser action."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector to wait for"},
                "text": {"type": "string", "description": "Visible text to wait for"},
                "state": {
                    "type": "string",
                    "enum": ["visible", "hidden", "attached", "detached"],
                    "description": "Selector state (default visible)",
                },
                "timeout_ms": {"type": "integer", "description": "Optional timeout in ms"},
            },
        }

    def run(
        self,
        selector: str | None = None,
        text: str | None = None,
        state: str = "visible",
        timeout_ms: int | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        if not selector and not text:
            pass  # network idle
        wait_state = state if state in {"visible", "hidden", "attached", "detached"} else "visible"

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.wait_for(
                session,
                selector=selector,
                text=text,
                state=wait_state,  # type: ignore[arg-type]
                timeout_ms=timeout_ms,
            )
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserScrollTool(Tool):
    name = "browser_scroll"
    description = "Scroll the page or a scrollable element to reveal more content."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "direction": {
                    "type": "string",
                    "enum": ["down", "up", "top", "bottom"],
                    "description": "Scroll direction (default down)",
                },
                "amount": {
                    "type": "integer",
                    "description": "Pixels to scroll for up/down (default 700)",
                },
                "selector": {
                    "type": "string",
                    "description": "Optional scrollable element CSS selector",
                },
            },
        }

    def run(
        self,
        direction: str = "down",
        amount: int = 700,
        selector: str | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        scroll_dir = direction if direction in {"down", "up", "top", "bottom"} else "down"

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.scroll(
                session,
                scroll_dir,  # type: ignore[arg-type]
                amount=max(100, min(amount, 5000)),
                selector=selector,
            )
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserPressTool(Tool):
    name = "browser_press"
    description = "Press a keyboard key in the page (Enter, Tab, Escape, ArrowDown, etc.)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Key name, e.g. Enter, Tab, Escape"},
                "selector": {
                    "type": "string",
                    "description": "Optional element to focus before pressing the key",
                },
            },
            "required": ["key"],
        }

    def run(
        self,
        key: str,
        selector: str | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        if not key.strip():
            return ToolResult(success=False, output="key is required")

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.press_key(session, key.strip(), selector=selector)
            return f"{message}\nSession: {session_id}"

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
                "submit": {
                    "type": "boolean",
                    "description": "Press Enter after typing (default false)",
                },
            },
            "required": ["selector", "text"],
        }

    def run(
        self,
        selector: str,
        text: str,
        clear: bool = True,
        submit: bool = False,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.type_text(session, selector, text, clear=clear, submit=submit)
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


class BrowserHoverTool(Tool):
    name = "browser_hover"
    description = "Hover over an element by CSS selector (e.g. to open a dropdown menu)."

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
            message = actions.hover(session, selector)
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserSelectTool(Tool):
    name = "browser_select"
    description = "Select an option in a <select> dropdown by value, label, or index."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "CSS selector for the select element"},
                "value": {"type": "string", "description": "Option value attribute"},
                "label": {"type": "string", "description": "Visible option label"},
                "index": {"type": "integer", "description": "Zero-based option index"},
            },
            "required": ["selector"],
        }

    def run(
        self,
        selector: str,
        value: str | None = None,
        label: str | None = None,
        index: int | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.select_option(
                session,
                selector,
                value=value,
                label=label,
                index=index,
            )
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserEvaluateTool(Tool):
    name = "browser_evaluate"
    description = "Run JavaScript in the page context and return the serialized result."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "JavaScript expression or function body to evaluate",
                },
                "arg": {
                    "description": "Optional JSON-serializable argument passed to the expression",
                },
            },
            "required": ["expression"],
        }

    def run(
        self,
        expression: str,
        arg: Any = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")
        if not expression.strip():
            return ToolResult(success=False, output="expression is required")

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.evaluate_js(session, expression, arg=arg)
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)


class BrowserFillFormTool(Tool):
    name = "browser_fill_form"
    description = (
        "Fill multiple form fields in one step. Each field: {selector, value, type?} "
        "where type is text|select|checkbox (default text)."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "fields": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "selector": {"type": "string"},
                            "value": {},
                            "type": {"type": "string", "enum": ["text", "select", "checkbox"]},
                            "label": {"type": "string", "description": "For select fields"},
                            "index": {"type": "integer", "description": "For select fields"},
                        },
                        "required": ["selector"],
                    },
                    "description": "Fields to fill",
                },
                "submit_selector": {
                    "type": "string",
                    "description": "Optional submit button selector to click after filling",
                },
            },
            "required": ["fields"],
        }

    def run(
        self,
        fields: list[dict[str, Any]],
        submit_selector: str | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.browser_enabled:
            return ToolResult(success=False, output="Browser tools are disabled.")

        def build_output() -> str:
            session, session_id = resolve_session(memory)
            message = actions.fill_form(session, fields, submit_selector=submit_selector)
            return f"{message}\nSession: {session_id}"

        return _browser_tool_call(build_output)
