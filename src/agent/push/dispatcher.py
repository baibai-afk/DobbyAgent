from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from agent.push.dingtalk import send_dingtalk
from agent.push.email import send_email
from agent.push.feishu import send_feishu
from agent.push.models import PushChannel, PushMessage, PushResult
from agent.push.store import get_channel, load_channels
from agent.push.webhook import send_webhook
from agent.push.wecom import send_wecom

_SENDERS = {
    "webhook": send_webhook,
    "email": send_email,
    "dingtalk": send_dingtalk,
    "feishu": send_feishu,
    "wecom": send_wecom,
}


def send_to_channel(channel: PushChannel, message: PushMessage) -> PushResult:
    if not channel.enabled:
        return PushResult(channel.id, channel.type, False, "Channel disabled")
    sender = _SENDERS.get(channel.type)
    if sender is None:
        return PushResult(channel.id, channel.type, False, f"Unknown channel type: {channel.type}")
    return sender(channel, message)


def dispatch_push(
    channel_ids: list[str],
    message: PushMessage,
) -> list[PushResult]:
    if not channel_ids:
        return []

    channels: list[PushChannel] = []
    for channel_id in channel_ids:
        channel = get_channel(channel_id)
        if channel is not None:
            channels.append(channel)

    if not channels:
        return []

    if len(channels) == 1:
        return [send_to_channel(channels[0], message)]

    results: list[PushResult | None] = [None] * len(channels)
    with ThreadPoolExecutor(max_workers=min(4, len(channels))) as pool:
        futures = {
            pool.submit(send_to_channel, channel, message): index
            for index, channel in enumerate(channels)
        }
        for future in as_completed(futures):
            index = futures[future]
            results[index] = future.result()
    return [r for r in results if r is not None]


def send_test(channel_id: str, message: str) -> PushResult:
    channel = get_channel(channel_id)
    if channel is None:
        return PushResult(channel_id, "unknown", False, "Channel not found")
    return send_to_channel(
        channel,
        PushMessage(title="Agent Push Test", body=message),
    )
