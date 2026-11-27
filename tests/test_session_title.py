import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory, is_placeholder_title, title_from_user_text


class TestSessionTitle(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_placeholder_detection(self) -> None:
        self.assertTrue(is_placeholder_title(None))
        self.assertTrue(is_placeholder_title("New task"))
        self.assertTrue(is_placeholder_title("新建任务"))
        self.assertTrue(is_placeholder_title("新任务"))
        self.assertFalse(is_placeholder_title("修复登录 bug"))

    def test_updates_title_from_first_user_message(self) -> None:
        mem = TaskMemory(title="New task")
        mem.add_user_message("帮我写一个排序函数")
        self.assertEqual(mem.title, "帮我写一个排序函数")

    def test_updates_title_from_chinese_placeholder(self) -> None:
        mem = TaskMemory(title="新任务")
        mem.add_user_message("帮我写一个排序函数")
        self.assertEqual(mem.title, "帮我写一个排序函数")

    def test_does_not_overwrite_custom_title(self) -> None:
        mem = TaskMemory(title="已命名任务")
        mem.add_user_message("另一句话")
        self.assertEqual(mem.title, "已命名任务")

    def test_title_from_user_text_truncates(self) -> None:
        long = "一" * 50
        derived = title_from_user_text(long, max_len=40)
        self.assertIsNotNone(derived)
        assert derived is not None
        self.assertEqual(len(derived), 40)
        self.assertTrue(derived.endswith("…"))

    def test_list_sessions_backfills_placeholder_title(self) -> None:
        from agent import session_store

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("agent.session_store.get_settings") as mock_settings:
                settings = mock_settings.return_value
                settings.resolve_workspace.return_value = root
                settings.workspace_root = root

                mem = TaskMemory(session_id="abc123", title="New task")
                mem.add_user_message("整理项目 README")
                # Force title back to placeholder to simulate the old bug
                mem.title = "New task"
                session_store.save_session(mem, force=True)
                # Manually set DB title to New task while keeping messages
                with session_store._db() as conn:
                    conn.execute(
                        "UPDATE sessions SET title = ? WHERE id = ?",
                        ("New task", "abc123"),
                    )

                rows = session_store.list_sessions()
                match = next(r for r in rows if r["id"] == "abc123")
                self.assertEqual(match["title"], "整理项目 README")


if __name__ == "__main__":
    unittest.main()
