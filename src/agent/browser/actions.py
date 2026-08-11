from __future__ import annotations

import base64
import time
from pathlib import Path

from agent.browser.errors import BrowserSessionError
from agent.browser.session import BrowserSession, new_screenshot_path
from agent.config import get_settings

_SCREENSHOT_MIN_INTERVAL_S = 0.8


def sync_page_state(session: BrowserSession, *, capture_screenshot: bool = True) -> None:
    try:
        session.last_url = session.page.url
        session.last_title = session.page.title()
        viewport = session.page.viewport_size
        if viewport:
            session.viewport_width = int(viewport.get("width") or session.viewport_width)
            session.viewport_height = int(viewport.get("height") or session.viewport_height)
        if capture_screenshot:
            now = time.monotonic()
            if now - session.last_screenshot_at >= _SCREENSHOT_MIN_INTERVAL_S:
                png = session.page.screenshot(type="png")
                session.last_screenshot_b64 = base64.b64encode(png).decode("ascii")
                session.last_screenshot_at = now
    except Exception:
        pass


def navigate(session: BrowserSession, url: str) -> str:
    settings = get_settings()
    try:
        session.page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=settings.browser_navigation_timeout_ms,
        )
        title = session.page.title()
        sync_page_state(session, capture_screenshot=True)
        return f"Navigated to {url}\nTitle: {title}"
    except Exception as exc:
        raise BrowserSessionError(f"Navigate failed: {exc}") from exc


def screenshot(session: BrowserSession, path: Path | None = None, *, full_page: bool = False) -> Path:
    target = path or new_screenshot_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        session.page.screenshot(path=str(target), full_page=full_page)
        sync_page_state(session, capture_screenshot=True)
        return target
    except Exception as exc:
        raise BrowserSessionError(f"Screenshot failed: {exc}") from exc


def extract_text(session: BrowserSession, max_chars: int = 8000) -> str:
    try:
        sync_page_state(session, capture_screenshot=False)
        title = session.page.title()
        url = session.page.url
        body = session.page.inner_text("body")
        text = f"URL: {url}\nTitle: {title}\n\n{body}"
        if len(text) > max_chars:
            return text[: max_chars - 20] + "\n...(truncated)"
        return text
    except Exception as exc:
        raise BrowserSessionError(f"Extract failed: {exc}") from exc


def click(session: BrowserSession, selector: str) -> str:
    try:
        session.page.click(selector)
        sync_page_state(session, capture_screenshot=True)
        return f"Clicked: {selector}"
    except Exception as exc:
        raise BrowserSessionError(f"Click failed on '{selector}': {exc}") from exc


def click_at(
    session: BrowserSession,
    x: float,
    y: float,
    *,
    normalized: bool = True,
) -> str:
    try:
        if normalized:
            px = x * session.viewport_width
            py = y * session.viewport_height
        else:
            px, py = x, y
        session.page.mouse.click(px, py)
        sync_page_state(session, capture_screenshot=True)
        return f"Clicked at ({px:.0f}, {py:.0f})"
    except Exception as exc:
        raise BrowserSessionError(f"Click failed at ({x}, {y}): {exc}") from exc


def type_text(session: BrowserSession, selector: str, text: str, *, clear: bool = True) -> str:
    try:
        if clear:
            session.page.fill(selector, text)
        else:
            session.page.locator(selector).press_sequentially(text)
        sync_page_state(session, capture_screenshot=True)
        return f"Typed into {selector}"
    except Exception as exc:
        raise BrowserSessionError(f"Type failed on '{selector}': {exc}") from exc


def type_text_global(session: BrowserSession, text: str) -> str:
    try:
        session.page.keyboard.type(text)
        sync_page_state(session, capture_screenshot=True)
        return "Typed text into focused element"
    except Exception as exc:
        raise BrowserSessionError(f"Type failed: {exc}") from exc
