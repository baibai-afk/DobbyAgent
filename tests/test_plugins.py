import json
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.plugins.registry import (
    apply_enabled_plugins,
    enable_plugin,
    extra_skill_dirs,
    fetch_catalog,
    install_plugin,
    list_plugins,
)
from agent.skills.loader import default_skill_dirs

class TestPlugins(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        from agent.plugins.registry import reset_plugin_state

        reset_plugin_state()

    def test_install_and_enable_adds_skill_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            plugin_dir = workspace / "my-plugin"
            plugin_dir.mkdir()
            (plugin_dir / "manifest.json").write_text(
                json.dumps({"name": "my-plugin", "description": "test", "skills_dir": "skills"}),
                encoding="utf-8",
            )
            skills = plugin_dir / "skills" / "demo-skill"
            skills.mkdir(parents=True)
            (skills / "SKILL.md").write_text("---\nname: demo-skill\ndescription: d\n---\nBody\n", encoding="utf-8")

            with patch("agent.plugins.registry.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.plugins_enabled = True
                name = install_plugin(plugin_dir)
                self.assertEqual(name, "my-plugin")
                enable_plugin(name)
                apply_enabled_plugins()
                dirs = default_skill_dirs()
                self.assertTrue(any("my-plugin" in str(d) for d in dirs))
                self.assertTrue(any("my-plugin" in str(d) for d in extra_skill_dirs()))
                plugins = list_plugins()
                self.assertTrue(any(p["name"] == "my-plugin" and p["enabled"] for p in plugins))

    def test_install_from_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            plugin_dir = workspace / "pack"
            plugin_dir.mkdir()
            (plugin_dir / "manifest.json").write_text(
                json.dumps({"name": "zip-pack", "description": "zip"}),
                encoding="utf-8",
            )
            skills = plugin_dir / "skills" / "demo-skill"
            skills.mkdir(parents=True)
            (skills / "SKILL.md").write_text("---\nname: demo-skill\ndescription: d\n---\n", encoding="utf-8")

            zip_path = workspace / "pack.zip"
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                for path in plugin_dir.rglob("*"):
                    if path.is_file():
                        zf.write(path, path.relative_to(plugin_dir).as_posix())
            zip_path.write_bytes(buf.getvalue())

            with patch("agent.plugins.registry.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                name = install_plugin(zip_path)
                self.assertEqual(name, "zip-pack")
                self.assertTrue((workspace / ".agent" / "plugins" / "zip-pack" / "manifest.json").is_file())

    def test_catalog_cache_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            plugins_dir = workspace / ".agent" / "plugins"
            plugins_dir.mkdir(parents=True)
            cached = {
                "fetched_at": __import__("time").time(),
                "url": "http://example/catalog.json",
                "sha256": "abc",
                "plugins": [{"name": "cached-pack", "url": "http://x/p.zip"}],
            }
            (plugins_dir / "catalog.cache.json").write_text(json.dumps(cached), encoding="utf-8")
            with patch("agent.plugins.registry.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.plugins_catalog_url = "http://example/catalog.json"
                mock_settings.return_value.plugins_catalog_ttl_sec = 3600
                items = fetch_catalog(force=False)
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["name"], "cached-pack")

    def test_checksum_mismatch(self) -> None:
        from agent.plugins.registry import _download_url

        with patch("agent.plugins.registry.urlopen") as mock_open:
            mock_open.return_value.__enter__.return_value.read.return_value = b"payload"
            with self.assertRaises(ValueError):
                _download_url("http://example/p.zip", expected_sha256="deadbeef")


if __name__ == "__main__":
    unittest.main()
