from __future__ import annotations
import logging


import atexit
import threading

import httpx
import litellm

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_installed = False
_sync_client: httpx.Client | None = None
_async_client: httpx.AsyncClient | None = None

# Shared-client defaults. Per-request timeouts still come from LLMClient, but when
# LiteLLM falls back to `USE_CLIENT_DEFAULT` an unconfigured httpx client would use
# its 5-second default and abort long streaming responses mid-flight.
_DEFAULT_LIMITS = httpx.Limits(
    max_connections=32,
    max_keepalive_connections=16,
    keepalive_expiry=60.0,
)


def _default_timeout() -> httpx.Timeout:
    return httpx.Timeout(connect=20.0, read=600.0, write=60.0, pool=30.0)


def install_litellm_http_sessions() -> None:
    """Reuse one httpx client for LiteLLM calls (reduces Windows ephemeral port pressure)."""
    global _installed, _sync_client, _async_client
    with _lock:
        if _installed:
            return
        if litellm.client_session is None:
            _sync_client = httpx.Client(
                limits=_DEFAULT_LIMITS,
                follow_redirects=True,
                timeout=_default_timeout(),
            )
            litellm.client_session = _sync_client
        if litellm.aclient_session is None:
            _async_client = httpx.AsyncClient(
                limits=_DEFAULT_LIMITS,
                follow_redirects=True,
                timeout=_default_timeout(),
            )
            litellm.aclient_session = _async_client
        _installed = True


def _close_litellm_http_sessions() -> None:
    global _sync_client, _async_client
    if _sync_client is not None:
        try:
            _sync_client.close()
        except Exception:
            logger.debug("_close_litellm_http_sessions suppressed exception", exc_info=True)
        _sync_client = None
    if _async_client is not None:
        try:
            import asyncio

            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(_async_client.aclose())
            finally:
                loop.close()
        except Exception:
            logger.debug("_close_litellm_http_sessions suppressed exception", exc_info=True)
        _async_client = None


atexit.register(_close_litellm_http_sessions)
