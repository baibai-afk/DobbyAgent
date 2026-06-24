import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.memory_system import meta as meta_store
from agent.memory_system.export import export_memory_pack, import_memory_pack, verify_memory_pack
from agent.memory_system.orchestrator import MemoryOrchestrator, build_tiered_recall_text
from agent.memory_system.proposals import create_proposal, get_proposal, list_proposals, update_proposal_status
from agent.memory_system.session_ops import record_session_op, search_session_ops
from agent.memory_system.tiers import RecallRequest
from agent.memory_system.vector.factory import get_vector_store, reset_vector_store_cache
from agent.memory_system.vector.sqlite_store import SqliteVectorStore


class TestMemorySystem(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        reset_vector_store_cache()

    def test_sqlite_vector_store_stats(self) -> None:
        store = SqliteVectorStore()
        stats = store.stats()
        self.assertIn("chunks", stats)
        self.assertIn("documents", stats)

    def test_session_ops_isolated_by_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.memory_system.session_ops.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                record_session_op(
                    session_id="sess-a",
                    step=1,
                    tool_name="read_file",
                    arguments={"path": "a.txt"},
                    result_excerpt="content a",
                    success=True,
                )
                record_session_op(
                    session_id="sess-b",
                    step=1,
                    tool_name="read_file",
                    arguments={"path": "b.txt"},
                    result_excerpt="content b",
                    success=True,
                )
                hits_a = search_session_ops("content", session_id="sess-a", top_k=5)
                hits_b = search_session_ops("content", session_id="sess-b", top_k=5)
                self.assertEqual(len(hits_a), 1)
                self.assertEqual(len(hits_b), 1)
                self.assertIn("content a", hits_a[0]["result_excerpt"])
                self.assertIn("content b", hits_b[0]["result_excerpt"])

    def test_decay_pinning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.memory_system.meta.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.memory_decay_half_life_days = 30.0
                ref = "rag:test.md:0"
                meta_store.upsert_record(
                    embedding_ref=ref,
                    tier="longterm",
                    source="rag",
                    content="test content",
                )
                meta_store.pin_record(ref, pinned=True)
                record = meta_store.get_record_by_ref(ref)
                self.assertTrue(record)
                self.assertEqual(record["pinned"], 1)
                factor = meta_store.decay_factor(
                    record["last_accessed"],
                    half_life_days=30.0,
                    pinned=True,
                )
                self.assertEqual(factor, 1.0)

    def test_tiered_recall_l1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.memory_system.orchestrator.get_settings") as mock_settings, patch(
                "agent.memory_system.session_ops.get_settings"
            ) as mock_session_settings:
                mock_settings.return_value.memory_tiered_recall_enabled = True
                mock_settings.return_value.memory_auto_recall = False
                mock_settings.return_value.rag_auto_recall = False
                mock_settings.return_value.lessons_auto_recall = False
                mock_settings.return_value.cross_memory_enabled = False
                mock_settings.return_value.rag_enabled = False
                mock_settings.return_value.lessons_enabled = False
                mock_settings.return_value.memory_recall_max_chars = 800
                mock_settings.return_value.memory_l1_top_k = 6
                mock_settings.return_value.memory_l2_top_k = 8
                mock_settings.return_value.memory_link_expand_k = 0
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_session_settings.return_value.resolve_workspace.return_value = workspace

                record_session_op(
                    session_id="s1",
                    step=2,
                    tool_name="write_file",
                    arguments={"path": "x.py"},
                    result_excerpt="saved python module",
                    success=True,
                )
                mem = TaskMemory(session_id="s1")
                text = build_tiered_recall_text(goal="python module", memory=mem)
                self.assertIn("Recalled session operations", text)
                self.assertIn("write_file", text)

    def test_proposals_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.memory_system.proposals.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                pid = create_proposal(
                    title="Optimize tests",
                    rationale="Run fewer redundant checks",
                    steps=["Audit tests", "Remove duplicates"],
                    confidence=0.7,
                )
                proposal = get_proposal(pid)
                self.assertIsNotNone(proposal)
                self.assertEqual(proposal["status"], "draft")
                update_proposal_status(pid, "accepted")
                accepted = get_proposal(pid)
                self.assertEqual(accepted["status"], "accepted")
                rows = list_proposals(status="accepted")
                self.assertTrue(any(r["id"] == pid for r in rows))

    def test_export_import_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            pack = workspace / "backup.agentmem.zip"
            with patch("agent.memory_system.export.get_settings") as mock_settings, patch(
                "agent.memory_system.meta.get_settings"
            ) as mock_meta, patch(
                "agent.memory_system.session_ops.get_settings"
            ) as mock_session, patch(
                "agent.session_store.get_settings"
            ) as mock_sess_db, patch(
                "agent.cross_memory.get_settings"
            ) as mock_cross, patch(
                "agent.reasoning.lessons.get_settings"
            ) as mock_lessons, patch(
                "agent.rag.index.get_settings"
            ) as mock_rag:
                for mock in (
                    mock_settings,
                    mock_meta,
                    mock_session,
                    mock_sess_db,
                    mock_cross,
                    mock_lessons,
                    mock_rag,
                ):
                    mock.return_value.resolve_workspace.return_value = workspace
                    mock.return_value.memory_vector_backend = "sqlite"
                    mock.return_value.memory_tiered_recall_enabled = True
                    mock.return_value.memory_l1_top_k = 6
                    mock.return_value.memory_l2_top_k = 8
                    mock.return_value.memory_decay_half_life_days = 30.0
                    mock.return_value.memory_link_expand_k = 5
                    mock.return_value.cross_memory_enabled = False
                    mock.return_value.rag_enabled = False
                    mock.return_value.lessons_enabled = False

                agent_dir = workspace / ".agent"
                agent_dir.mkdir(parents=True)
                (agent_dir / "MEMORY.md").write_text("# User\n\nTest\n", encoding="utf-8")
                meta_store.upsert_record(
                    embedding_ref="rag:notes.md:0",
                    tier="longterm",
                    source="rag",
                    content="note content",
                )

                export_memory_pack(pack)
                self.assertTrue(pack.is_file())

                verify = verify_memory_pack(pack)
                self.assertTrue(verify["valid"])

                import_workspace = workspace / "imported"
                import_workspace.mkdir()
                with patch("agent.memory_system.export.get_settings") as imp_settings:
                    imp_settings.return_value.resolve_workspace.return_value = import_workspace
                    imp_settings.return_value.memory_vector_backend = "sqlite"
                    result = import_memory_pack(pack, merge=True)
                    self.assertGreater(result["imported_files"], 0)
                    self.assertTrue((import_workspace / ".agent" / "MEMORY.md").is_file())

    def test_vector_store_factory_fallback(self) -> None:
        with patch("agent.memory_system.vector.factory.get_settings") as mock_settings:
            mock_settings.return_value.memory_vector_backend = "unknown_backend"
            store = get_vector_store(force_refresh=True)
            self.assertEqual(store.name, "sqlite")

    def test_optional_backend_registration(self) -> None:
        from agent.memory_system.vector.factory import _BACKEND_FACTORIES, register_backend

        class DummyStore:
            name = "dummy"

            def search(self, *args, **kwargs):
                return []

            def stats(self):
                return {"chunks": 0, "documents": 0}

            def export_snapshot(self, dest_dir):
                return []

            def import_snapshot(self, src_dir, *, merge=True):
                return {"imported": 0}

        register_backend("dummy", DummyStore)
        self.assertIn("dummy", _BACKEND_FACTORIES)

    def test_memory_links_expand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.memory_system.meta.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                id_a = meta_store.upsert_record(
                    embedding_ref="rag:a:0",
                    tier="longterm",
                    source="rag",
                    content="alpha",
                )
                id_b = meta_store.upsert_record(
                    embedding_ref="rag:b:0",
                    tier="longterm",
                    source="rag",
                    content="beta",
                )
                meta_store.add_link(id_a, id_b, link_type="similar", score=0.9)
                expanded = meta_store.expand_linked([id_a], max_expand=3)
                self.assertEqual(len(expanded), 1)
                self.assertEqual(expanded[0]["id"], id_b)


