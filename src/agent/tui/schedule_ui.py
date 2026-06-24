from __future__ import annotations

from agent.config import get_settings
from agent.schedule.models import ScheduledJob
from agent.schedule.parser import cron_for_template, resolve_cron
from agent.schedule.store import create_job_id, upsert_job
from agent.schedule.templates import default_job_name, resolve_prompt


def format_schedule_row(job: ScheduledJob) -> str:
    status = job.last_status or "-"
    enabled = "on" if job.enabled else "off"
    return f"[{enabled}] {job.name} ({job.id[:8]}) cron={job.cron} last={status}"


def schedule_table_row(job: ScheduledJob) -> tuple[str, str]:
    prefix = "✓" if job.enabled else "·"
    return (f"{prefix} {job.name}", job.cron)


def create_job_from_form(
    *,
    name: str,
    cron: str = "",
    prompt: str = "",
    template: str = "",
) -> tuple[ScheduledJob | None, str | None]:
    settings = get_settings()
    if not settings.schedule_enabled:
        return None, "Scheduling is disabled (SCHEDULE_ENABLED=false)."

    template_value = template.strip() or None
    cron_value = cron.strip() or None
    prompt_value = prompt.strip() or None
    name_value = name.strip()

    if not name_value and not template_value:
        return None, "Enter a name or choose a template."

    try:
        resolved_prompt = resolve_prompt(template_value, prompt_value)
    except ValueError as exc:
        return None, str(exc)

    if cron_value:
        try:
            cron_expr = resolve_cron(cron_value)
        except ValueError as exc:
            return None, str(exc)
    elif template_value:
        try:
            cron_expr = cron_for_template(template_value)
        except ValueError as exc:
            return None, str(exc)
    else:
        return None, "Provide cron (e.g. daily_8am) or a template."

    job = ScheduledJob(
        id=create_job_id(),
        name=default_job_name(template_value, name_value or None),
        cron=cron_expr,
        prompt=resolved_prompt,
        template=template_value,
    )
    upsert_job(job)
    return job, None
