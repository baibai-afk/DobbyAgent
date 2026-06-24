from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.browser.errors import BrowserSessionError
from agent.browser.session import BrowserSession, new_screenshot_path


def navigate(session: BrowserSession, url: str) -> str:
    try:
        session.page.goto(url, wait_until="domcontentloaded")
        title = session.page.title()
        return f"Navigated to {url}\nTitle: {title}"
    except Exception as exc:
        raise BrowserSessionError(f"Navigate failed: {exc}") from exc


def screenshot(session: BrowserSession, path: Path | None = None) -> Path:
    target = path or new_screenshot_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        session.page.screenshot(path=str(target), full_page=True)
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
        session.page.click(selector, timeout=session.page.timeout)
        return f"Clicked: {selector}"
    except Exception as exc:
        raise BrowserSessionError(f"Click failed on '{selector}': {exc}") from exc


def type_text(session: BrowserSession, selector: str, text: str, *, clear: bool = True) -> str:
    try:
        if clear:
            session.page.fill(selector, text)
        else:
            session.page.type(selector, text)
        return f"Typed into {selector}"
    except Exception as exc:
        raise BrowserSessionError(f"Type failed on '{selector}': {exc}") from exc
