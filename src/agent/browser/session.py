from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.browser.errors import BrowserNotAvailableError
from agent.config import get_settings

_BLOCKED_RESOURCE_TYPES = frozenset({"image", "media", "font"})

_CHROMIUM_ARGS = [
    "--disable-dev-shm-usage",
    "--no-first-run",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-sync",
    "--mute-audio",
]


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


def _configure_context(context: Any) -> None:
    settings = get_settings()
    if not settings.browser_block_media:
        return

    def _abort_heavy(route: Any) -> None:
        if route.request.resource_type in _BLOCKED_RESOURCE_TYPES:
            route.abort()
        else:
            route.continue_()

    context.route("**/*", _abort_heavy)


@dataclass
class BrowserSession:
    session_id: str
    page: Any
    context: Any
    browser: Any
    last_used: float = field(default_factory=time.monotonic)


@dataclass
class BrowserSessionManager:
    _sessions: dict[str, BrowserSession] = field(default_factory=dict)
    _playwright: Any = None
    _browser: Any = None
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

    def _ensure_browser(self) -> Any:
        settings = get_settings()
        pw = self.ensure_playwright()
        if self._browser is not None:
            try:
                if self._browser.is_connected():
                    return self._browser
            except Exception:
                pass
            self._browser = None
        self._browser = pw.chromium.launch(
            headless=settings.browser_headless,
            args=_CHROMIUM_ARGS,
        )
        return self._browser

    def _create_session(self, session_id: str | None) -> BrowserSession:
        settings = get_settings()
        browser = self._ensure_browser()
        context = browser.new_context()
        _configure_context(context)
        page = context.new_page()
        page.set_default_timeout(settings.browser_timeout_ms)
        new_id = session_id or uuid.uuid4().hex[:12]
        return BrowserSession(
            session_id=new_id,
            page=page,
            context=context,
            browser=browser,
            last_used=time.monotonic(),
        )

    def _evict_idle_sessions(self) -> None:
        settings = get_settings()
        idle_s = settings.browser_idle_timeout_s
        if idle_s <= 0:
            return
        now = time.monotonic()
        with self._lock:
            stale = [
                sid
                for sid, session in self._sessions.items()
                if now - session.last_used >= idle_s
            ]
        for sid in stale:
            self.close(sid)

    def get_or_create(self, session_id: str | None) -> BrowserSession:
        self._evict_idle_sessions()
        with self._lock:
            if session_id and session_id in self._sessions:
                session = self._sessions[session_id]
                session.last_used = time.monotonic()
                return session

        session = self._create_session(session_id)

        with self._lock:
            if session_id and session_id in self._sessions:
                try:
                    session.context.close()
                except Exception:
                    pass
                existing = self._sessions[session_id]
                existing.last_used = time.monotonic()
                return existing
            self._sessions[session.session_id] = session
            return session

    def get(self, session_id: str | None) -> BrowserSession | None:
        if not session_id:
            return None
        with self._lock:
            session = self._sessions.get(session_id)
            if session is not None:
                session.last_used = time.monotonic()
            return session

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            return
        try:
            session.context.close()
        except Exception:
            pass

    def shutdown(self) -> None:
        for session_id in list(self._sessions):
            self.close(session_id)
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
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


def close_browser_session(session_id: str | None) -> None:
    if not session_id:
        return
    get_browser_manager().close(session_id)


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
