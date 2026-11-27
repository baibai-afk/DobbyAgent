"""JSONL run-log mirror: diagnostics without digging through SQLite."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from agent.run_log import record_event, read_log, summarize


def _event(kind: str, content: str = "", **metadata) -> SimpleNamespace:
    return SimpleNamespace(type=kind, content=content, metadata=metadata)


def _mem(session_id: str) -> SimpleNamespace:
    return SimpleNamespace(session_id=session_id, events=[], messages=[])


def test_mirror_writes_jsonl(tmp_path: Path) -> None:
    record_event("s1", _event("usage", "", llm_ms=1500, total_tokens=900), workspace=tmp_path)
    record_event("s1", _event("tool_result", "out", tool="run_command", success=True, duration_ms=250), workspace=tmp_path)
    record_event("s1", _event("thought", "internal musing"), workspace=tmp_path)  # filtered
    record_event("s1", _event("status", "hb", transient=True), workspace=tmp_path)  # filtered

    events = read_log("s1", workspace=tmp_path)
    assert len(events) == 2
    assert events[0]["type"] == "usage" and events[0]["metadata"]["llm_ms"] == 1500
    assert events[1]["metadata"]["duration_ms"] == 250
    raw = (tmp_path / ".agent" / "logs" / "s1.jsonl").read_text(encoding="utf-8")
    assert all(json.loads(line) for line in raw.splitlines())


def test_record_failure_never_raises(tmp_path: Path) -> None:
    # read-only dir: the write fails silently
    locked = tmp_path / ".agent"
    locked.mkdir()
    (locked / "logs").write_text("not a dir", encoding="utf-8")
    record_event("s2", _event("usage"), workspace=locked)  # must not raise


def test_summarize_aggregates_run(tmp_path: Path) -> None:
    record_event("s3", _event("usage", "", llm_ms=3000, total_tokens=1200), workspace=tmp_path)
    record_event("s3", _event("tool_result", "", tool="read_file", success=True, duration_ms=50), workspace=tmp_path)
    record_event("s3", _event("tool_result", "", tool="run_command", success=False, duration_ms=8000), workspace=tmp_path)
    record_event("s3", _event("status", "", phase="retry"), workspace=tmp_path)
    record_event("s3", _event("error", "boom"), workspace=tmp_path)

    stats = summarize("s3", workspace=tmp_path)
    assert stats["llm_ms"] == 3000
    assert stats["total_tokens"] == 1200
    assert stats["errors"] == 1
    assert stats["retries"] == 1
    assert stats["tools"]["run_command"]["failed"] == 1
    assert stats["slowest_tools"][0]["tool"] == "run_command"
