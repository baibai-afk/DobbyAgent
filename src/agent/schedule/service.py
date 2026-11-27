from __future__ import annotations

import logging
import threading

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from agent.config import get_settings
from agent.schedule.models import ScheduledJob
from agent.schedule.parser import resolve_cron
from agent.schedule.models import JobRunResult
from agent.schedule.runner import run_scheduled_job
from agent.schedule.store import get_job, jobs_path, load_jobs

logger = logging.getLogger(__name__)

_running_lock = threading.Lock()
_running_ids: set[str] = set()


def _job_fire(job_id: str) -> None:
    with _running_lock:
        if job_id in _running_ids:
            logger.warning("Skipping job %s: already running in this daemon", job_id)
            return
        _running_ids.add(job_id)

    try:
        job = get_job(job_id)
        if job is None or not job.enabled:
            return
        logger.info("Running scheduled job: %s (%s)", job.name, job.id)
        result = run_scheduled_job(job)
        logger.info("Job %s finished: %s", job.id, result.status)
    finally:
        with _running_lock:
            _running_ids.discard(job_id)


class ScheduleService:
    def __init__(self) -> None:
        settings = get_settings()
        self._scheduler = BlockingScheduler(timezone=settings.schedule_timezone)
        self._jobs_mtime: float = 0.0
        self._watch_stop = threading.Event()
        self._watch_thread: threading.Thread | None = None

    def _register_job(self, job: ScheduledJob) -> None:
        cron = resolve_cron(job.cron)
        trigger = CronTrigger.from_crontab(cron, timezone=get_settings().schedule_timezone)
        self._scheduler.add_job(
            _job_fire,
            trigger=trigger,
            id=job.id,
            args=[job.id],
            replace_existing=True,
            name=job.name,
        )

    def load_jobs(self) -> None:
        for job in load_jobs():
            if job.enabled:
                self._register_job(job)

    def reload_jobs(self) -> None:
        existing = {job.id for job in self._scheduler.get_jobs()}
        current = {job.id: job for job in load_jobs() if job.enabled}
        for job_id in existing - current.keys():
            try:
                self._scheduler.remove_job(job_id)
            except Exception:
                logger.debug("reload_jobs suppressed exception", exc_info=True)
        for job in current.values():
            self._register_job(job)

    def _watch_jobs_file(self) -> None:
        path = jobs_path()
        while not self._watch_stop.is_set():
            try:
                if path.is_file():
                    mtime = path.stat().st_mtime
                    if mtime != self._jobs_mtime:
                        self._jobs_mtime = mtime
                        self.reload_jobs()
                        logger.info("Reloaded jobs from %s", path)
            except OSError:
                pass
            self._watch_stop.wait(5.0)

    def start_daemon(self, *, blocking: bool = True) -> None:
        settings = get_settings()
        if not settings.schedule_enabled:
            raise RuntimeError("Scheduling is disabled (SCHEDULE_ENABLED=false)")

        path = jobs_path()
        if path.is_file():
            self._jobs_mtime = path.stat().st_mtime

        self.load_jobs()
        self._watch_thread = threading.Thread(target=self._watch_jobs_file, daemon=True)
        self._watch_thread.start()

        logger.info("Schedule daemon started with %d job(s)", len(self._scheduler.get_jobs()))
        try:
            self._scheduler.start()
        finally:
            self._watch_stop.set()

    def shutdown(self) -> None:
        self._watch_stop.set()
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)


def run_once(job_id: str) -> JobRunResult:
    job = get_job(job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    return run_scheduled_job(job)
