from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ScheduledJob:
    id: str
    name: str
    cron: str
    prompt: str
    enabled: bool = True
    model: str | None = None
    max_steps: int | None = None
    push_channel_ids: list[str] = field(default_factory=list)
    template: str | None = None
    last_run_at: float | None = None
    last_status: str | None = None
    next_run_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "cron": self.cron,
            "prompt": self.prompt,
            "enabled": self.enabled,
            "model": self.model,
            "max_steps": self.max_steps,
            "push_channel_ids": self.push_channel_ids,
            "template": self.template,
            "last_run_at": self.last_run_at,
            "last_status": self.last_status,
            "next_run_at": self.next_run_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScheduledJob:
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            cron=str(data["cron"]),
            prompt=str(data["prompt"]),
            enabled=bool(data.get("enabled", True)),
            model=data.get("model"),
            max_steps=data.get("max_steps"),
            push_channel_ids=list(data.get("push_channel_ids") or []),
            template=data.get("template"),
            last_run_at=data.get("last_run_at"),
            last_status=data.get("last_status"),
            next_run_at=data.get("next_run_at"),
        )


@dataclass
class JobRunResult:
    job_id: str
    status: str
    summary: str
    error: str | None = None
    tokens: int = 0
    push_results: list[dict[str, Any]] = field(default_factory=list)
    started_at: float = 0.0
    finished_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "summary": self.summary,
            "error": self.error,
            "tokens": self.tokens,
            "push_results": self.push_results,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }
