import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from agent.cli import app
from agent.config import reset_settings


class TestCliConfig(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.runner = CliRunner()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        patcher = patch("agent.config.load_stored_settings")
        self.mock_load = patcher.start()
        self.addCleanup(patcher.stop)
        self.mock_load.return_value = {}

        save_patcher = patch("agent.config.save_stored_settings")
        self.mock_save = save_patcher.start()
        self.addCleanup(save_patcher.stop)

        recent_patcher = patch("agent.config.get_recent_workspaces", return_value=[])
        recent_patcher.start()
        self.addCleanup(recent_patcher.stop)

        settings_patcher = patch("agent.config.Settings")
        self.mock_settings_cls = settings_patcher.start()
        self.addCleanup(settings_patcher.stop)
        base = self.mock_settings_cls.return_value
        base.workspace_root = self.workspace
        base.default_model = "gpt-4o-mini"
        base.max_steps = 15
        base.openai_api_key = None
        base.anthropic_api_key = None
        base.deepseek_api_key = None
        base.to_stored_dict.return_value = {
            "openai_api_key": None,
            "anthropic_api_key": None,
            "deepseek_api_key": None,
            "default_model": "gpt-4o-mini",
            "workspace_root": str(self.workspace),
            "max_steps": 15,
        }
        base.model_copy.return_value = base
        base.resolve_workspace.return_value = self.workspace
        base.to_public_dict.return_value = {
            "default_model": "gpt-4o-mini",
            "workspace_root": str(self.workspace),
            "max_steps": 15,
            "api_keys": {
                "openai": {"configured": False, "masked": None},
                "anthropic": {"configured": False, "masked": None},
                "deepseek": {"configured": False, "masked": None},
            },
        }
        base.apply_api_keys.return_value = None

    def test_config_set_saves(self):
        result = self.runner.invoke(
            app,
            ["config", "set", "--openai-api-key", "sk-test", "--default-model", "gpt-4o"],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertGreaterEqual(self.mock_save.call_count, 1)
        saved = self.mock_save.call_args_list[0][0][0]
        self.assertEqual(saved["openai_api_key"], "sk-test")
        self.assertEqual(saved["default_model"], "gpt-4o")

    def test_config_show(self):
        result = self.runner.invoke(app, ["config", "show"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("gpt-4o-mini", result.output)

    def test_config_clear(self):
        result = self.runner.invoke(app, ["config", "clear", "--openai"])
        self.assertEqual(result.exit_code, 0, result.output)
        saved = self.mock_save.call_args[0][0]
        self.assertIsNone(saved["openai_api_key"])


class TestCliSkillsInit(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.runner = CliRunner()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)

    def test_skills_init_creates_file(self):
        with patch("agent.skills.init.get_settings") as mock_settings:
            settings = mock_settings.return_value
            settings.resolve_workspace.return_value = self.workspace
            result = self.runner.invoke(
                app,
                ["skills", "init", "my-skill", "--description", "Test skill"],
            )
        self.assertEqual(result.exit_code, 0, result.output)
        skill_file = self.workspace / ".agent" / "skills" / "my-skill" / "SKILL.md"
        self.assertTrue(skill_file.is_file())
        text = skill_file.read_text(encoding="utf-8")
        self.assertIn("name: my-skill", text)
        self.assertIn("Test skill", text)

    def test_skills_init_rejects_duplicate(self):
        skill_dir = self.workspace / ".agent" / "skills" / "dup"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("---\nname: dup\ndescription: d\n---\n\nx\n", encoding="utf-8")
        with patch("agent.skills.init.get_settings") as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.workspace
            result = self.runner.invoke(app, ["skills", "init", "dup"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("already exists", result.output)


if __name__ == "__main__":
    unittest.main()
