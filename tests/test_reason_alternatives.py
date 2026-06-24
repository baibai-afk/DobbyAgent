import unittest
from unittest.mock import MagicMock, patch

from agent.tools.reason_tools import ReasonAlternativesTool


class TestReasonAlternatives(unittest.TestCase):
    @patch("agent.tools.reason_tools.LLMClient")
    def test_reason_alternatives_flow(self, mock_client_cls: MagicMock) -> None:
        proposer = MagicMock()
        critic = MagicMock()
        mock_client_cls.side_effect = [proposer, critic]

        proposer.complete.return_value = {
            "content": (
                '{"options":[{"id":"A","summary":"fast","pros":"quick","cons":"risky"},'
                '{"id":"B","summary":"safe","pros":"stable","cons":"slow"}]}'
            )
        }
        critic.complete.return_value = {
            "content": (
                '{"ranked":[{"id":"B","score":9,"rationale":"safer"}],'
                '"recommended":"B"}'
            )
        }

        with patch("agent.tools.reason_tools.get_settings") as mock_settings:
            mock_settings.return_value.default_model = "fast"
            mock_settings.return_value.collaborative_critic_model = "critic"
            result = ReasonAlternativesTool().run(problem="pick deployment strategy", num_options=2)

        self.assertTrue(result.success)
        self.assertIn("Recommended: B", result.output)


if __name__ == "__main__":
    unittest.main()
