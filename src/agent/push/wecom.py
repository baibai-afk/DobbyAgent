from __future__ import annotations

import httpx

from agent.push.models import PushChannel, PushMessage, PushResult


def send_wecom(channel: PushChannel, message: PushMessage) -> PushResult:
    webhook = str(channel.config.get("webhook", "")).strip()
    if not webhook:
        return PushResult(channel.id, channel.type, False, "Missing wecom webhook")

    text = f"## {message.title}\n\n{message.body}"
    payload = {
        "msgtype": "markdown",
        "markdown": {"content": text},
    }
    try:
        response = httpx.post(webhook, json=payload, timeout=30.0)
        data = response.json()
        if response.status_code >= 400 or data.get("errcode", 0) != 0:
            return PushResult(
                channel.id,
                channel.type,
                False,
                data.get("errmsg", response.text[:200]),
            )
        return PushResult(channel.id, channel.type, True, "sent")
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        return PushResult(channel.id, channel.type, False, str(exc))
