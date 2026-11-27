from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.config import Settings

_ENV_FIELD_MAP: dict[str, str] = {
    "openai_api_key": "OPENAI_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "deepseek_api_key": "DEEPSEEK_API_KEY",
    "default_model": "DEFAULT_MODEL",
    "shell_timeout": "SHELL_TIMEOUT",
    "browser_enabled": "BROWSER_ENABLED",
    "browser_headless": "BROWSER_HEADLESS",
    "browser_trusted_hosts": "BROWSER_TRUSTED_HOSTS",
    "browser_block_media": "BROWSER_BLOCK_MEDIA",
    "web_search_enabled": "WEB_SEARCH_ENABLED",
}


def _read_env_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8").splitlines()


def _write_env_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")


def _set_env_value(lines: list[str], key: str, value: str) -> list[str]:
    prefix = f"{key}="
    out: list[str] = []
    found = False
    for line in lines:
        if line.startswith(prefix):
            out.append(f"{prefix}{value}")
            found = True
        else:
            out.append(line)
    if not found:
        out.append(f"{prefix}{value}")
    return out


def _remove_env_value(lines: list[str], key: str) -> list[str]:
    prefix = f"{key}="
    return [line for line in lines if not line.startswith(prefix)]


def sync_env_file(settings: Settings, *, env_path: Path | None = None) -> Path:
    """Mirror selected settings into project .env for CLI and external tools."""
    path = env_path or Path.cwd() / ".env"
    lines = _read_env_lines(path)

    for field, env_key in _ENV_FIELD_MAP.items():
        raw = getattr(settings, field, None)
        if field == "shell_timeout":
            if raw is not None:
                lines = _set_env_value(lines, env_key, str(int(raw)))
            continue
        if field in {
            "browser_enabled",
            "browser_headless",
            "browser_block_media",
            "web_search_enabled",
        }:
            if raw is not None:
                lines = _set_env_value(lines, env_key, "true" if bool(raw) else "false")
            continue
        if field == "browser_trusted_hosts":
            if raw is None:
                continue
            stripped = str(raw).strip()
            if not stripped:
                lines = _remove_env_value(lines, env_key)
            else:
                lines = _set_env_value(lines, env_key, stripped)
            continue
        if raw is None or str(raw).strip() == "":
            lines = _remove_env_value(lines, env_key)
            continue
        lines = _set_env_value(lines, env_key, str(raw).strip())

    _write_env_lines(path, lines)
    return path


def sync_env_from_data(data: dict[str, Any], *, env_path: Path | None = None) -> Path:
    settings = Settings()
    updates: dict[str, Any] = {}
    for field in _ENV_FIELD_MAP:
        if field in data and data[field] is not None and data[field] != "":
            updates[field] = data[field]
    if updates:
        settings = settings.model_copy(update=updates)
    return sync_env_file(settings, env_path=env_path)
