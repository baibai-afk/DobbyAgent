import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import AgentEvent
from agent.trace.store import start_run_trace, tail_run_events, write_run_event


class TestTraceTail(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_tail_run_events_after_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace

                run_id = start_run_trace(session_id="s1", goal="g", model="m")
                for index in range(3):
                    write_run_event(
                        run_id,
                        AgentEvent(type="thought", content=f"step-{index}", metadata={"step": index}),
                    )

                batch1, after1 = tail_run_events(run_id, after_index=0)
                self.assertEqual(len(batch1), 3)
                self.assertEqual(after1, 3)
                self.assertEqual(batch1[0]["step_index"], 0)
                self.assertEqual(batch1[2]["step_index"], 2)

                batch2, after2 = tail_run_events(run_id, after_index=after1)
                self.assertEqual(batch2, [])
                self.assertEqual(after2, 3)

                write_run_event(
                    run_id,
                    AgentEvent(type="final", content="done", metadata={}),
                )
                batch3, after3 = tail_run_events(run_id, after_index=after1)
                self.assertEqual(len(batch3), 1)
                self.assertEqual(batch3[0]["type"], "final")
                self.assertEqual(after3, 4)


if __name__ == "__main__":
    unittest.main()
