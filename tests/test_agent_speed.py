import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.loop import AgentLoop, _after_act_step
from agent.memory import TaskMemory
from agent.tools.base import ToolRegistry


class TestSpeedDefaults(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_schema_trim_and_paor_defaults(self) -> None:
        from agent.config import Settings

        settings = Settings(_env_file=None)
        self.assertTrue(settings.schema_trim_enabled)
        self.assertFalse(settings.paor_enabled)
        self.assertFalse(settings.rag_auto_index)

    @patch("agent.loop.build_agent_registry")
    def test_reuses_registry_on_second_turn(self, mock_build) -> None:
        registry = ToolRegistry()
        mock_build.return_value = registry

        mem = TaskMemory()
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "ok"},
        ]
        llm = MagicMock()
        llm.model = "test"
        llm.stream_complete.return_value = iter([])
        llm.complete.return_value = {
            "content": "done",
            "tool_calls": [
                {
                    "id": "1",
                    "name": "finish_task",
                    "arguments": {"result": "done"},
                }
            ],
            "usage": {},
            "cost": 0,
        }

        loop = AgentLoop(registry=registry)
        loop.llm = llm

        with patch("agent.loop.get_settings") as mock_settings:
            settings = MagicMock()
            settings.llm_stream_enabled = False
            settings.session_checkpoint_steps = 0
            settings.paor_enabled = False
            settings.routing_enabled = False
            settings.rag_enabled = False
            settings.rag_auto_index = False
            settings.rag_auto_recall = False
            settings.memory_auto_recall = False
            settings.lessons_auto_recall = False
            settings.memory_tiered_recall_enabled = False
            settings.trace_enabled = False
            settings.max_steps = 5
            settings.guardrails_enabled = False
            settings.skills_auto_match = False
            settings.enable_planning = False
            settings.planning_require_keyword = True
            settings.require_tool_approval = False
            settings.schema_trim_enabled = True
            settings.plan_fast_exec = True
            settings.reflection_enabled = False
            settings.replan_enabled = False
            mock_settings.return_value = settings

            with patch("agent.loop.execute_tool_calls") as mock_exec:
                from agent.tool_runner import ExecutedToolCall
                from agent.tools.base import ToolResult

                mock_exec.return_value = [
                    ExecutedToolCall(
                        call={"id": "1", "name": "finish_task", "arguments": {"result": "done"}},
                        result=ToolResult(success=True, output="done"),
                    )
                ]
                with patch("agent.loop._should_finalize_task", return_value=True):
                    list(loop.run_stream("second message", memory=mem, resume=False))

        mock_build.assert_not_called()

    def test_after_act_skips_paor_when_reflection_off(self) -> None:
        mem = TaskMemory()
        registry = ToolRegistry()
        llm = MagicMock()
        with patch("agent.loop.get_settings") as mock_settings:
            settings = MagicMock()
            settings.plan_fast_exec = False
            settings.paor_enabled = True
            settings.reflection_enabled = False
            settings.replan_enabled = False
            mock_settings.return_value = settings
            with patch("agent.reasoning.paor.run_post_act_paor") as mock_paor:
                list(_after_act_step(mem, 1, "goal", registry, llm))
                mock_paor.assert_not_called()


class TestMcpToolsCache(unittest.TestCase):
    def test_list_all_tools_cached(self) -> None:
        from agent.mcp.manager import MCPManager

        mgr = MCPManager()
        calls = {"n": 0}

        def fake_run(coro):
            calls["n"] += 1
            # close coroutine
            if hasattr(coro, "close"):
                coro.close()
            return []

        mgr._run = fake_run  # type: ignore[method-assign]
        with patch("agent.mcp.manager.load_mcp_config") as load_cfg:
            cfg = MagicMock()
            cfg.parsed_servers.return_value = {}
            load_cfg.return_value = cfg
            mgr.list_all_tools()
            mgr.list_all_tools()
        self.assertEqual(calls["n"], 1)


if __name__ == "__main__":
    unittest.main()
