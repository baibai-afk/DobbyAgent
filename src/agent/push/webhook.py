from __future__ import annotations

import httpx

from agent.push.models import PushChannel, PushMessage, PushResult


def send_webhook(channel: PushChannel, message: PushMessage) -> PushResult:
    url = str(channel.config.get("url", "")).strip()
    if not url:
        return PushResult(channel.id, channel.type, False, "Missing webhook url")

    payload = {
        "title": message.title,
        "body": message.body,
        "metadata": message.metadata,
    }
    try:
        response = httpx.post(url, json=payload, timeout=30.0)
        if response.status_code >= 400:
            return PushResult(
                channel.id,
                channel.type,
                False,
                f"HTTP {response.status_code}: {response.text[:200]}",
            )
        return PushResult(channel.id, channel.type, True, "sent")
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        return PushResult(channel.id, channel.type, False, str(exc))
