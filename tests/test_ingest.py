import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.ingest.attach import attach_files, format_attachments_summary
from agent.ingest.inbox import copy_to_inbox, infer_kind
from agent.memory import TaskMemory


class TestIngest(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_infer_kind(self) -> None:
        self.assertEqual(infer_kind(Path("a.png")), "image")
        self.assertEqual(infer_kind(Path("b.mp3")), "audio")
        self.assertEqual(infer_kind(Path("c.mp4")), "video")
        self.assertEqual(infer_kind(Path("d.pdf")), "document")

    def test_copy_to_inbox_and_attach(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            source = workspace / "note.txt"
            source.write_text("hello inbox", encoding="utf-8")

            with patch("agent.ingest.inbox.get_settings") as mock_settings:
                mock_settings.return_value.ingest_enabled = True
                mock_settings.return_value.ingest_max_file_mb = 25
                mock_settings.return_value.resolve_workspace.return_value = workspace

                attachment = copy_to_inbox(source, session_id="s1")
                self.assertTrue(attachment.path.startswith(".agent/inbox/s1/"))
                self.assertEqual(attachment.kind, "document")

                memory = TaskMemory(session_id="s1")
                attached = attach_files(memory, [str(source)])
                self.assertEqual(len(attached), 1)
                self.assertEqual(len(memory.attachments), 1)
                summary = format_attachments_summary(memory)
                self.assertIn("Attached files:", summary)
                self.assertIn(".agent/inbox/s1/", summary)

    def test_copy_rejects_large_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            source = workspace / "big.bin"
            source.write_bytes(b"x" * 2048)

            with patch("agent.ingest.inbox.get_settings") as mock_settings:
                mock_settings.return_value.ingest_enabled = True
                mock_settings.return_value.ingest_max_file_mb = 0
                mock_settings.return_value.resolve_workspace.return_value = workspace

                with self.assertRaises(ValueError):
                    copy_to_inbox(source)


if __name__ == "__main__":
    unittest.main()
