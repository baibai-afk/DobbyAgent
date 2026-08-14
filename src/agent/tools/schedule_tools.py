from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.memory import TaskMemory
from agent.push.store import load_channels
from agent.schedule.models import ScheduledJob
from agent.schedule.parser import cron_for_template, resolve_cron
from agent.schedule.store import create_job_id, delete_job, load_jobs, upsert_job
from agent.schedule.templates import default_job_name, resolve_prompt
from agent.tools.base import Tool, ToolResult


def _schedule_runner_hint() -> str:
    settings = get_settings()
    if getattr(settings, "schedule_embed_in_desktop", True):
        return (
            "Cron jobs run automatically while Orion Desktop is open "
            "(built-in schedule daemon). For headless use, run `agent schedule daemon`."
        )
    return "Keep `agent schedule daemon` running for jobs to fire."


def _parse_push_ids(push: str | list[str] | None) -> list[str]:
    if push is None:
        return []
    if isinstance(push, list):
        return [str(item).strip() for item in push if str(item).strip()]
    return [part.strip() for part in push.split(",") if part.strip()]


def _validate_push_ids(push_ids: list[str]) -> str | None:
    if not push_ids:
        return None
    known = {channel.id for channel in load_channels() if channel.enabled}
    missing = [channel_id for channel_id in push_ids if channel_id not in known]
    if missing:
        available = ", ".join(sorted(known)) or "(none — run: agent push add ...)"
        return f"Unknown push channel(s): {', '.join(missing)}. Available: {available}"
    return None


class CreateScheduleTool(Tool):
    name = "create_schedule"
    description = (
        "Register a recurring unattended agent job (cron). Use when the user wants "
        "automation on a schedule, e.g. 'every day at 8am organize news' or "
        "'weekday morning brief'. Writes to .agent/schedules/jobs.json. "
        "While Orion Desktop is open, cron runs via the built-in schedule daemon; "
        "otherwise keep `agent schedule daemon` running. "
        "Cron uses SCHEDULE_TIMEZONE (default Asia/Shanghai): 5 fields "
        "(minute hour day month weekday) or presets like daily_8am, morning_brief."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Short display name for the job",
                },
                "prompt": {
                    "type": "string",
                    "description": (
                        "Task instructions executed on each run. Be specific and "
                        "include output format. Required unless template is set."
                    ),
                },
                "cron": {
                    "type": "string",
                    "description": (
                        "Cron expression or preset. Examples: '0 8 * * *' (daily 8:00), "
                        "'0 8 * * 1-5' (weekdays 8:00), 'daily_8am', 'morning_brief'."
                    ),
                },
                "template": {
                    "type": "string",
                    "description": (
                        "Optional built-in template: daily_report, morning_brief, "
                        "nightly_backup, weekly_audit, web_digest (provides default cron if omitted)."
                    ),
                },
                "push": {
                    "type": "string",
                    "description": "Optional comma-separated push channel ids (see agent push list)",
                },
            },
            "required": ["name"],
        }

    def run(
        self,
        name: str,
        prompt: str | None = None,
        cron: str | None = None,
        template: str | None = None,
        push: str | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.schedule_enabled:
            return ToolResult(
                success=False,
                output="Scheduling is disabled (SCHEDULE_ENABLED=false).",
            )

        try:
            resolved_prompt = resolve_prompt(template, prompt)
        except ValueError as exc:
            return ToolResult(success=False, output=str(exc))

        if cron:
            try:
                cron_expr = resolve_cron(cron)
            except ValueError as exc:
                return ToolResult(success=False, output=str(exc))
        elif template:
            try:
                cron_expr = cron_for_template(template)
            except ValueError as exc:
                return ToolResult(success=False, output=str(exc))
        else:
            return ToolResult(
                success=False,
                output="Provide cron and/or template (template includes a default schedule).",
            )

        push_ids = _parse_push_ids(push)
        push_error = _validate_push_ids(push_ids)
        if push_error:
            return ToolResult(success=False, output=push_error)

        job = ScheduledJob(
            id=create_job_id(),
            name=default_job_name(template, name),
            cron=cron_expr,
            prompt=resolved_prompt,
            push_channel_ids=push_ids,
            template=template,
            model=memory.active_model if memory and memory.active_model else None,
        )
        upsert_job(job)

        tz = settings.schedule_timezone
        push_note = f" Push: {', '.join(push_ids)}." if push_ids else ""
        return ToolResult(
            success=True,
            output=(
                f"Created scheduled job '{job.name}' (id={job.id}).\n"
                f"Cron: {job.cron} ({tz}){push_note}\n"
                f"{_schedule_runner_hint()} "
                "Test with: agent schedule run-once "
                f"{job.id}"
            ),
        )


class ListSchedulesTool(Tool):
    name = "list_schedules"
    description = (
        "List recurring scheduled agent jobs (id, name, cron, enabled, last status). "
        "Use before create_schedule to avoid duplicates."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, **_: Any) -> ToolResult:
        jobs = load_jobs()
        if not jobs:
            return ToolResult(
                success=True,
                output="No scheduled jobs. Use create_schedule when the user wants recurring automation.",
            )
        lines = []
        for job in jobs:
            push = ", ".join(job.push_channel_ids) if job.push_channel_ids else "-"
            lines.append(
                f"- {job.id}: {job.name} | cron={job.cron} | enabled={job.enabled} "
                f"| last={job.last_status or '-'} | push={push}"
            )
        return ToolResult(success=True, output="\n".join(lines))


class RemoveScheduleTool(Tool):
    name = "remove_schedule"
    description = "Remove a scheduled job by id (from list_schedules)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "Job id from list_schedules"},
            },
            "required": ["job_id"],
        }

    def run(self, job_id: str, **_: Any) -> ToolResult:
        if delete_job(job_id.strip()):
            return ToolResult(success=True, output=f"Removed scheduled job {job_id}.")
        return ToolResult(success=False, output=f"Scheduled job not found: {job_id}")
