from __future__ import annotations

from pathlib import Path

from agent.browser.errors import BrowserSessionError
from agent.browser.session import BrowserSession, new_screenshot_path
from agent.config import get_settings


def navigate(session: BrowserSession, url: str) -> str:
    settings = get_settings()
    try:
        session.page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=settings.browser_navigation_timeout_ms,
        )
        title = session.page.title()
        return f"Navigated to {url}\nTitle: {title}"
    except Exception as exc:
        raise BrowserSessionError(f"Navigate failed: {exc}") from exc


def screenshot(session: BrowserSession, path: Path | None = None, *, full_page: bool = False) -> Path:
    target = path or new_screenshot_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        session.page.screenshot(path=str(target), full_page=full_page)
        return target
    except Exception as exc:
        raise BrowserSessionError(f"Screenshot failed: {exc}") from exc


def extract_text(session: BrowserSession, max_chars: int = 8000) -> str:
    try:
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
        return f"Clicked: {selector}"
    except Exception as exc:
        raise BrowserSessionError(f"Click failed on '{selector}': {exc}") from exc


def type_text(session: BrowserSession, selector: str, text: str, *, clear: bool = True) -> str:
    try:
        if clear:
            session.page.fill(selector, text)
        else:
            session.page.locator(selector).press_sequentially(text)
        return f"Typed into {selector}"
    except Exception as exc:
        raise BrowserSessionError(f"Type failed on '{selector}': {exc}") from exc
