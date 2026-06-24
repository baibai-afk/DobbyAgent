import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.templates.packs import (
    apply_template,
    install_template_pack,
    list_template_packs,
    resolve_schedule_prompt,
)


class TestTemplatePacks(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_install_and_apply_goal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            source = workspace / "source-pack"
            source.mkdir()
            (source / "manifest.json").write_text(
                json.dumps({"name": "demo", "description": "Demo pack"}),
                encoding="utf-8",
            )
            (source / "goal.txt").write_text("Fix the failing tests.", encoding="utf-8")
            (source / "schedule.json").write_text(
                json.dumps({"cron": "0 8 * * *", "prompt": "Run demo"}),
                encoding="utf-8",
            )

            with patch("agent.templates.packs.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                name = install_template_pack(source)
                self.assertEqual(name, "demo")

                packs = list_template_packs()
                self.assertTrue(any(p["name"] == "demo" for p in packs))

                goal_payload = apply_template("demo", mode="goal")
                self.assertIn("Fix the failing tests.", goal_payload["goal"])

                schedule_payload = apply_template("demo", mode="schedule")
                self.assertEqual(schedule_payload["schedule"]["cron"], "0 8 * * *")

    def test_resolve_builtin_template(self) -> None:
        prompt = resolve_schedule_prompt("daily_report", None)
        self.assertIn("daily report", prompt.lower())

    def test_resolve_unknown_template_raises(self) -> None:
        with self.assertRaises(ValueError):
            resolve_schedule_prompt("not-a-template", None)


if __name__ == "__main__":
    unittest.main()
