from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agent.config import get_settings


def _usage_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "usage"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _usage_path() -> Path:
    return _usage_dir() / "daily.json"


def _today_key() -> str:
    settings = get_settings()
    try:
        tz = ZoneInfo(settings.schedule_timezone)
    except Exception:  # noqa: BLE001 - intentional fallback
        tz = ZoneInfo("UTC")
    return datetime.now(tz).strftime("%Y-%m-%d")


def _load_record() -> dict[str, Any]:
    path = _usage_path()
    if not path.is_file():
        return {"date": _today_key(), "tokens_used": 0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"date": _today_key(), "tokens_used": 0}
    if not isinstance(data, dict):
        return {"date": _today_key(), "tokens_used": 0}
    return data


def _save_record(data: dict[str, Any]) -> None:
    _usage_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _ensure_today(data: dict[str, Any]) -> dict[str, Any]:
    today = _today_key()
    if data.get("date") != today:
        return {"date": today, "tokens_used": 0}
    data.setdefault("tokens_used", 0)
    return data


def daily_limit() -> int:
    return max(0, get_settings().daily_token_limit)


def is_daily_limit_enabled() -> bool:
    return daily_limit() > 0


def get_daily_usage() -> dict[str, Any]:
    data = _ensure_today(_load_record())
    limit = daily_limit()
    used = int(data.get("tokens_used", 0))
    return {
        "date": data["date"],
        "tokens_used": used,
        "limit": limit,
        "remaining": max(0, limit - used) if limit else None,
    }


def add_daily_tokens(tokens: int) -> dict[str, Any]:
    if tokens <= 0:
        return get_daily_usage()
    data = _ensure_today(_load_record())
    data["tokens_used"] = int(data.get("tokens_used", 0)) + tokens
    data["updated_at"] = time.time()
    _save_record(data)
    return get_daily_usage()


def is_daily_limit_exceeded() -> bool:
    limit = daily_limit()
    if limit <= 0:
        return False
    usage = get_daily_usage()
    return int(usage["tokens_used"]) >= limit


def reset_daily_usage_override() -> None:
    data = _ensure_today(_load_record())
    data["tokens_used"] = 0
    data["override_at"] = time.time()
    _save_record(data)
