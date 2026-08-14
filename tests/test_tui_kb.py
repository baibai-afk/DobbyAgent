import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.cli.tui.kb_ui import format_doc_row, parse_kb_paths, upload_from_paths


class TestKbUi(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_format_doc_row(self) -> None:
        row = format_doc_row({"path": ".agent/kb/ops/a.pdf", "collection": "ops", "stale": 0})
        self.assertIn("ops", row)
        self.assertIn("a.pdf", row)
        stale = format_doc_row({"path": "gone.md", "collection": "workspace", "stale": 1})
        self.assertIn("[stale]", stale)

    def test_parse_kb_paths(self) -> None:
        paths = parse_kb_paths('"a.pdf" b.docx')
        self.assertEqual(paths, ["a.pdf", "b.docx"])

    def test_upload_from_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            src = workspace / "doc.txt"
            src.write_text("kb upload test fox", encoding="utf-8")
            with patch("agent.cli.tui.kb_ui.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.kb_default_collection = "default"
                with patch("agent.kb.store.get_settings", mock_settings):
                    with patch("agent.rag.index.get_settings") as idx_settings:
                        idx_settings.return_value.resolve_workspace.return_value = workspace
                        idx_settings.return_value.rag_chunk_chars = 800
                        idx_settings.return_value.kb_chunk_overlap = 100
                        with patch(
                            "agent.rag.index._embed_texts",
                            side_effect=lambda texts: [[0.5] * 64 for _ in texts],
                        ):
                            count, error = upload_from_paths([str(src)], "test")
            self.assertIsNone(error)
            self.assertEqual(count, 1)
            self.assertTrue((workspace / ".agent" / "kb" / "test" / "doc.txt").exists())


if __name__ == "__main__":
    unittest.main()
