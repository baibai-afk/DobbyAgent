import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.tools.media import AnalyzeImageTool, GenerateImageTool, TextToSpeechTool


class TestMediaTools(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)

    @patch("agent.tools.media.LLMClient")
    @patch("agent.tools.media.get_settings")
    def test_analyze_image(self, mock_settings, mock_client_cls):
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace
        mock_settings.return_value = settings

        image = self.workspace / "pic.png"
        image.write_bytes(b"fake-png")

        client = MagicMock()
        client.complete_vision.return_value = {"content": "A blue button"}
        mock_client_cls.return_value = client

        result = AnalyzeImageTool().run(path="pic.png", question="What is shown?")

        self.assertTrue(result.success)
        self.assertIn("blue button", result.output)

    @patch("agent.tools.media.LLMClient")
    @patch("agent.tools.media.get_settings")
    def test_generate_image(self, mock_settings, mock_client_cls):
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace
        mock_settings.return_value = settings

        client = MagicMock()
        client.generate_image.return_value = b"png-bytes"
        mock_client_cls.return_value = client

        result = GenerateImageTool().run(prompt="A sunset")

        self.assertTrue(result.success)
        self.assertIn("Image saved:", result.output)

    @patch("agent.tools.media.LLMClient")
    @patch("agent.tools.media.get_settings")
    def test_text_to_speech(self, mock_settings, mock_client_cls):
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace
        mock_settings.return_value = settings

        client = MagicMock()
        client.text_to_speech.return_value = b"mp3-bytes"
        mock_client_cls.return_value = client

        result = TextToSpeechTool().run(text="Hello world")

        self.assertTrue(result.success)
        self.assertIn("Audio saved:", result.output)


if __name__ == "__main__":
    unittest.main()
