import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.multi.arbitration import arbitrate_results, detect_conflicts
from agent.multi.runner import SubagentResult


class TestMultiArbitration(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_detect_negation_conflict(self) -> None:
        results = [
            SubagentResult(role="explorer", task="a", success=True, summary="The flag is enabled"),
            SubagentResult(role="explorer", task="b", success=True, summary="The flag is not enabled"),
        ]
        conflicts = detect_conflicts(results, None)
        self.assertTrue(conflicts)
        self.assertEqual(conflicts[0].severity, "high")

    def test_arbitrate_with_mock_llm(self) -> None:
        results = [
            SubagentResult(role="retriever", task="a", success=True, summary="Answer is 42"),
            SubagentResult(role="retriever", task="b", success=True, summary="Answer is 43"),
        ]
        conflicts = detect_conflicts(results, None)
        fake_json = (
            '{"consensus":"uncertain","conflicts":[],"recommendation":"re-run","confidence":0.4}'
        )
        with patch("agent.multi.arbitration.LLMClient") as mock_client:
            mock_client.return_value.complete.return_value = {"content": fake_json}
            with patch("agent.multi.arbitration.get_settings") as mock_settings:
                mock_settings.return_value.multi_agent_arbitrator_model = None
                mock_settings.return_value.default_model = "gpt-4o-mini"
                mock_settings.return_value.multi_agent_arbitration_min_confidence = 0.6
                outcome = arbitrate_results(results, conflicts)
        self.assertIn("uncertain", outcome.consensus)
        self.assertLess(outcome.confidence, 0.6)
        self.assertIn("re-run", outcome.recommendation.lower())


if __name__ == "__main__":
    unittest.main()
