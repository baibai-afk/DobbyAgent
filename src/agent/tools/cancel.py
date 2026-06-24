from __future__ import annotations

import time
from typing import Any


def is_cancelled(memory: Any | None) -> bool:
    if memory is None:
        return False
    event = getattr(memory, "cancel_event", None)
    return event is not None and event.is_set()


def wait_with_cancel(*, memory: Any | None, timeout: float, poll: float = 0.1) -> bool:
    """Return True if cancelled before timeout elapses."""
    if timeout <= 0:
        return is_cancelled(memory)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_cancelled(memory):
            return True
        time.sleep(min(poll, max(deadline - time.monotonic(), 0)))
    return is_cancelled(memory)
