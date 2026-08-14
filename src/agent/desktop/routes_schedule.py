from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.desktop.schemas import ScheduleCreateRequest, SchedulePatchRequest
from agent.schedule.models import ScheduledJob
from agent.schedule.parser import cron_for_template, resolve_cron
from agent.schedule.service import run_once
from agent.schedule.store import create_job_id, delete_job, get_job, load_jobs, upsert_job
from agent.schedule.templates import default_job_name, resolve_prompt

router = APIRouter(prefix="/api/schedules", tags=["schedules"])


@router.get("")
def api_list_schedules() -> list[dict[str, Any]]:
    return [job.to_dict() for job in load_jobs()]


@router.post("")
def api_create_schedule(body: ScheduleCreateRequest) -> dict[str, Any]:
    if body.template and not body.cron:
        cron = cron_for_template(body.template)
    else:
        cron = resolve_cron(body.cron or (body.template or "daily_9am"))
    prompt = resolve_prompt(body.template, body.prompt or None)
    if not prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt or template required")
    job = ScheduledJob(
        id=create_job_id(),
        name=default_job_name(body.template, body.name),
        cron=cron,
        prompt=prompt,
        template=body.template,
        enabled=body.enabled,
    )
    upsert_job(job)
    return job.to_dict()


@router.patch("/{job_id}")
def api_patch_schedule(job_id: str, body: SchedulePatchRequest) -> dict[str, Any]:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if body.enabled is not None:
        job.enabled = body.enabled
    if body.cron is not None:
        job.cron = resolve_cron(body.cron)
    if body.prompt is not None:
        job.prompt = body.prompt
    upsert_job(job)
    return job.to_dict()


@router.delete("/{job_id}")
def api_delete_schedule(job_id: str) -> dict[str, bool]:
    if not delete_job(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    return {"ok": True}


@router.post("/{job_id}/run")
def api_run_schedule(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    try:
        result = run_once(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return result.to_dict()
