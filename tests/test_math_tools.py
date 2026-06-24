import unittest

from agent.tools.math_tools import CalculateStatsTool, CalculateTool, safe_evaluate


class TestMathTools(unittest.TestCase):
    def test_calculate_basic(self) -> None:
        tool = CalculateTool()
        result = tool.run(expression="sqrt(2)*3")
        self.assertTrue(result.success)
        self.assertAlmostEqual(float(result.output), 3 * (2**0.5), places=6)

    def test_calculate_integer_format(self) -> None:
        result = CalculateTool().run(expression="2+2")
        self.assertTrue(result.success)
        self.assertEqual(result.output, "4")

    def test_calculate_rejects_import(self) -> None:
        result = CalculateTool().run(expression="__import__('os')")
        self.assertFalse(result.success)

    def test_safe_evaluate_rejects_variables(self) -> None:
        with self.assertRaises(ValueError):
            safe_evaluate("x + 1")

    def test_calculate_stats(self) -> None:
        result = CalculateStatsTool().run(values=[1, 2, 3, 4])
        self.assertTrue(result.success)
        self.assertIn("mean: 2.5", result.output)
        self.assertIn("median: 2.5", result.output)
        self.assertIn("stdev:", result.output)

    def test_calculate_stats_empty(self) -> None:
        result = CalculateStatsTool().run(values=[])
        self.assertFalse(result.success)


if __name__ == "__main__":
    unittest.main()
