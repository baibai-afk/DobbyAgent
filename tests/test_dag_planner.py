import unittest

from agent.reasoning.plan import (
    PlanNode,
    mark_node_done,
    parse_plan_response,
    ready_nodes,
)


class TestDagPlanner(unittest.TestCase):
    def test_parse_dag_nodes(self) -> None:
        content = """
        {
          "reasoning": "split research then implement",
          "nodes": [
            {"id": "n1", "task": "research", "deps": []},
            {"id": "n2", "task": "implement", "deps": ["n1"]}
          ]
        }
        """
        result = parse_plan_response(content)
        assert result is not None
        self.assertEqual(result.reasoning, "split research then implement")
        self.assertEqual(len(result.nodes), 2)
        self.assertEqual(result.nodes[1].deps, ["n1"])

    def test_cycle_rejected(self) -> None:
        content = """
        {
          "reasoning": "bad",
          "nodes": [
            {"id": "n1", "task": "a", "deps": ["n2"]},
            {"id": "n2", "task": "b", "deps": ["n1"]}
          ]
        }
        """
        self.assertIsNone(parse_plan_response(content))

    def test_ready_nodes_and_mark_done(self) -> None:
        nodes = [
            PlanNode(id="n1", task="first", deps=[], status="active"),
            PlanNode(id="n2", task="second", deps=["n1"]),
        ]
        self.assertEqual(ready_nodes(nodes), [])
        mark_node_done(nodes, "n1")
        active = [n for n in nodes if n.status == "active"]
        self.assertEqual(active[0].id, "n2")

    def test_cache_hit_returns_a_copy_of_the_cached_plan(self) -> None:
        """A cached plan used to crash: ``PlanNode`` was shadowed by a redundant
        local import further down ``run_dag_planning``, so this path raised
        ``UnboundLocalError`` on every cache hit."""
        from unittest.mock import patch

        from agent.planner import PlanResult, run_dag_planning

        cached = PlanResult(
            reasoning="cached reasoning",
            nodes=[PlanNode(id="n1", task="do a thing", deps=[])],
        )
        with patch("agent.planner._dag_plan_cache", {"goal x": cached}):
            result = run_dag_planning("goal x", llm=None)

        self.assertIsNotNone(result)
        self.assertEqual(result.reasoning, "cached reasoning")
        self.assertEqual([n.id for n in result.nodes], ["n1"])
        # Must be a copy so callers cannot mutate the cache.
        self.assertIsNot(result.nodes[0], cached.nodes[0])


if __name__ == "__main__":
    unittest.main()
