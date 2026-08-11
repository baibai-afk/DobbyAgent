import unittest

from agent.reasoning.plan import (
    PlanNode,
    PlanResult,
    build_dag_plan_user_message,
    build_linear_plan_user_message,
    build_plan_execution_rules,
    parse_plan_response,
    plan_prompt_section,
)


class TestPlanMessages(unittest.TestCase):
    def test_user_message_excludes_spawn_rules(self) -> None:
        tasks = ["Search repo", "spawn_subagent(role=explorer, task='find x')"]
        text = build_linear_plan_user_message(tasks)
        self.assertIn("Search repo", text)
        self.assertNotIn("spawn_subagent", text)
        self.assertNotIn("Rules:", text)

    def test_dag_user_message_sanitizes_tasks(self) -> None:
        nodes = [PlanNode(id="n1", task="spawn_subagents(tasks=[a,b]) explore")]
        text = build_dag_plan_user_message(None, nodes)
        self.assertNotIn("spawn_subagents", text)
        self.assertIn("explore", text)

    def test_execution_rules_include_delegation(self) -> None:
        rules = build_plan_execution_rules(dag=False)
        joined = "\n".join(rules)
        self.assertIn("spawn_subagent", joined)
        self.assertIn("complete_plan_step", joined)

    def test_system_plan_section_has_rules_not_in_user_message(self) -> None:
        nodes = [
            PlanNode(id="n1", task="Explore codebase", status="active"),
            PlanNode(id="n2", task="Implement fix", deps=["n1"]),
        ]
        section = plan_prompt_section(PlanResult(reasoning="test", nodes=nodes), nodes)
        self.assertIn("spawn_subagent", section)
        user_msg = build_dag_plan_user_message(PlanResult(reasoning="test", nodes=nodes), nodes)
        self.assertNotIn("Rules:", user_msg)

    def test_parse_plan_response_sanitizes_tasks(self) -> None:
        raw = (
            '{"subtasks": ["Search repo", "spawn_subagent(role=explorer, task=\'find x\')"], '
            '"reasoning": "test"}'
        )
        result = parse_plan_response(raw)
        self.assertIsNotNone(result)
        assert result is not None
        self.assertNotIn("spawn_subagent", result.nodes[0].task)
        self.assertIn("find x", result.nodes[1].task)


if __name__ == "__main__":
    unittest.main()
