import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.routing.model_router import pick_model


class TestRoutingWiring(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_previous_step_heavy_tools_route_heavy(self) -> None:
        from agent.config import Settings

        settings = Settings(
            routing_enabled=True,
            routing_fast_model="fast",
            routing_heavy_model="heavy",
            default_model="default",
        )
        mem = TaskMemory()
        mem.last_step_tool_names = ["run_python"]

        with patch("agent.routing.model_router.get_settings") as mock_settings:
            mock_settings.return_value = settings
            model = pick_model(
                step=2,
                tool_calls=[{"name": n} for n in mem.last_step_tool_names],
                last_error=False,
                session_goal=None,
                current_model="fast",
            )
        self.assertEqual(model, "heavy")


if __name__ == "__main__":
    unittest.main()
