from __future__ import annotations

CRON_PRESETS: dict[str, str] = {
    "daily_9am": "0 9 * * *",
    "daily_8am": "0 8 * * *",
    "morning_brief": "0 8 * * 1-5",
    "nightly_2am": "0 2 * * *",
    "weekly_mon_10am": "0 10 * * 1",
}

TEMPLATE_DEFAULT_CRON: dict[str, str] = {
    "daily_report": "0 9 * * *",
    "morning_brief": "0 8 * * 1-5",
    "nightly_backup": "0 2 * * *",
    "idle_proposals": "0 3 * * *",
    "weekly_audit": "0 10 * * 1",
    "web_digest": "0 9 * * *",
}

TEMPLATE_NAMES = frozenset(TEMPLATE_DEFAULT_CRON.keys())


def resolve_cron(expression: str) -> str:
    expr = expression.strip()
    if expr in CRON_PRESETS:
        return CRON_PRESETS[expr]
    if expr in TEMPLATE_DEFAULT_CRON:
        return TEMPLATE_DEFAULT_CRON[expr]
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError(
            f"Invalid cron '{expression}'. Use 5 fields (min hour dom month dow) or a preset name."
        )
    return expr


def cron_for_template(template: str) -> str:
    if template not in TEMPLATE_DEFAULT_CRON:
        raise ValueError(f"Unknown template: {template}")
    return TEMPLATE_DEFAULT_CRON[template]
