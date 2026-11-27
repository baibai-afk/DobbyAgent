from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from agent.prompts import build_system_prompt


@patch("agent.prompts.get_settings")
@patch("agent.prompts.datetime")
def test_build_system_prompt_includes_current_time(
    mock_datetime: MagicMock, mock_settings: MagicMock
) -> None:
    mock_settings.return_value.schedule_timezone = "Asia/Shanghai"
    fixed = datetime(2026, 6, 20, 14, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
    mock_datetime.now.return_value = fixed

    prompt = build_system_prompt()

    assert "Current date/time: 2026-06-20 14:30" in prompt
    assert "Saturday" in prompt


@patch("agent.prompts.get_settings")
def test_build_system_prompt_clarify_before_plan(mock_settings: MagicMock) -> None:
    mock_settings.return_value.schedule_timezone = "UTC"
    mock_settings.return_value.output_format = ""
    mock_settings.return_value.output_format_strict = False
    mock_settings.return_value.multi_agent_enabled = False
    mock_settings.return_value.web_search_enabled = False
    mock_settings.return_value.browser_enabled = False
    mock_settings.return_value.kb_qna_enabled = False
    mock_settings.return_value.rag_enabled = False
    mock_settings.return_value.kb_enabled = False
    mock_settings.return_value.ingest_enabled = False
    mock_settings.return_value.cross_memory_enabled = False
    mock_settings.return_value.dag_planning_enabled = False
    mock_settings.return_value.math_tools_enabled = False
    mock_settings.return_value.sqlite_tools_enabled = False
    mock_settings.return_value.resolve_workspace.return_value = Path("/tmp/ws")

    prompt = build_system_prompt()

    assert "Clarify" in prompt
    assert "ask_user FIRST" in prompt
    assert "Workflow (follow in order):" in prompt
