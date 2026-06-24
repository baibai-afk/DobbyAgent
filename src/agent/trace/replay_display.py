from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

_EVENT_STYLE = {
    "thought": "magenta",
    "tool_call": "cyan",
    "tool_result": "green",
    "final": "yellow",
    "error": "red",
    "plan": "blue",
    "reflect": "blue",
    "replan": "blue",
}


def render_replay_events(
    events: list[dict[str, Any]],
    *,
    console: Console | None = None,
    fmt: str = "text",
) -> None:
    out = console or Console()
    if fmt == "json":
        import json

        out.print_json(json.dumps(events, ensure_ascii=False, indent=2))
        return

    for event in events:
        etype = str(event.get("type", "event"))
        style = _EVENT_STYLE.get(etype, "dim")
        step_index = event.get("step_index", "?")
        step = event.get("step")
        step_label = f" step={step}" if step is not None else ""
        title = f"#{step_index} {etype}{step_label}"
        content = str(event.get("content", ""))[:500]
        meta = event.get("metadata") or {}
        tool = meta.get("tool") or meta.get("name")
        if tool:
            title += f" · {tool}"
        out.print(Panel(content or "(empty)", title=title, border_style=style))


def render_run_summary(meta: dict[str, Any], *, console: Console | None = None) -> None:
    out = console or Console()
    table = Table(show_header=False, box=None)
    table.add_row("Run ID", str(meta.get("run_id", "")))
    table.add_row("Status", str(meta.get("status", "")))
    table.add_row("Goal", str(meta.get("goal", ""))[:120])
    table.add_row("Model", str(meta.get("model", "")))
    out.print(Panel(table, title="Run", border_style="cyan"))
