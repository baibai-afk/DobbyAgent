import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.skills.loader import discover_skills, load_skill_file
from agent.skills.registry import SkillRegistry
from agent.tools.skills import ListSkillsTool, LoadSkillTool, SaveSkillTool


class TestSkillLoader(unittest.TestCase):
    def test_load_frontmatter(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "deploy"
            skill_dir.mkdir()
            path = skill_dir / "SKILL.md"
            path.write_text(
                "---\nname: deploy\ndescription: Deploy app\n---\n\nStep 1: build\n",
                encoding="utf-8",
            )
            skill = load_skill_file(path)
            self.assertEqual(skill.name, "deploy")
            self.assertEqual(skill.description, "Deploy app")
            self.assertIn("Step 1", skill.body)

    def test_discover_unique_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("a", "b"):
                d = base / name
                d.mkdir()
                (d / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: d\n---\n\nbody\n",
                    encoding="utf-8",
                )
            skills = discover_skills([base])
            self.assertEqual(len(skills), 2)

    def test_duplicate_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for sub in ("one", "two"):
                d = base / sub
                d.mkdir()
                (d / "SKILL.md").write_text(
                    "---\nname: same\ndescription: d\n---\n\nbody\n",
                    encoding="utf-8",
                )
            with self.assertRaises(ValueError):
                discover_skills([base])


class TestSkillTools(unittest.TestCase):
    def setUp(self):
        reset_settings()

    def test_list_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "demo"
            skill_dir.mkdir()
            (skill_dir / "SKILL.md").write_text(
                "---\nname: demo\ndescription: Demo skill\n---\n\nDo the demo.\n",
                encoding="utf-8",
            )
            with patch("agent.tools.skills.get_skill_registry") as mock_reg:
                mock_reg.return_value = SkillRegistry(discover_skills([Path(tmp)]))
                list_tool = ListSkillsTool()
                result = list_tool.run()
                self.assertTrue(result.success)
                self.assertIn("demo", result.output)

                memory = TaskMemory()
                load_tool = LoadSkillTool()
                loaded = load_tool.run(name="demo", memory=memory)
                self.assertTrue(loaded.success)
                self.assertIn("demo", memory.loaded_skills)


if __name__ == "__main__":
    unittest.main()
