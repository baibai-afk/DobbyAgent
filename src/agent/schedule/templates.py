from __future__ import annotations

TEMPLATE_PROMPTS: dict[str, str] = {
    "daily_report": """Generate a daily report for the workspace:
1. Summarize git activity from the last 24 hours (status, recent commits if any).
2. Note any test failures or notable changes under src/.
3. List scheduled job run history from .agent/schedules/runs.jsonl if present.
4. Call finish_task with a concise markdown report suitable for push notification.""",
    "morning_brief": """Create a weekday morning brief:
1. Check workspace health: key config files, .agent directory, recent errors.
2. Summarize pending work visible in git status or open tasks in README.
3. Keep it under 300 words. Call finish_task with the brief.""",
    "nightly_backup": """Perform a nightly backup using the memory export CLI:
1. Run: agent memory export --out .agent/backups/nightly-<YYYY-MM-DD>.agentmem.zip
2. Verify the pack: agent memory verify .agent/backups/nightly-<YYYY-MM-DD>.agentmem.zip
3. Report backup path, file count, and size. Call finish_task with summary.""",
    "weekly_audit": """Run a weekly security and maintenance audit:
1. Review command whitelist and workspace file permissions where visible.
2. Check for large files or secrets patterns in workspace (no external network).
3. Summarize dependency/pyproject state if readable.
4. Call finish_task with audit findings and recommendations.""",
    "web_digest": """Create a web digest on the configured topic:
1. Use web_search to find recent relevant pages (5 results).
2. Use extract_page on the top 2-3 URLs; use browser_navigate + browser_extract if static extraction fails.
3. Summarize key findings in concise markdown.
4. Call finish_task with the digest suitable for push notification.""",
    "idle_proposals": """Run idle memory inference:
1. Execute: agent memory proposals --status draft --limit 5
2. If none exist, note that idle inference runs when IDLE_INFERENCE_ENABLED=true.
3. Summarize any draft proposals. Call finish_task with summary.""",
}

TEMPLATE_DISPLAY_NAMES: dict[str, str] = {
    "daily_report": "Daily Report",
    "morning_brief": "Morning Brief",
    "nightly_backup": "Nightly Backup",
    "weekly_audit": "Weekly Audit",
    "web_digest": "Web Digest",
    "idle_proposals": "Idle Proposals",
}


def resolve_prompt(template: str | None, user_prompt: str | None) -> str:
    from agent.templates.packs import resolve_schedule_prompt

    return resolve_schedule_prompt(template, user_prompt)


def default_job_name(template: str | None, name: str | None) -> str:
    if name and name.strip():
        return name.strip()
    if template and template in TEMPLATE_DISPLAY_NAMES:
        return TEMPLATE_DISPLAY_NAMES[template]
    return "Scheduled Task"
