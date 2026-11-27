import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.context import collapse_earliest_turn


class TestSemanticSummary(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_heuristic_accumulates_prior_summary(self) -> None:
        messages = [
            {"role": "system", "content": "Earlier step summary: first turn."},
            {"role": "user", "content": "one"},
            {"role": "assistant", "content": "did one"},
            {"role": "user", "content": "two"},
            {"role": "assistant", "content": "did two"},
        ]
        with patch("agent.context.get_settings") as mock_settings:
            mock_settings.return_value.llm_memory_summarize_enabled = False
            out = collapse_earliest_turn(messages)
        summaries = [m for m in out if m.get("role") == "system"]
        # The prior summary is folded in, not duplicated.
        self.assertEqual(len(summaries), 1)
        self.assertIn("first turn.", summaries[0]["content"])
        # The most recent turn is preserved.
        self.assertTrue(any(m.get("content") == "two" for m in out))

    def test_llm_summary_reuses_provided_client(self) -> None:
        llm = MagicMock()
        llm.complete.return_value = {"content": "Merged summary of both turns."}
        messages = [
            {"role": "user", "content": "one"},
            {"role": "assistant", "content": "did one"},
            {"role": "user", "content": "two"},
            {"role": "assistant", "content": "did two"},
        ]
        with patch("agent.context.get_settings") as mock_settings:
            mock_settings.return_value.llm_memory_summarize_enabled = True
            out = collapse_earliest_turn(messages, llm=llm)
        self.assertEqual(llm.complete.call_count, 1)
        self.assertTrue(
            any("Merged summary of both turns." in str(m.get("content", "")) for m in out)
        )

    def test_single_turn_is_untouched(self) -> None:
        messages = [
            {"role": "user", "content": "only"},
            {"role": "assistant", "content": "reply"},
        ]
        out = collapse_earliest_turn(messages)
        self.assertEqual(out, messages)


if __name__ == "__main__":
    unittest.main()
