from __future__ import annotations

from agent.loop import _prepare_memory, _should_refresh_last_user_message
from agent.memory import TaskMemory
from agent.tools.base import ToolRegistry


def _mem_with_user(content: str) -> TaskMemory:
    mem = TaskMemory()
    mem.messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": content},
    ]
    return mem


def test_should_refresh_same_goal_or_attachment_enrichment() -> None:
    assert _should_refresh_last_user_message("hello", "hello")
    assert _should_refresh_last_user_message("hello", "hello\n\nAttached files:\n- doc: foo.txt")
    assert not _should_refresh_last_user_message("第一句", "第二句")


def test_prepare_memory_appends_new_user_turn_after_prior_user() -> None:
    mem = _mem_with_user("第一句")
    _prepare_memory(mem, "第二句", ToolRegistry())
    user_msgs = [m["content"] for m in mem.messages if m.get("role") == "user"]
    assert user_msgs == ["第一句", "第二句"]


def test_prepare_memory_refreshes_same_goal_without_duplicating() -> None:
    mem = _mem_with_user("hello")
    _prepare_memory(mem, "hello", ToolRegistry())
    user_msgs = [m["content"] for m in mem.messages if m.get("role") == "user"]
    assert user_msgs == ["hello"]


def test_prepare_memory_appends_after_assistant_reply() -> None:
    mem = TaskMemory()
    mem.messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "第一句"},
        {"role": "assistant", "content": "回复"},
    ]
    _prepare_memory(mem, "第二句", ToolRegistry())
    user_msgs = [m["content"] for m in mem.messages if m.get("role") == "user"]
    assert user_msgs == ["第一句", "第二句"]
