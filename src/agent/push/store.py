from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.push.models import PushChannel
from agent.settings_store import mask_api_key

SENSITIVE_CONFIG_KEYS = frozenset({
    "password",
    "secret",
    "token",
    "webhook",
    "url",
})


def channels_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "push" / "channels.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_channels() -> list[PushChannel]:
    path = channels_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    items = data.get("channels", [])
    if not isinstance(items, list):
        return []
    return [PushChannel.from_dict(item) for item in items if isinstance(item, dict)]


def save_channels(channels: list[PushChannel]) -> None:
    path = channels_path()
    payload = {"channels": [channel.to_dict() for channel in channels]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def get_channel(channel_id: str) -> PushChannel | None:
    for channel in load_channels():
        if channel.id == channel_id:
            return channel
    return None


def upsert_channel(channel: PushChannel) -> None:
    channels = load_channels()
    replaced = False
    for index, existing in enumerate(channels):
        if existing.id == channel.id:
            channels[index] = channel
            replaced = True
            break
    if not replaced:
        channels.append(channel)
    save_channels(channels)


def delete_channel(channel_id: str) -> bool:
    channels = load_channels()
    new_channels = [ch for ch in channels if ch.id != channel_id]
    if len(new_channels) == len(channels):
        return False
    save_channels(new_channels)
    return True


def create_channel_id() -> str:
    return uuid.uuid4().hex[:10]


def mask_channel_config(channel: PushChannel) -> dict[str, Any]:
    masked: dict[str, Any] = {}
    for key, value in channel.config.items():
        if key in SENSITIVE_CONFIG_KEYS and isinstance(value, str):
            masked[key] = mask_api_key(value)
        elif isinstance(value, list):
            masked[key] = value
        else:
            masked[key] = value
    return masked
