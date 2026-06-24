from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


PUSH_CHANNEL_TYPES = frozenset({"webhook", "email", "dingtalk", "feishu", "wecom"})


@dataclass
class PushChannel:
    id: str
    type: str
    name: str
    config: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "config": self.config,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PushChannel:
        return cls(
            id=str(data["id"]),
            type=str(data["type"]),
            name=str(data["name"]),
            config=dict(data.get("config") or {}),
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class PushResult:
    channel_id: str
    channel_type: str
    success: bool
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel_id": self.channel_id,
            "channel_type": self.channel_type,
            "success": self.success,
            "message": self.message,
        }


@dataclass
class PushMessage:
    title: str
    body: str
    metadata: dict[str, Any] = field(default_factory=dict)
