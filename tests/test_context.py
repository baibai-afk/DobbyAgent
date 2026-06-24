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


if __name__ == "__main__":
    unittest.main()