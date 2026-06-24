import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.data_reset import reset_agent_data


class TestDataReset(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_requires_yes_flag(self) -> None:
        with self.assertRaises(ValueError):
            reset_agent_data(yes=False)

    def test_preserves_settings_and_clears_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / ".agent"
            root.mkdir()
            (root / "settings.json").write_text('{"model":"x"}', encoding="utf-8")
            (root / "mcp.json.example").write_text("{}", encoding="utf-8")
            (root / "templates").mkdir()
            (root / "templates" / "packs").mkdir()
            (root / "runs").mkdir()
            (root / "runs" / "trace.json").write_text("{}", encoding="utf-8")
            (root / "skills").mkdir()
            (root / "skills" / "custom").mkdir()
            (root / "skills" / "custom" / "SKILL.md").write_text("x", encoding="utf-8")
            (root / "schedules").mkdir()
            (root / "schedules" / "jobs.json").write_text('[{"id":"j1"}]', encoding="utf-8")

            with patch("agent.data_reset.agent_dir", return_value=root):
                stats = reset_agent_data(yes=True)

            self.assertTrue((root / "settings.json").exists())
            self.assertTrue((root / "mcp.json.example").exists())
            self.assertTrue((root / "templates" / "packs").exists())
            jobs_text = (root / "schedules" / "jobs.json").read_text(encoding="utf-8")
            self.assertIn('"jobs"', jobs_text)
            self.assertFalse((root / "runs" / "trace.json").exists())
            self.assertFalse((root / "skills" / "custom").exists())
            self.assertGreaterEqual(stats["removed_files"], 1)


if __name__ == "__main__":
    unittest.main()
