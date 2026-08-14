from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Literal

from agent.browser.errors import BrowserSessionError
from agent.browser.session import BrowserSession, new_screenshot_path
from agent.browser.snapshot import collect_interactive_elements, format_interactive_snapshot
from agent.config import get_settings

_SCREENSHOT_MIN_INTERVAL_S = 0.8
WaitUntil = Literal["domcontentloaded", "load", "networkidle"]
ScrollDirection = Literal["down", "up", "top", "bottom"]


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


def _settle_page(session: BrowserSession) -> None:
    try:
        session.page.wait_for_load_state("networkidle", timeout=5_000)
    except Exception:
        try:
            session.page.wait_for_load_state("load", timeout=3_000)
        except Exception:
            pass


def navigate(
    session: BrowserSession,
    url: str,
    *,
    wait_until: WaitUntil = "domcontentloaded",
) -> str:
    settings = get_settings()
    try:
        session.page.goto(
            url,
            wait_until=wait_until,
            timeout=settings.browser_navigation_timeout_ms,
        )
        if wait_until != "networkidle":
            _settle_page(session)
        title = session.page.title()
        sync_page_state(session, capture_screenshot=True)
        return f"Navigated to {url}\nTitle: {title}"
    except Exception as exc:
        raise BrowserSessionError(f"Navigate failed: {exc}") from exc


def wait_for(
    session: BrowserSession,
    *,
    selector: str | None = None,
    text: str | None = None,
    state: Literal["visible", "hidden", "attached", "detached"] = "visible",
    timeout_ms: int | None = None,
) -> str:
    settings = get_settings()
    timeout = timeout_ms or settings.browser_timeout_ms
    try:
        if selector:
            session.page.locator(selector).first.wait_for(state=state, timeout=timeout)
            sync_page_state(session, capture_screenshot=True)
            return f"Ready: selector {selector!r} is {state}"
        if text:
            session.page.get_by_text(text, exact=False).first.wait_for(state="visible", timeout=timeout)
            sync_page_state(session, capture_screenshot=True)
            return f"Ready: text {text!r} is visible"
        session.page.wait_for_load_state("networkidle", timeout=timeout)
        sync_page_state(session, capture_screenshot=True)
        return "Ready: network idle"
    except Exception as exc:
        raise BrowserSessionError(f"Wait failed: {exc}") from exc


def scroll(
    session: BrowserSession,
    direction: ScrollDirection = "down",
    *,
    amount: int = 700,
    selector: str | None = None,
) -> str:
    try:
        if selector:
            locator = session.page.locator(selector).first
            if direction == "down":
                locator.evaluate("(el, amt) => el.scrollBy(0, amt)", amount)
            elif direction == "up":
                locator.evaluate("(el, amt) => el.scrollBy(0, -amt)", amount)
            elif direction == "top":
                locator.evaluate("(el) => { el.scrollTop = 0; }")
            else:
                locator.evaluate("(el) => { el.scrollTop = el.scrollHeight; }")
            target = f"element {selector!r}"
        else:
            if direction == "down":
                session.page.mouse.wheel(0, amount)
            elif direction == "up":
                session.page.mouse.wheel(0, -amount)
            elif direction == "top":
                session.page.evaluate("window.scrollTo(0, 0)")
            else:
                session.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            target = "page"
        sync_page_state(session, capture_screenshot=True)
        return f"Scrolled {direction} on {target}"
    except Exception as exc:
        raise BrowserSessionError(f"Scroll failed: {exc}") from exc


def press_key(
    session: BrowserSession,
    key: str,
    *,
    selector: str | None = None,
) -> str:
    try:
        if selector:
            session.page.locator(selector).first.press(key)
            target = f"into {selector!r}"
        else:
            session.page.keyboard.press(key)
            target = "on focused element"
        sync_page_state(session, capture_screenshot=True)
        return f"Pressed {key!r} {target}"
    except Exception as exc:
        raise BrowserSessionError(f"Press key failed: {exc}") from exc


def page_snapshot(session: BrowserSession, *, max_items: int = 40) -> str:
    try:
        sync_page_state(session, capture_screenshot=False)
        elements = collect_interactive_elements(session.page, max_items=max_items)
        return format_interactive_snapshot(
            url=session.page.url,
            title=session.page.title(),
            elements=elements,
            max_lines=max_items,
        )
    except Exception as exc:
        raise BrowserSessionError(f"Snapshot failed: {exc}") from exc


def screenshot(session: BrowserSession, path: Path | None = None, *, full_page: bool = False) -> Path:
    target = path or new_screenshot_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        session.page.screenshot(path=str(target), full_page=full_page)
        sync_page_state(session, capture_screenshot=True)
        return target
    except Exception as exc:
        raise BrowserSessionError(f"Screenshot failed: {exc}") from exc


def extract_text(session: BrowserSession, max_chars: int = 8000, *, include_snapshot: bool = True) -> str:
    try:
        sync_page_state(session, capture_screenshot=False)
        title = session.page.title()
        url = session.page.url
        body = session.page.inner_text("body")
        parts = [f"URL: {url}", f"Title: {title}", ""]
        if include_snapshot:
            elements = collect_interactive_elements(session.page, max_items=25)
            parts.append(format_interactive_snapshot(url=url, title=title, elements=elements, max_lines=25))
            parts.append("")
        parts.append(body)
        text = "\n".join(parts)
        if len(text) > max_chars:
            return text[: max_chars - 20] + "\n...(truncated)"
        return text
    except Exception as exc:
        raise BrowserSessionError(f"Extract failed: {exc}") from exc


def click(session: BrowserSession, selector: str, *, wait: bool = True) -> str:
    settings = get_settings()
    try:
        locator = session.page.locator(selector).first
        if wait:
            locator.wait_for(state="visible", timeout=settings.browser_timeout_ms)
        locator.click(timeout=settings.browser_timeout_ms)
        _settle_page(session)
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
        _settle_page(session)
        sync_page_state(session, capture_screenshot=True)
        return f"Clicked at ({px:.0f}, {py:.0f})"
    except Exception as exc:
        raise BrowserSessionError(f"Click failed at ({x}, {y}): {exc}") from exc


def type_text(
    session: BrowserSession,
    selector: str,
    text: str,
    *,
    clear: bool = True,
    submit: bool = False,
    wait: bool = True,
) -> str:
    settings = get_settings()
    try:
        locator = session.page.locator(selector).first
        if wait:
            locator.wait_for(state="visible", timeout=settings.browser_timeout_ms)
        if clear:
            locator.fill(text, timeout=settings.browser_timeout_ms)
        else:
            locator.press_sequentially(text, timeout=settings.browser_timeout_ms)
        if submit:
            locator.press("Enter")
            _settle_page(session)
        sync_page_state(session, capture_screenshot=True)
        suffix = " and submitted" if submit else ""
        return f"Typed into {selector}{suffix}"
    except Exception as exc:
        raise BrowserSessionError(f"Type failed on '{selector}': {exc}") from exc


def type_text_global(session: BrowserSession, text: str) -> str:
    try:
        session.page.keyboard.type(text)
        sync_page_state(session, capture_screenshot=True)
        return "Typed text into focused element"
    except Exception as exc:
        raise BrowserSessionError(f"Type failed: {exc}") from exc
