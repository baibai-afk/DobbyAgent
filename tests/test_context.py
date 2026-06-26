import copy
import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.context import CompressCache, compress_messages
from agent.memory import TaskMemory


class TestCompressMessages(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_compress_does_not_repair(self) -> None:
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
        ]
        compressed = compress_messages(messages, step=1)
        self.assertEqual(len(compressed), 3)
        self.assertEqual(compressed[-1]["role"], "assistant")

    def test_incremental_cache_reuses_view(self) -> None:
        messages = [{"role": "user", "content": "hello"}]
        cache = CompressCache()
        first = compress_messages(messages, step=1, cache=cache)
        second = compress_messages(messages, step=1, cache=cache)
        self.assertIsNot(first, second)
        self.assertEqual(first, second)
        self.assertIs(cache.view, first)

    def test_incremental_append_tail(self) -> None:
        with patch("agent.context.get_settings") as mock_settings:
            settings = mock_settings.return_value
            settings.memory_keep_turns = 4
            settings.memory_compress_after_steps = 100
            settings.tool_result_max_chars = 400
            settings.incremental_compress_enabled = True

            cache = CompressCache()
            base = [{"role": "user", "content": "a"}]
            compress_messages(base, step=1, cache=cache)
            extended = base + [{"role": "assistant", "content": "b"}]
            result = compress_messages(extended, step=1, cache=cache)
            self.assertEqual(len(result), 2)
            self.assertEqual(result[-1]["content"], "b")


class TestRepairMessages(unittest.TestCase):
    def test_repair_still_fills_missing_tool_results(self) -> None:
        from agent.context import repair_tool_call_messages

        messages = [
            {"role": "system", "content": "sys"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
        ]
        repaired = repair_tool_call_messages(messages)
        self.assertEqual(repaired[2]["role"], "tool")

    def test_repair_drops_orphan_tool_messages(self) -> None:
        from agent.context import prepare_messages_for_tool_api, repair_tool_call_messages

        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "go"},
            {
                "role": "tool",
                "tool_call_id": "orphan",
                "name": "read_file",
                "content": "data",
            },
            {"role": "assistant", "content": "done"},
        ]
        repaired = repair_tool_call_messages(messages)
        roles = [m["role"] for m in repaired]
        self.assertEqual(roles, ["system", "user", "assistant"])

    def test_prepare_normalizes_assistant_tool_content(self) -> None:
        from agent.context import prepare_messages_for_tool_api

        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "1", "name": "read_file", "content": "ok"},
        ]
        prepared = prepare_messages_for_tool_api(messages)
        assistant = prepared[2]
        self.assertIsNone(assistant["content"])
        self.assertEqual(prepared[3]["role"], "tool")

    def test_flatten_removes_tool_roles(self) -> None:
        from agent.context import flatten_tool_messages_for_llm

        messages = [
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "1", "name": "read_file", "content": "ok"},
        ]
        flat = flatten_tool_messages_for_llm(messages)
        self.assertEqual([m["role"] for m in flat], ["user", "assistant"])
        self.assertIn("[Tool read_file]", flat[1]["content"])


if __name__ == "__main__":
    unittest.main()