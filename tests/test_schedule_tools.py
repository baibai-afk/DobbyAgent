from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.tools.schedule_tools import CreateScheduleTool, ListSchedulesTool, RemoveScheduleTool


class TestScheduleTools(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)

        self.settings = type("S", (), {})()
        self.settings.schedule_enabled = True
        self.settings.schedule_embed_in_desktop = True
        self.settings.schedule_timezone = "Asia/Shanghai"
        self.settings.resolve_workspace = lambda: self.workspace

        for target in (
            "agent.config.get_settings",
            "agent.schedule.store.get_settings",
            "agent.tools.schedule_tools.get_settings",
        ):
            patcher = patch(target, return_value=self.settings)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_create_schedule_with_cron_and_prompt(self) -> None:
        tool = CreateScheduleTool()
        result = tool.run(
            name="News digest",
            prompt="Search and summarize top tech news. Call finish_task with markdown.",
            cron="0 8 * * *",
        )
        self.assertTrue(result.success)
        self.assertIn("id=", result.output)

        jobs_path = self.workspace / ".agent" / "schedules" / "jobs.json"
        data = json.loads(jobs_path.read_text(encoding="utf-8"))
        self.assertEqual(len(data["jobs"]), 1)
        self.assertEqual(data["jobs"][0]["cron"], "0 8 * * *")
        self.assertIn("tech news", data["jobs"][0]["prompt"])

    def test_create_schedule_with_template(self) -> None:
        tool = CreateScheduleTool()
        result = tool.run(name="Digest", template="web_digest")
        self.assertTrue(result.success)
        self.assertIn("0 9 * * *", result.output)

    def test_list_and_remove_schedule(self) -> None:
        create = CreateScheduleTool()
        created = create.run(name="Brief", prompt="Daily brief", cron="daily_8am")
        self.assertTrue(created.success)
        job_id = created.output.split("id=")[1].split(")")[0]

        listed = ListSchedulesTool().run()
        self.assertTrue(listed.success)
        self.assertIn(job_id, listed.output)

        removed = RemoveScheduleTool().run(job_id=job_id)
        self.assertTrue(removed.success)
        self.assertIn("No scheduled jobs", ListSchedulesTool().run().output)

    def test_create_schedule_disabled(self) -> None:
        self.settings.schedule_enabled = False
        result = CreateScheduleTool().run(name="X", prompt="Y", cron="0 8 * * *")
        self.assertFalse(result.success)
        self.assertIn("disabled", result.output.lower())


if __name__ == "__main__":
    unittest.main()
