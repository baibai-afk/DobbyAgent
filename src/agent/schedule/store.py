from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.schedule.models import JobRunResult, ScheduledJob


def _schedules_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "schedules"
    path.mkdir(parents=True, exist_ok=True)
    return path


def jobs_path() -> Path:
    return _schedules_dir() / "jobs.json"


def runs_path() -> Path:
    return _schedules_dir() / "runs.jsonl"


def load_jobs() -> list[ScheduledJob]:
    path = jobs_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if isinstance(data, list):
        jobs = data
    elif isinstance(data, dict):
        jobs = data.get("jobs", [])
    else:
        return []
    if not isinstance(jobs, list):
        return []
    return [ScheduledJob.from_dict(item) for item in jobs if isinstance(item, dict)]


def save_jobs(jobs: list[ScheduledJob]) -> None:
    path = jobs_path()
    payload = {"jobs": [job.to_dict() for job in jobs]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def get_job(job_id: str) -> ScheduledJob | None:
    for job in load_jobs():
        if job.id == job_id:
            return job
    return None


def upsert_job(job: ScheduledJob) -> None:
    jobs = load_jobs()
    replaced = False
    for index, existing in enumerate(jobs):
        if existing.id == job.id:
            jobs[index] = job
            replaced = True
            break
    if not replaced:
        jobs.append(job)
    save_jobs(jobs)


def delete_job(job_id: str) -> bool:
    jobs = load_jobs()
    new_jobs = [job for job in jobs if job.id != job_id]
    if len(new_jobs) == len(jobs):
        return False
    save_jobs(new_jobs)
    return True


def create_job_id() -> str:
    return uuid.uuid4().hex[:12]


def append_run(result: JobRunResult) -> None:
    record = {"ts": time.time(), **result.to_dict()}
    path = runs_path()
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_runs(*, job_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    path = runs_path()
    if not path.is_file():
        return []
    runs: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue
        if job_id and str(item.get("job_id", "")) != job_id:
            continue
        runs.append(item)
    runs.sort(key=lambda row: float(row.get("ts", row.get("finished_at", 0))), reverse=True)
    return runs[:limit]


def update_job_status(
    job_id: str,
    *,
    status: str,
    last_run_at: float | None = None,
    next_run_at: float | None = None,
) -> None:
    job = get_job(job_id)
    if job is None:
        return
    job.last_status = status
    if last_run_at is not None:
        job.last_run_at = last_run_at
    if next_run_at is not None:
        job.next_run_at = next_run_at
    upsert_job(job)


def is_job_running(job_id: str) -> bool:
    job = get_job(job_id)
    return job is not None and job.last_status == "running"