class TestIdleWorker(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.memory_system.idle_worker.create_proposal")
    @patch("agent.memory_system.idle_worker.list_proposals", return_value=[])
    @patch("agent.memory_system.idle_worker.list_runs", return_value=[{"run_id": "r1", "status": "failed", "goal": "fix bug"}])
    @patch("agent.memory_system.idle_worker.read_lessons", return_value="- avoid duplicate work")
    @patch("agent.llm.LLMClient.complete")
    def test_idle_inference_creates_proposal(
        self,
        mock_complete: object,
        _lessons: object,
        _runs: object,
        _list: object,
        mock_create: object,
    ) -> None:
        mock_complete.return_value = {
            "content": json.dumps(
                {
                    "title": "Cache test results",
                    "rationale": "Speed up CI",
                    "steps": ["Add cache", "Verify"],
                    "confidence": 0.8,
                }
            )
        }
        mock_create.return_value = "p1"
        with patch("agent.memory_system.idle_worker.get_settings") as mock_settings:
            mock_settings.return_value.idle_inference_enabled = True
            mock_settings.return_value.idle_inference_after_sec = 0
            mock_settings.return_value.idle_inference_model = ""
            mock_settings.return_value.routing_fast_model = "gpt-4o-mini"
            from agent.memory_system.idle_worker import maybe_run_idle_inference, touch_activity

            touch_activity()
            result = maybe_run_idle_inference(force=True)
            self.assertIsNotNone(result)
            assert result is not None
            self.assertEqual(result.get("proposals_created"), 1)
