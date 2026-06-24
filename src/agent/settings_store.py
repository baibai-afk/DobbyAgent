from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SETTINGS_DIR_NAME = ".agent"
SETTINGS_FILE_NAME = "settings.json"


def settings_path(workspace: Path | None = None) -> Path:
    base = workspace or Path.cwd()
    return base / SETTINGS_DIR_NAME / SETTINGS_FILE_NAME


def load_stored_settings(workspace: Path | None = None) -> dict[str, Any]:
    path = settings_path(workspace)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_stored_settings(data: dict[str, Any], workspace: Path | None = None) -> Path:
    path = settings_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def mask_api_key(key: str | None) -> str | None:
    if not key:
        return None
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}****{key[-4:]}"
