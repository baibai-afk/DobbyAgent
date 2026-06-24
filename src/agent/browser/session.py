from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.browser.errors import BrowserNotAvailableError, BrowserSessionError
from agent.config import get_settings


def _playwright_available() -> bool:
    try:
        import playwright  # noqa: F401

        return True
    except ImportError:
        return False


def screenshots_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "browser" / "screenshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class BrowserSession:
    session_id: str
    page: Any
    context: Any
    browser: Any


@dataclass
class BrowserSessionManager:
    _sessions: dict[str, BrowserSession] = field(default_factory=dict)
    _playwright: Any = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def ensure_playwright(self) -> Any:
        if not _playwright_available():
            raise BrowserNotAvailableError(
                "Playwright is not installed. Run: pip install -e \".[web]\" && agent browser install"
            )
        if self._playwright is None:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
        return self._playwright

    def get_or_create(self, session_id: str | None) -> BrowserSession:
        with self._lock:
            if session_id and session_id in self._sessions:
                return self._sessions[session_id]

            settings = get_settings()
            pw = self.ensure_playwright()
            browser = pw.chromium.launch(headless=settings.browser_headless)
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(settings.browser_timeout_ms)

            new_id = session_id or uuid.uuid4().hex[:12]
            session = BrowserSession(session_id=new_id, page=page, context=context, browser=browser)
            self._sessions[new_id] = session
            return session

    def get(self, session_id: str | None) -> BrowserSession | None:
        if not session_id:
            return None
        with self._lock:
            return self._sessions.get(session_id)

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            return
        try:
            session.context.close()
            session.browser.close()
        except Exception:
            pass

    def shutdown(self) -> None:
        for session_id in list(self._sessions):
            self.close(session_id)
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None


_manager: BrowserSessionManager | None = None


def get_browser_manager() -> BrowserSessionManager:
    global _manager
    if _manager is None:
        _manager = BrowserSessionManager()
    return _manager


def reset_browser_manager() -> None:
    global _manager
    if _manager is not None:
        _manager.shutdown()
    _manager = None


def resolve_session(memory: Any) -> tuple[BrowserSession, str]:
    manager = get_browser_manager()
    session_id: str | None = None
    if memory is not None:
        session_id = getattr(memory, "browser_session_id", None) or getattr(
            memory, "session_id", None
        )
    session = manager.get_or_create(session_id)
    if memory is not None:
        memory.browser_session_id = session.session_id
    return session, session.session_id


def new_screenshot_path() -> Path:
    return screenshots_dir() / f"shot-{int(time.time())}.png"
