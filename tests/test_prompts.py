from __future__ import annotations

from datetime import datetime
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
