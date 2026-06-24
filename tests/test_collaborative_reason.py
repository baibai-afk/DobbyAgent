import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.tools.collaborative_reason import CollaborativeReasonTool


class TestCollaborativeReason(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.tools.collaborative_reason.LLMClient")
    @patch("agent.tools.collaborative_reason.get_settings")
    def test_collaborative_round(self, mock_settings, mock_client_cls):
        settings = MagicMock()
        settings.default_model = "gpt-4o-mini"
        settings.collaborative_critic_model = "claude-3-5-sonnet-20241022"
        mock_settings.return_value = settings

        proposer = MagicMock()
        critic = MagicMock()
        proposer.complete.side_effect = [
            {"content": "Initial answer"},
            {"content": "Revised answer"},
        ]
        critic.complete.return_value = {"content": "Needs more detail"}
        mock_client_cls.side_effect = [proposer, critic]

        result = CollaborativeReasonTool().run(question="Why is the sky blue?", rounds=1)

        self.assertTrue(result.success)
        self.assertIn("Initial answer", result.output)
        self.assertIn("Needs more detail", result.output)
        self.assertIn("Revised answer", result.output)
        self.assertIn("Synthesis", result.output)


if __name__ == "__main__":
    unittest.main()
