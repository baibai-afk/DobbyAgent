from __future__ import annotations


class BrowserNotAvailableError(RuntimeError):
    """Raised when Playwright is not installed or browsers are missing."""


class BrowserSessionError(RuntimeError):
    """Raised when a browser session operation fails."""
