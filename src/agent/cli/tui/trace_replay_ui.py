from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ListItem, ListView, Static

from agent.trace.store import list_runs, load_run, replay_run


@dataclass
class TraceReplayResult:
    action: str = "closed"


def format_trace_step(events: list[dict[str, Any]], index: int) -> tuple[str, str]:
    if not events:
        return "Step 0/0", "No events recorded."
    index = max(0, min(index, len(events) - 1))
    event = events[index]
    header = f"Step {index + 1}/{len(events)}"
    etype = event.get("type", "event")
    step = event.get("metadata", {}).get("step")
    step_suffix = f" (agent step {step})" if step is not None else ""
    content = str(event.get("content", ""))
    body = f"[bold]{etype}[/]{step_suffix}\n\n{content}"
    return header, body


class TraceReplayScreen(ModalScreen[TraceReplayResult]):
    """Pick a trace run and replay events step-by-step."""

    DEFAULT_CSS = """
    TraceReplayScreen {
        align: center middle;
    }
    #trace-replay-panel {
        width: 90%;
        height: 85%;
        border: solid $accent;
        background: $panel;
        padding: 1 2;
    }
    #trace-run-list {
        height: 12;
        margin-bottom: 1;
    }
    #trace-step-header {
        margin-bottom: 1;
    }
    #trace-step-body {
        height: 1fr;
        border: solid $primary 30%;
        padding: 1;
        overflow-y: auto;
    }
    #trace-step-actions {
        height: auto;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("left", "prev_step", "Prev", show=False),
        Binding("h", "prev_step", show=False),
        Binding("right", "next_step", "Next", show=False),
        Binding("l", "next_step", show=False),
        Binding("home", "first_step", show=False),
        Binding("end", "last_step", show=False),
        Binding("escape", "back_or_close", "Back", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._phase = "pick"
        self._events: list[dict[str, Any]] = []
        self._step_index = 0
        self._run_meta: dict[str, Any] | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="trace-replay-panel"):
            yield Static("[bold]Trace Replay[/bold] — select a run (TRACE_ENABLED=true)", id="trace-title")
            yield ListView(id="trace-run-list")
            yield Static("", id="trace-step-header", markup=True)
            yield Static("", id="trace-step-body", markup=True)
            with Vertical(id="trace-step-actions"):
                yield Button("Close", id="trace-close", variant="primary")

    def on_mount(self) -> None:
        self._show_pick_phase()
        runs = list_runs(limit=30)
        view = self.query_one("#trace-run-list", ListView)
        if not runs:
            view.mount(ListItem(Label("No runs recorded")))
            return
        for run in runs:
            label = f"{run.get('status', '?')} · {(run.get('goal') or '')[:50]} · {run.get('run_id')}"
            item = ListItem(Label(label))
            item.run_id = str(run.get("run_id"))
            view.mount(item)

    def _show_pick_phase(self) -> None:
        self._phase = "pick"
        self.query_one("#trace-run-list").display = True
        self.query_one("#trace-step-header").display = False
        self.query_one("#trace-step-body").display = False
        self.query_one("#trace-title").update(
            "[bold]Trace Replay[/bold] — select a run (TRACE_ENABLED=true)"
        )

    def _show_step_phase(self) -> None:
        self._phase = "step"
        self.query_one("#trace-run-list").display = False
        self.query_one("#trace-step-header").display = True
        self.query_one("#trace-step-body").display = True
        goal = (self._run_meta or {}).get("goal", "")
        run_id = (self._run_meta or {}).get("run_id", "")
        self.query_one("#trace-title").update(
            f"[bold]Trace Replay[/bold] — {run_id} — {goal[:60]}\n"
            "[dim]←/→ step · home/end · esc back[/dim]"
        )
        self._render_step()

    def _render_step(self) -> None:
        header, body = format_trace_step(self._events, self._step_index)
        self._step_index = max(0, min(self._step_index, max(len(self._events) - 1, 0)))
        header, body = format_trace_step(self._events, self._step_index)
        self.query_one("#trace-step-header", Static).update(f"[cyan]{header}[/]")
        self.query_one("#trace-step-body", Static).update(body)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if self._phase != "pick":
            return
        item = event.item
        run_id = getattr(item, "run_id", None)
        if not run_id:
            return
        meta = load_run(run_id)
        if meta is None:
            return
        self._run_meta = meta
        self._events = replay_run(str(meta["run_id"]))
        self._step_index = 0
        self._show_step_phase()

    def action_prev_step(self) -> None:
        if self._phase != "step" or not self._events:
            return
        self._step_index = max(0, self._step_index - 1)
        self._render_step()

    def action_next_step(self) -> None:
        if self._phase != "step" or not self._events:
            return
        self._step_index = min(len(self._events) - 1, self._step_index + 1)
        self._render_step()

    def action_first_step(self) -> None:
        if self._phase != "step" or not self._events:
            return
        self._step_index = 0
        self._render_step()

    def action_last_step(self) -> None:
        if self._phase != "step" or not self._events:
            return
        self._step_index = len(self._events) - 1
        self._render_step()

    def action_back_or_close(self) -> None:
        if self._phase == "step":
            self._show_pick_phase()
            return
        self.dismiss(TraceReplayResult())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "trace-close":
            self.dismiss(TraceReplayResult())
