from __future__ import annotations

import base64
import time
from typing import Any

from agent.browser.actions import click_at, navigate, sync_page_state, type_text, type_text_global
from agent.browser.errors import BrowserSessionError
from agent.browser.session import (
    BrowserSession,
    browser_thread_call,
    get_browser_manager,
)
from agent.security.url_guard import validate_http_url


def _resolve_browser_session_id(session_id: str | None, memory: Any | None) -> str | None:
    if memory is not None:
        browser_id = getattr(memory, "browser_session_id", None)
        if browser_id:
            return str(browser_id)
    if session_id:
        return session_id
    return None


def get_live_browser_state(
    session_id: str | None,
    *,
    memory: Any | None = None,
    force_screenshot: bool = False,
) -> dict[str, Any] | None:
    browser_id = _resolve_browser_session_id(session_id, memory)
    if not browser_id:
        return None

    def _state() -> dict[str, Any] | None:
        session = get_browser_manager().get(browser_id)
        if session is None:
            return None
        sync_page_state(session, capture_screenshot=force_screenshot)
        return _session_state(session)

    return browser_thread_call(_state)


def _session_state(session: BrowserSession) -> dict[str, Any]:
    return {
        "active": True,
        "session_id": session.session_id,
        "url": session.last_url,
        "title": session.last_title,
        "screenshot": session.last_screenshot_b64,
        "viewport_width": session.viewport_width,
        "viewport_height": session.viewport_height,
        "screenshot_at": session.last_screenshot_at,
    }


def user_navigate(
    session_id: str,
    url: str,
    *,
    memory: Any | None = None,
) -> dict[str, Any]:
    validate_http_url(url)
    browser_id = _resolve_browser_session_id(session_id, memory) or session_id

    def _nav() -> dict[str, Any]:
        manager = get_browser_manager()
        session = manager.get_or_create(browser_id)
        if memory is not None:
            memory.browser_session_id = session.session_id
        navigate(session, url)
        sync_page_state(session, capture_screenshot=True)
        return _session_state(session)

    return browser_thread_call(_nav)


def user_click(
    session_id: str,
    x: float,
    y: float,
    *,
    memory: Any | None = None,
    normalized: bool = True,
) -> dict[str, Any]:
    browser_id = _resolve_browser_session_id(session_id, memory) or session_id

    def _click() -> dict[str, Any]:
        session = get_browser_manager().get(browser_id)
        if session is None:
            raise BrowserSessionError("No active browser session.")
        click_at(session, x, y, normalized=normalized)
        sync_page_state(session, capture_screenshot=True)
        return _session_state(session)

    return browser_thread_call(_click)


def user_type(
    session_id: str,
    text: str,
    *,
    selector: str | None = None,
    memory: Any | None = None,
    clear: bool = True,
) -> dict[str, Any]:
    browser_id = _resolve_browser_session_id(session_id, memory) or session_id

    def _type() -> dict[str, Any]:
        session = get_browser_manager().get(browser_id)
        if session is None:
            raise BrowserSessionError("No active browser session.")
        if selector:
            type_text(session, selector, text, clear=clear)
        else:
            type_text_global(session, text)
        sync_page_state(session, capture_screenshot=True)
        return _session_state(session)

    return browser_thread_call(_type)


def capture_screenshot_png(session_id: str, *, memory: Any | None = None) -> bytes:
    browser_id = _resolve_browser_session_id(session_id, memory) or session_id

    def _shot() -> bytes:
        session = get_browser_manager().get(browser_id)
        if session is None:
            raise BrowserSessionError("No active browser session.")
        png = session.page.screenshot(type="png")
        sync_page_state(session, capture_screenshot=False)
        session.last_screenshot_b64 = base64.b64encode(png).decode("ascii")
        session.last_screenshot_at = time.monotonic()
        return png

    return browser_thread_call(_shot)
