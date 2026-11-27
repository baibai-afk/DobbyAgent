from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from agent.config import Settings, get_settings, reset_settings
from agent.env_config import ENV_CATEGORIES, ENV_FIELD_BY_ID, EnvFieldSpec
from agent.env_sync import _read_env_lines, _set_env_value, _write_env_lines
from agent.settings_store import load_stored_settings


def env_file_path() -> Path:
    return get_settings().resolve_workspace() / ".env"


def _serialize_env_value(value: Any, field_type: str) -> str:
    if field_type == "bool":
        return "true" if bool(value) else "false"
    if field_type == "int":
        return str(int(value))
    if field_type == "float":
        return str(float(value))
    return str(value).strip()


def _coerce_value(raw: Any, field_type: str) -> bool | int | float | str:
    if field_type == "bool":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        return text in {"1", "true", "yes", "on"}
    if field_type == "int":
        return int(raw)
    if field_type == "float":
        return float(raw)
    return str(raw).strip()


def _read_field_value(
    field: EnvFieldSpec,
    settings: Settings,
    stored: dict[str, Any],
) -> bool | int | float | str:
    if field.source == "stored":
        key = field.stored_key or field.settings_field
        if key in stored and stored[key] is not None:
            return _coerce_value(stored[key], field.field_type)
        if field.id == "chrome_devtools_enabled":
            enabled, _url = settings.chrome_devtools_public_settings()
            return enabled
        if field.id == "chrome_devtools_browser_url":
            _enabled, url = settings.chrome_devtools_public_settings()
            return url
    raw = getattr(settings, field.settings_field, "")
    if field.field_type == "str" and raw is None:
        return ""
    return _coerce_value(raw, field.field_type)


def get_env_config_payload() -> dict[str, Any]:
    settings = get_settings()
    stored = load_stored_settings(workspace=settings.resolve_workspace())
    path = env_file_path()
    categories: list[dict[str, Any]] = []
    for category in ENV_CATEGORIES:
        fields: list[dict[str, Any]] = []
        for field in category.fields:
            value = _read_field_value(field, settings, stored)
            fields.append(
                {
                    "id": field.id,
                    "env_key": field.env_key or None,
                    "type": field.field_type,
                    "source": field.source,
                    "value": value,
                }
            )
        categories.append({"id": category.id, "fields": fields})
    return {
        "env_path": str(path),
        "env_exists": path.exists(),
        "categories": categories,
    }


def _apply_env_lines(env_path: Path, env_updates: dict[str, str]) -> None:
    lines = _read_env_lines(env_path)
    for key, value in env_updates.items():
        lines = _set_env_value(lines, key, value)
    _write_env_lines(env_path, lines)
    for key, value in env_updates.items():
        os.environ[key] = value


def _reload_settings() -> None:
    reset_settings()
    settings = get_settings()
    settings.apply_api_keys()


def patch_env_config(values: dict[str, Any]) -> dict[str, Any]:
    unknown = [key for key in values if key not in ENV_FIELD_BY_ID]
    if unknown:
        raise ValueError(f"Unknown env field(s): {', '.join(unknown)}")

    env_updates: dict[str, str] = {}
    stored_updates: dict[str, Any] = {}
    for field_id, raw_value in values.items():
        field = ENV_FIELD_BY_ID[field_id]
        coerced = _coerce_value(raw_value, field.field_type)
        if field.source == "stored":
            stored_updates[field.stored_key or field.settings_field] = coerced
            continue
        if not field.env_key:
            continue
        env_updates[field.env_key] = _serialize_env_value(coerced, field.field_type)

    env_path = env_file_path()
    if env_updates:
        _apply_env_lines(env_path, env_updates)

    if stored_updates:
        from agent.config import update_settings

        update_settings(stored_updates)
        if any(k in stored_updates for k in ("chrome_devtools_enabled", "chrome_devtools_browser_url")):
            from agent.mcp.manager import reset_mcp_manager

            reset_mcp_manager()

    _reload_settings()
    return get_env_config_payload()
