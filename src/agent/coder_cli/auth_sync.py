from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agent.config import Settings


def _auth_file_path() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        path = Path(local) / "opencode" / "auth.json"
        if path.parent.exists() or path.exists():
            return path
    return Path.home() / ".local" / "share" / "opencode" / "auth.json"


def _global_config_path() -> Path:
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "opencode" / "opencode.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "opencode" / "opencode.json"
    return Path.home() / ".config" / "opencode" / "opencode.json"


def _provider_block(provider_id: str, *, base_url: str, models: dict[str, dict[str, str]]) -> dict[str, Any]:
    env_key = {
        "deepseek": "DEEPSEEK_API_KEY",
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }.get(provider_id, f"{provider_id.upper()}_API_KEY")
    return {
        "npm": "@ai-sdk/openai-compatible" if provider_id != "anthropic" else "@ai-sdk/anthropic",
        "name": provider_id.title(),
        "options": {
            "baseURL": base_url,
            "apiKey": f"{{env:{env_key}}}",
        },
        "models": models,
    }


def _default_config(default_model: str) -> dict[str, Any]:
    providers: dict[str, Any] = {
        "deepseek": _provider_block(
            "deepseek",
            base_url="https://api.deepseek.com/v1",
            models={
                "deepseek-chat": {"name": "DeepSeek Chat"},
                "deepseek-reasoner": {"name": "DeepSeek Reasoner"},
            },
        ),
        "openai": _provider_block(
            "openai",
            base_url="https://api.openai.com/v1",
            models={
                "gpt-4o-mini": {"name": "GPT-4o Mini"},
                "gpt-4o": {"name": "GPT-4o"},
            },
        ),
        "anthropic": _provider_block(
            "anthropic",
            base_url="https://api.anthropic.com/v1",
            models={
                "claude-3-5-sonnet-20241022": {"name": "Claude 3.5 Sonnet"},
            },
        ),
    }
    model = default_model.strip() or "deepseek/deepseek-chat"
    return {
        "$schema": "https://opencode.ai/config.json",
        "provider": providers,
        "model": model,
    }


def sync_coder_cli_credentials(settings: Settings) -> Path | None:
    """Mirror Orion API keys into the external coder CLI auth store."""
    auth_path = _auth_file_path()
    auth_path.parent.mkdir(parents=True, exist_ok=True)

    auth: dict[str, Any] = {}
    if auth_path.is_file():
        try:
            loaded = json.loads(auth_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                auth = loaded
        except (json.JSONDecodeError, OSError):
            auth = {}

    changed = False
    for provider_id, key in (
        ("deepseek", settings.deepseek_api_key),
        ("openai", settings.openai_api_key),
        ("anthropic", settings.anthropic_api_key),
    ):
        if not key or not str(key).strip():
            continue
        entry = {"type": "api", "key": str(key).strip()}
        if auth.get(provider_id) != entry:
            auth[provider_id] = entry
            changed = True

    if changed or not auth_path.is_file():
        auth_path.write_text(json.dumps(auth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    config_path = _global_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if not config_path.is_file():
        config_path.write_text(
            json.dumps(_default_config(settings.default_model), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return auth_path
