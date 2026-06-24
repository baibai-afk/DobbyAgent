import json
import tempfile
import unittest
from pathlib import Path

from agent.output.engine import (
    detect_output_format,
    format_final_answer,
    format_structured,
    normalize_output_format,
    resolve_output_format,
)
from agent.loop import _final_content
from agent.memory import TaskMemory


class TestOutputEngine(unittest.TestCase):
    def test_json_wraps_plain_text(self) -> None:
        result = format_final_answer("hello world", fmt="json")
        data = json.loads(result)
        self.assertEqual(data["answer"], "hello world")

    def test_json_parses_valid_json(self) -> None:
        payload = '{"items": [1, 2]}'
        result = format_final_answer(payload, fmt="json")
        self.assertIn('"items"', result)

    def test_table_from_key_value(self) -> None:
        text = "name: Alice\nrole: admin"
        result = format_final_answer(text, fmt="table")
        self.assertIn("| key | value |", result)
        self.assertIn("Alice", result)

    def test_mindmap_includes_mermaid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            from unittest.mock import patch

            with patch("agent.output.formats.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = Path(tmp)
                result = format_final_answer("- topic A\n- topic B", fmt="mindmap", title="Root")
            self.assertIn("mindmap", result)
            self.assertIn("Mermaid mindmap saved", result)

    def test_normalize_invalid(self) -> None:
        self.assertEqual(normalize_output_format("unknown"), "markdown")

    def test_format_structured_json(self) -> None:
        result = format_structured({"title": "T", "x": 1}, fmt="json")
        self.assertEqual(json.loads(result)["x"], 1)

    def test_auto_prose_stays_markdown(self) -> None:
        prose = "This is a plain paragraph without structure."
        self.assertEqual(detect_output_format(prose), "markdown")
        self.assertEqual(resolve_output_format("auto", prose), "markdown")
        result = format_final_answer(prose, fmt=resolve_output_format("auto", prose))
        self.assertEqual(result, prose)
        self.assertNotIn("mindmap", result)

    def test_auto_detects_json(self) -> None:
        payload = '{"ok": true}'
        self.assertEqual(detect_output_format(payload), "json")

    def test_auto_detects_table(self) -> None:
        text = "name: Alice\nrole: admin\nstatus: active"
        self.assertEqual(detect_output_format(text), "table")

    def test_auto_detects_mindmap(self) -> None:
        text = "- root\n  - child A\n  - child B"
        self.assertEqual(detect_output_format(text), "mindmap")

    def test_final_content_auto_prose(self) -> None:
        from unittest.mock import patch

        mem = TaskMemory(output_format="auto")
        with patch("agent.loop.get_settings") as mock_settings:
            mock_settings.return_value.output_format = "auto"
            mock_settings.return_value.guardrails_enabled = False
            result = _final_content(mem, "Plain answer text.")
        self.assertEqual(result, "Plain answer text.")


if __name__ == "__main__":
    unittest.main()
