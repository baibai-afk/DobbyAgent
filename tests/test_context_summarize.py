import unittest

from agent.context import summarize_tool_output


class TestSummarizeToolOutput(unittest.TestCase):
    def test_short_content_unchanged(self) -> None:
        text = "hello\nworld"
        self.assertEqual(summarize_tool_output(text, 100), text)

    def test_large_output_keeps_head_tail_and_errors(self) -> None:
        lines = ["ok line"] * 20
        lines[10] = "Error: something failed badly"
        lines[15] = "Traceback (most recent call last)"
        content = "\n".join(lines) + "\n" + ("padding line\n" * 80)
        summary = summarize_tool_output(content, 400)
        self.assertLess(len(summary), len(content))
        self.assertIn("ok line", summary)
        self.assertIn("Error: something failed badly", summary)
        self.assertIn("summarized tool output", summary)

    def test_unicode_content(self) -> None:
        content = "成功\n" + ("行\n" * 200) + "失败: 无法连接"
        summary = summarize_tool_output(content, 300)
        self.assertIn("失败", summary)


if __name__ == "__main__":
    unittest.main()
