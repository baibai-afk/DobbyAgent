from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

BudgetSuffix = re.compile(r"\s+\+(\d+(?:\.\d+)?)([kKmM])?\s*$")


@dataclass
class GoalCommand:
    action: Literal["start", "pause", "resume", "status", "cancel"]
    description: str = ""
    extra_budget: int = 0
    override_daily: bool = False


def parse_budget_suffix(text: str) -> tuple[str, int]:
    match = BudgetSuffix.search(text)
    if not match:
        return text.strip(), 0
    base = text[: match.start()].strip()
    amount = float(match.group(1))
    unit = (match.group(2) or "").lower()
    if unit == "m":
        amount *= 1_000_000
    elif unit == "k":
        amount *= 1_000
    return base, int(amount)


def parse_budget_token(token: str) -> int:
    token = token.strip().lstrip("+")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([kKmM])?", token)
    if not match:
        raise ValueError(f"Invalid budget token: {token}")
    amount = float(match.group(1))
    unit = (match.group(2) or "").lower()
    if unit == "m":
        amount *= 1_000_000
    elif unit == "k":
        amount *= 1_000
    return int(amount)


def parse_goal_command(text: str) -> GoalCommand | None:
    stripped = text.strip()
    if not stripped.lower().startswith("/goal"):
        return None

    body = stripped[5:].strip()
    if not body:
        raise ValueError("Usage: /goal start <description> [+500k] | /goal <description> | pause | resume | status | cancel")

    parts = body.split(None, 1)
    action = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""

    known_actions = {"start", "pause", "resume", "status", "cancel"}
    if action not in known_actions:
        description, budget = parse_budget_suffix(body)
        if not description:
            raise ValueError("Goal description is required.")
        return GoalCommand(action="start", description=description, extra_budget=budget)

    if action == "start":
        description, budget = parse_budget_suffix(rest)
        if not description:
            raise ValueError("Goal description is required.")
        return GoalCommand(action="start", description=description, extra_budget=budget)

    if action == "pause":
        return GoalCommand(action="pause")

    if action == "resume":
        override_daily = "--override-daily" in rest or "override-daily" in rest
        rest_clean = rest.replace("--override-daily", "").replace("override-daily", "").strip()
        _, budget = parse_budget_suffix(rest_clean)
        if not budget and rest_clean:
            budget = parse_budget_token(rest_clean)
        return GoalCommand(action="resume", extra_budget=budget, override_daily=override_daily)

    if action == "status":
        return GoalCommand(action="status")

    if action == "cancel":
        return GoalCommand(action="cancel")

    raise ValueError(f"Unknown goal command: {action}")
