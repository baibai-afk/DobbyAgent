import asyncio
from unittest.mock import MagicMock, patch

from agent.desktop import chat as chat_module
from agent.desktop.chat import stream_agent_events


def test_stream_agent_events_emits_keepalive_when_idle() -> None:
    runtime = MagicMock()
    runtime.memory.session_id = "sess-1"

    frames: list[str] = []

    async def collect() -> None:
        async for chunk in stream_agent_events(goal="test", runtime=runtime):
            frames.append(chunk)

    async def run_with_timeout() -> None:
        task = asyncio.create_task(collect())
        await asyncio.sleep(0.35)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    with patch("agent.desktop.chat.threading.Thread") as thread_cls:
        thread_cls.return_value.start = MagicMock()
        with patch.object(chat_module, "SSE_POLL_TIMEOUT", 0.05):
            with patch.object(chat_module, "SSE_HEARTBEAT_INTERVAL", 0.2):
                asyncio.run(run_with_timeout())

    assert any(": keepalive" in frame for frame in frames)
