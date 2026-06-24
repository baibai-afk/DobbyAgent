import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.goal.models import SessionGoal
from agent.routing.model_router import pick_model


class TestModelRouter(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _settings(self, **overrides):
        from agent.config import Settings

        base = Settings(
            routing_enabled=True,
            routing_fast_model="fast-model",
            routing_heavy_model="heavy-model",
            default_model="default-model",
            routing_budget_block_pct=80,
        )
        return base.model_copy(update=overrides)

    def test_first_step_uses_fast(self) -> None:
        with patch("agent.routing.model_router.get_settings") as mock_settings:
            mock_settings.return_value = self._settings()
            model = pick_model(
                step=1,
                tool_calls=None,
                last_error=False,
                session_goal=None,
                current_model="default-model",
            )
            self.assertEqual(model, "fast-model")

    def test_heavy_tool_uses_heavy_model(self) -> None:
        with patch("agent.routing.model_router.get_settings") as mock_settings:
            mock_settings.return_value = self._settings()
            model = pick_model(
                step=2,
                tool_calls=[{"name": "write_file"}],
                last_error=False,
                session_goal=None,
                current_model="fast-model",
            )
            self.assertEqual(model, "heavy-model")

    def test_error_upgrades_to_heavy(self) -> None:
        with patch("agent.routing.model_router.get_settings") as mock_settings:
            mock_settings.return_value = self._settings()
            model = pick_model(
                step=2,
                tool_calls=None,
                last_error=True,
                session_goal=None,
                current_model="fast-model",
            )
            self.assertEqual(model, "heavy-model")

    def test_budget_block_keeps_fast(self) -> None:
        goal = SessionGoal(session_id="g1", description="test", token_budget=100, tokens_used=85)
        with patch("agent.routing.model_router.get_settings") as mock_settings:
            mock_settings.return_value = self._settings()
            model = pick_model(
                step=2,
                tool_calls=[{"name": "write_file"}],
                last_error=True,
                session_goal=goal,
                current_model="fast-model",
            )
            self.assertEqual(model, "fast-model")


if __name__ == "__main__":
    unittest.main()
