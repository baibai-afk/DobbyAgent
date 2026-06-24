import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.kb.store import remove_kb_document, upload_to_collection
from agent.rag.index import (
    delete_indexed_document,
    index_file,
    index_stats,
    list_documents,
    semantic_search,
    sync_index,
)


def _mock_settings(workspace: Path):
    settings = patch("agent.rag.index.get_settings").start()
    settings.return_value.resolve_workspace.return_value = workspace
    settings.return_value.rag_chunk_chars = 800
    settings.return_value.rag_embedding_model = "text-embedding-3-small"
    settings.return_value.kb_chunk_overlap = 100
    settings.return_value.kb_search_max_chars = 2000
    settings.return_value.kb_incremental_enabled = True
    settings.return_value.kb_enabled = True
    settings.return_value.kb_default_collection = "default"
    return settings


def _mock_embed():
    return patch(
        "agent.rag.index._embed_texts",
        side_effect=lambda texts: [[1.0 if "fox" in t.lower() else 0.1 for _ in range(64)] for t in texts],
    )


class TestKbSync(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def tearDown(self) -> None:
        patch.stopall()

    def test_incremental_reindex_on_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            doc = workspace / "notes.md"
            doc.write_text("The quick brown fox.", encoding="utf-8")
            _mock_settings(workspace)
            with _mock_embed():
                stats1 = sync_index()
                self.assertEqual(stats1["added"], 1)
                stats2 = sync_index()
                self.assertEqual(stats2["skipped"], 1)
                doc.write_text("The quick brown fox jumps higher.", encoding="utf-8")
                stats3 = sync_index()
                self.assertEqual(stats3["updated"], 1)

    def test_deleted_file_marked_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            doc = workspace / "gone.md"
            doc.write_text("temporary content for stale test", encoding="utf-8")
            _mock_settings(workspace)
            with _mock_embed():
                sync_index()
                doc.unlink()
                stats = sync_index()
                self.assertEqual(stats["stale"], 1)
                docs = list_documents()
                self.assertTrue(any(d["path"] == "gone.md" and d["stale"] for d in docs))

    def test_collection_upload_and_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            src = workspace / "ops.txt"
            src.write_text("operations manual fox content", encoding="utf-8")
            settings_patch = _mock_settings(workspace)
            settings_patch.stop()
            with patch("agent.kb.store.get_settings") as store_settings:
                store_settings.return_value.resolve_workspace.return_value = workspace
                store_settings.return_value.kb_default_collection = "default"
                with patch("agent.rag.index.get_settings") as idx_settings:
                    idx_settings.return_value.resolve_workspace.return_value = workspace
                    idx_settings.return_value.rag_chunk_chars = 800
                    idx_settings.return_value.kb_chunk_overlap = 100
                    idx_settings.return_value.kb_default_collection = "default"
                    with _mock_embed():
                        rel = upload_to_collection(src, collection="ops")
                        self.assertIn(".agent/kb/ops/", rel.replace("\\", "/"))
                        results = semantic_search("fox operations", collection="ops")
                        self.assertTrue(results)
                        self.assertEqual(results[0]["collection"], "ops")
                        empty = semantic_search("fox", collection="other")
                        self.assertEqual(empty, [])

    def test_chunk_overlap(self) -> None:
        from agent.rag.index import _chunk_text

        text = "a" * 1000
        chunks = _chunk_text(text, size=400, overlap=100)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(chunks[0].endswith("a"))

    def test_remove_document(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            src = workspace / "del.txt"
            src.write_text("delete me fox", encoding="utf-8")
            with patch("agent.kb.store.get_settings") as store_settings:
                store_settings.return_value.resolve_workspace.return_value = workspace
                store_settings.return_value.kb_default_collection = "default"
                with patch("agent.rag.index.get_settings") as idx_settings:
                    idx_settings.return_value.resolve_workspace.return_value = workspace
                    idx_settings.return_value.rag_chunk_chars = 800
                    idx_settings.return_value.kb_chunk_overlap = 100
                    with _mock_embed():
                        rel = upload_to_collection(src, collection="default")
                        remove_kb_document(rel)
                        self.assertFalse((workspace / rel).exists())
                        docs = list_documents()
                        self.assertFalse(any(d["path"] == rel for d in docs))


class TestKbAnswer(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_insufficient_evidence(self) -> None:
        from agent.tools.kb_tools import KbAnswerTool

        with patch("agent.tools.kb_tools.semantic_search", return_value=[{"score": 0.1, "path": "x", "chunk_index": 0, "collection": "default", "excerpt": "x"}]):
            with patch("agent.tools.kb_tools.get_settings") as mock_settings:
                mock_settings.return_value.kb_enabled = True
                mock_settings.return_value.kb_qna_min_score = 0.35
                result = KbAnswerTool().run(question="test")
                self.assertIn("证据不足", result.output)


if __name__ == "__main__":
    unittest.main()
