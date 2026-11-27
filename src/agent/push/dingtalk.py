from __future__ import annotations

import base64
import hashlib
import hmac
import time
import urllib.parse

import httpx

from agent.push.models import PushChannel, PushMessage, PushResult


def _dingtalk_signed_url(webhook: str, secret: str) -> str:
    timestamp = str(round(time.time() * 1000))
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(
        secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={timestamp}&sign={sign}"


def send_dingtalk(channel: PushChannel, message: PushMessage) -> PushResult:
    webhook = str(channel.config.get("webhook", "")).strip()
    if not webhook:
        return PushResult(channel.id, channel.type, False, "Missing dingtalk webhook")

    secret = str(channel.config.get("secret", "")).strip()
    url = _dingtalk_signed_url(webhook, secret) if secret else webhook

    text = f"## {message.title}\n\n{message.body}"
    payload = {"msgtype": "markdown", "markdown": {"title": message.title, "text": text}}
    try:
        response = httpx.post(url, json=payload, timeout=30.0)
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
