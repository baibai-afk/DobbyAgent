import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.rag.index import ensure_rag_index, index_stats, index_workspace, semantic_search


class TestRagIndex(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_index_and_search(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "notes.md").write_text(
                "The quick brown fox jumps over the lazy dog.",
                encoding="utf-8",
            )
            (workspace / "code.py").write_text(
                "def greet():\n    return 'hello world'\n",
                encoding="utf-8",
            )

            with patch("agent.rag.index.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.rag_chunk_chars = 800
                mock_settings.return_value.rag_embedding_model = "text-embedding-3-small"
                mock_settings.return_value.kb_chunk_overlap = 100
                mock_settings.return_value.kb_incremental_enabled = False
                mock_settings.return_value.kb_enabled = False

                with patch("agent.rag.index._embed_texts") as mock_embed:
                    mock_embed.side_effect = lambda texts: [
                        [1.0 if "hello" in t.lower() else 0.1 for _ in range(64)] for t in texts
                    ]

                    stats = index_workspace()
                    self.assertGreaterEqual(stats["files"], 2)
                    self.assertGreaterEqual(stats["chunks"], 2)
                    self.assertGreaterEqual(index_stats()["chunks"], 2)

                    results = semantic_search("hello world function", top_k=3)
                    self.assertTrue(results)
                    paths = {item["path"] for item in results}
                    self.assertIn("code.py", paths)

    def test_ensure_rag_index_builds_when_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "readme.md").write_text("workspace documentation", encoding="utf-8")

            with patch("agent.rag.index.get_settings") as mock_settings:
                settings = mock_settings.return_value
                settings.resolve_workspace.return_value = workspace
                settings.rag_enabled = True
                settings.rag_auto_index = True
                settings.rag_chunk_chars = 800
                settings.rag_embedding_model = "text-embedding-3-small"
                settings.kb_chunk_overlap = 100
                settings.kb_incremental_enabled = False
                settings.kb_enabled = False

                with patch("agent.rag.index._embed_texts") as mock_embed:
                    mock_embed.side_effect = lambda texts: [[1.0] * 64 for _ in texts]
                    stats = ensure_rag_index()
                    self.assertIsNotNone(stats)
                    assert stats is not None
                    self.assertGreaterEqual(stats.get("added", 0), 1)
                    self.assertGreaterEqual(index_stats()["documents"], 1)


if __name__ == "__main__":
    unittest.main()
