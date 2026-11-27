from __future__ import annotations

import logging
import os
import threading
from typing import Literal

from agent.config import get_settings
from agent.schedule.service import ScheduleService
from agent.schedule.store import load_jobs

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_service: ScheduleService | None = None
_thread: threading.Thread | None = None
_started = False


def _should_embed() -> bool:
    settings = get_settings()
    if not settings.schedule_enabled:
        return False
    if not settings.schedule_embed_in_desktop:
        return False
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return True


def _daemon_worker() -> None:
    global _service
    service = _service
    if service is None:
        return
    try:
        service.start_daemon(blocking=True)
    except Exception:
        logger.exception("Embedded schedule daemon stopped with error")


def start_embedded_schedule_daemon() -> bool:
    """Start schedule cron loop in a background thread (Desktop API)."""
    global _service, _thread, _started
    if not _should_embed():
        return False
    with _lock:
        if _started and _thread is not None and _thread.is_alive():
            return True
        _service = ScheduleService()
        _thread = threading.Thread(
            target=_daemon_worker,
            name="desktop-schedule-daemon",
            daemon=True,
        )
        _thread.start()
        _started = True
        logger.info(
            "Embedded schedule daemon starting (%d enabled job(s))",
            sum(1 for job in load_jobs() if job.enabled),
        )
        return True


def stop_embedded_schedule_daemon() -> None:
    global _service, _thread, _started
    with _lock:
        if _service is not None:
            try:
                _service.shutdown()
            except Exception:
                logger.exception("Failed to shut down embedded schedule daemon")
        _service = None
        _thread = None
        _started = False


def schedule_daemon_status() -> Literal["running", "disabled", "stopped"]:
    if not _should_embed():
        return "disabled"
    if _thread is not None and _thread.is_alive() and _service is not None:
        try:
            if _service._scheduler.running:
                return "running"
        except Exception:
            return "running"
    return "stopped"


def enabled_job_count() -> int:
    return sum(1 for job in load_jobs() if job.enabled)
