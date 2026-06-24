import json
import unittest

from agent.memory import TaskMemory
from agent.multi.handoff import format_handoff_json, parse_handoff
from agent.multi.runner import SubagentResult, format_spawn_output


class TestHandoff(unittest.TestCase):
    def test_parse_plain_text_fallback(self) -> None:
        handoff = parse_handoff("Implemented feature X")
        self.assertEqual(handoff["status"], "done")
        self.assertEqual(handoff["summary"], "Implemented feature X")
        self.assertEqual(handoff["files_changed"], [])

    def test_parse_json_block(self) -> None:
        text = """```json
{"status": "done", "summary": "Patched main.py", "files_changed": ["main.py"]}
```"""
        handoff = parse_handoff(text)
        self.assertEqual(handoff["summary"], "Patched main.py")
        self.assertEqual(handoff["files_changed"], ["main.py"])

    def test_format_spawn_output_includes_handoff_json(self) -> None:
        handoff = {
            "status": "done",
            "summary": "Done",
            "files_changed": ["a.py"],
            "commands_run": [],
            "artifacts": [],
            "blockers": [],
            "verify_suggestions": ["pytest"],
        }
        results = [
            SubagentResult(
                role="coder",
                task="fix",
                success=True,
                summary="Done",
                handoff=handoff,
            )
        ]
        output = format_spawn_output(results, TaskMemory())
        self.assertIn("--- Handoff (JSON) ---", output)
        self.assertIn(format_handoff_json(handoff), output)
        parsed = json.loads(output.split("--- Handoff (JSON) ---")[1].strip().split("\n\n")[0])
        self.assertEqual(parsed["files_changed"], ["a.py"])


if __name__ == "__main__":
    unittest.main()
