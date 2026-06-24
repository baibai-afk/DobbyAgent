import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.trace.store import (
    finalize_run,
    infer_status,
    list_runs,
    load_run,
    load_run_events,
    replay_run,
    start_run_trace,
    write_run_event,
)


class TestTraceStore(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_run_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace

                run_id = start_run_trace(session_id="s1", goal="test goal", model="gpt-4o-mini")
                write_run_event(
                    run_id,
                    AgentEvent(type="thought", content="thinking", metadata={"step": 1}),
                )
                write_run_event(
                    run_id,
                    AgentEvent(type="thought_delta", content="stream", metadata={"step": 1}),
                )

                mem = TaskMemory(session_id="s1")
                mem.record_event(AgentEvent(type="final", content="done", metadata={}))
                finalize_run(run_id, mem, status=infer_status(mem))

                runs = list_runs()
                self.assertEqual(len(runs), 1)
                self.assertEqual(runs[0]["status"], "completed")

                meta = load_run(run_id[:6])
                assert meta is not None
                events = load_run_events(run_id)
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["type"], "thought")

                filtered = replay_run(run_id, step=1)
                self.assertEqual(len(filtered), 1)
                self.assertIn("step_index", filtered[0])

                all_events = replay_run(run_id)
                self.assertEqual(all_events[0]["step_index"], 0)

                snapshot = json.loads(
                    (workspace / ".agent" / "runs" / run_id / "messages.snapshot.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(snapshot["event_count"], 1)


if __name__ == "__main__":
    unittest.main()
