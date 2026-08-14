import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.cli.tui.plugins_ui import format_plugin_row, install_plugin_source, toggle_plugin


class TestTuiPlugins(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_format_plugin_row(self) -> None:
        row = {"name": "sample", "enabled": True, "description": "Sample plugin"}
        text = format_plugin_row(row)
        self.assertIn("[on]", text)
        self.assertIn("sample", text)

    def test_install_requires_source(self) -> None:
        name, error = install_plugin_source("")
        self.assertIsNone(name)
        self.assertIn("Enter install source", error or "")

    @patch("agent.registry_factory.invalidate_registry_cache")
    @patch("agent.plugins.registry.apply_enabled_plugins")
    @patch("agent.cli.tui.plugins_ui.enable_plugin")
    def test_toggle_enable(self, mock_enable, _apply, _invalidate) -> None:
        error = toggle_plugin("sample", enabled=True)
        self.assertIsNone(error)
        mock_enable.assert_called_once_with("sample")


if __name__ == "__main__":
    unittest.main()
