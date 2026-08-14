from __future__ import annotations

from rich.text import Text

from agent.memory import AgentEvent, TaskMemory
from agent.cli.tui.renderer import render_event, render_user_message
from agent.cli.tui.stats import SessionStats


def stats_from_memory(memory: TaskMemory) -> SessionStats:
    stats = SessionStats()
    for event in memory.events:
        if event.type != "usage":
            continue
        stats.add_usage(
            int(event.metadata.get("prompt_tokens", 0)),
            int(event.metadata.get("completion_tokens", 0)),
            float(event.metadata.get("cost", 0.0) or 0.0),
        )
    return stats


def interleave_turns(memory: TaskMemory, *, model: str) -> list[Text]:
    """Replay using stored user messages and event groups per turn."""
    lines: list[Text] = []
    user_messages = [m["content"] for m in memory.messages if m.get("role") == "user"]

    event_groups: list[list[AgentEvent]] = []
    current: list[AgentEvent] = []
    for event in memory.events:
        if event.type == "usage":
            continue
        current.append(event)
        if event.type in {"final", "error", "step_limit"}:
            event_groups.append(current)
            current = []
    if current:
        event_groups.append(current)

    for i, user_text in enumerate(user_messages):
        lines.append(render_user_message(user_text))
        if i < len(event_groups):
            for event in event_groups[i]:
                rendered = render_event(event, model=model)
                if rendered is not None:
                    lines.append(rendered)

    return lines
