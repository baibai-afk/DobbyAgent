from __future__ import annotations

import httpx

from agent.push.models import PushChannel, PushMessage, PushResult


def send_feishu(channel: PushChannel, message: PushMessage) -> PushResult:
    webhook = str(channel.config.get("webhook", "")).strip()
    if not webhook:
        return PushResult(channel.id, channel.type, False, "Missing feishu webhook")

    text = f"**{message.title}**\n\n{message.body}"
    payload = {
        "msg_type": "text",
        "content": {"text": text},
    }
    try:
        response = httpx.post(webhook, json=payload, timeout=30.0)
        data = response.json()
        if response.status_code >= 400:
            return PushResult(channel.id, channel.type, False, response.text[:200])
        if data.get("code", 0) not in (0, None):
            return PushResult(channel.id, channel.type, False, str(data.get("msg", "feishu error")))
        if data.get("StatusCode", 0) not in (0, None):
            return PushResult(
                channel.id,
                channel.type,
                False,
                str(data.get("StatusMessage", "feishu error")),
            )
        return PushResult(channel.id, channel.type, True, "sent")
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        return PushResult(channel.id, channel.type, False, str(exc))
