import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.media import av as av_media
from agent.tools.av_tools import AnalyzeVideoTool, OcrImageTool, TranscribeAudioTool


class TestAvTools(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_ffmpeg_missing_message(self) -> None:
        with patch.object(av_media, "ffmpeg_available", return_value=False):
            with tempfile.TemporaryDirectory() as tmp:
                video = Path(tmp) / "clip.mp4"
                video.write_bytes(b"fake")
                with self.assertRaises(RuntimeError) as ctx:
                    av_media.extract_keyframes(video)
                self.assertIn("ffmpeg", str(ctx.exception).lower())

    @patch("agent.tools.av_tools.av_media.transcribe_audio", return_value="hello world")
    def test_transcribe_tool(self, _mock: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "voice.wav"
            audio.write_bytes(b"wav")
            with patch("agent.tools.av_tools.get_settings") as mock_settings:
                mock_settings.return_value.video_enabled = True
                mock_settings.return_value.resolve_workspace.return_value = Path(tmp)
                result = TranscribeAudioTool().run(path="voice.wav")
                self.assertTrue(result.success)
                self.assertIn("hello", result.output)

    @patch("agent.tools.av_tools.av_media.ocr_image", return_value="text on image")
    def test_ocr_tool(self, _mock: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "scan.png"
            image.write_bytes(b"png")
            with patch("agent.tools.av_tools.get_settings") as mock_settings:
                mock_settings.return_value.ocr_enabled = True
                mock_settings.return_value.resolve_workspace.return_value = Path(tmp)
                result = OcrImageTool().run(path="scan.png")
                self.assertTrue(result.success)
                self.assertEqual(result.output, "text on image")

    @patch("agent.tools.av_tools.av_media.analyze_video_frames", return_value="Frame 1: action")
    def test_analyze_video_tool(self, _mock: object) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "demo.mp4"
            video.write_bytes(b"mp4")
            with patch("agent.tools.av_tools.get_settings") as mock_settings:
                mock_settings.return_value.video_enabled = True
                mock_settings.return_value.resolve_workspace.return_value = Path(tmp)
                result = AnalyzeVideoTool().run(path="demo.mp4")
                self.assertTrue(result.success)
                self.assertIn("Frame 1", result.output)


if __name__ == "__main__":
    unittest.main()
