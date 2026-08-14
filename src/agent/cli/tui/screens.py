from __future__ import annotations

import time
from dataclasses import dataclass
from typing import ClassVar

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, OptionList, Static
from textual.widgets.option_list import Option

from agent.session_store import delete_session, list_sessions

NEW_CONVERSATION = "__new__"


def _format_session_row(session: dict) -> str:
    title = session.get("title") or "Untitled"
    sid = str(session.get("id", ""))[:8]
    updated = float(session.get("updated_at", 0))
    age = _relative_time(updated)
    return f"{title}  [{sid}]  {age}"


def _relative_time(timestamp: float) -> str:
    if timestamp <= 0:
        return ""
    delta = max(0, int(time.time() - timestamp))
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


class ModelSelectScreen(ModalScreen[str | None]):
    CSS = """
    ModelSelectScreen {
        align: center middle;
    }
    #model-modal {
        width: 70;
        max-width: 90%;
        height: auto;
        max-height: 80%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #model-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #model-list {
        height: auto;
        max-height: 20;
        background: #000000;
        border: none;
    }
    #model-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(None)", "Cancel", show=False),
    ]

    def __init__(self, models: list[str], current: str) -> None:
        super().__init__()
        self.models = models
        self.current = current

    def compose(self) -> ComposeResult:
        with Vertical(id="model-modal"):
            yield Label("Select model", id="model-modal-title")
            options = OptionList(id="model-list")
            for model in self.models:
                label = f"● {model}" if model == self.current else f"  {model}"
                options.add_option(Option(label, model))
            yield options
            yield Static("enter select   esc cancel", id="model-modal-hint")

    def on_mount(self) -> None:
        option_list = self.query_one("#model-list", OptionList)
        try:
            idx = self.models.index(self.current)
            option_list.highlighted = idx
        except ValueError:
            option_list.highlighted = 0
        option_list.focus()

    @on(OptionList.OptionSelected, "#model-list")
    def on_model_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id is not None:
            self.dismiss(str(event.option_id))


class WorkspaceSelectScreen(ModalScreen[str | None]):
    CSS = """
    WorkspaceSelectScreen {
        align: center middle;
    }
    #workspace-modal {
        width: 80;
        max-width: 95%;
        height: auto;
        max-height: 85%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #workspace-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #workspace-current {
        color: #888888;
        margin-bottom: 1;
    }
    #workspace-list {
        height: auto;
        max-height: 12;
        background: #000000;
        border: none;
        margin-bottom: 1;
    }
    #workspace-path {
        margin-bottom: 1;
    }
    #workspace-modal-actions {
        height: auto;
    }
    #workspace-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(None)", "Cancel", show=False),
    ]

    def __init__(self, current: str, recents: list[str]) -> None:
        super().__init__()
        self.current = current
        self.recents = recents

    def compose(self) -> ComposeResult:
        with Vertical(id="workspace-modal"):
            yield Label("Select workspace", id="workspace-modal-title")
            yield Static(f"Current: {self.current}", id="workspace-current")
            options = OptionList(id="workspace-list")
            if self.recents:
                for path in self.recents:
                    label = f"● {path}" if path == self.current else f"  {path}"
                    options.add_option(Option(label, path))
            else:
                options.add_option(Option("(no recent workspaces)", None))
            yield options
            yield Input(placeholder="Or type a folder path…", id="workspace-path")
            with Horizontal(id="workspace-modal-actions"):
                yield Button("Apply path", id="btn-workspace-apply", variant="primary")
                yield Button("Cancel", id="btn-workspace-cancel")
            yield Static("enter select recent   apply path button   esc cancel", id="workspace-modal-hint")

    def on_mount(self) -> None:
        if self.recents:
            self.query_one("#workspace-list", OptionList).focus()
        else:
            self.query_one("#workspace-path", Input).focus()

    @on(OptionList.OptionSelected, "#workspace-list")
    def on_workspace_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id:
            self.dismiss(str(event.option_id))

    @on(Button.Pressed, "#btn-workspace-apply")
    def on_apply_path(self) -> None:
        path = self.query_one("#workspace-path", Input).value.strip()
        if path:
            self.dismiss(path)

    @on(Button.Pressed, "#btn-workspace-cancel")
    def on_cancel(self) -> None:
        self.dismiss(None)


class PromptProfileSelectScreen(ModalScreen[str | None]):
    CSS = """
    PromptProfileSelectScreen {
        align: center middle;
    }
    #profile-modal {
        width: 72;
        max-width: 90%;
        height: auto;
        max-height: 80%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #profile-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #profile-list {
        height: auto;
        max-height: 20;
        background: #000000;
        border: none;
    }
    #profile-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(None)", "Cancel", show=False),
    ]

    def __init__(self, profiles: list[dict[str, str]], current: str | None) -> None:
        super().__init__()
        self.profiles = profiles
        self.current = current or "default"

    def compose(self) -> ComposeResult:
        with Vertical(id="profile-modal"):
            yield Label("Select prompt profile", id="profile-modal-title")
            options = OptionList(id="profile-list")
            default_label = "● default" if self.current == "default" else "  default"
            options.add_option(Option(default_label, "default"))
            for profile in self.profiles:
                name = profile["name"]
                desc = profile.get("description", "")
                marker = "●" if name == self.current else " "
                label = f"{marker} {name}"
                if desc:
                    label += f" — {desc[:40]}"
                options.add_option(Option(label, name))
            yield options
            hint = "enter select   esc cancel"
            if not self.profiles:
                hint = "No profiles installed — run: agent prompts init\n" + hint
            yield Static(hint, id="profile-modal-hint")

    def on_mount(self) -> None:
        option_list = self.query_one("#profile-list", OptionList)
        names = ["default"] + [p["name"] for p in self.profiles]
        try:
            idx = names.index(self.current)
            option_list.highlighted = idx
        except ValueError:
            option_list.highlighted = 0
        option_list.focus()

    @on(OptionList.OptionSelected, "#profile-list")
    def on_profile_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id is not None:
            selected = str(event.option_id)
            self.dismiss(None if selected == "default" else selected)


class DeleteConfirmScreen(ModalScreen[bool]):
    CSS = """
    DeleteConfirmScreen {
        align: center middle;
    }
    #delete-modal {
        width: 60;
        max-width: 90%;
        height: auto;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #delete-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #delete-modal-actions {
        height: auto;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(False)", "Cancel", show=False),
        Binding("y", "confirm_delete", "Delete", show=False),
        Binding("n", "dismiss(False)", "Cancel", show=False),
    ]

    def __init__(self, title: str) -> None:
        super().__init__()
        self.title = title

    def compose(self) -> ComposeResult:
        with Vertical(id="delete-modal"):
            yield Label(f'Delete "{self.title}"?', id="delete-modal-title")
            with Horizontal(id="delete-modal-actions"):
                yield Button("Delete", id="btn-delete-confirm", variant="error")
                yield Button("Cancel", id="btn-delete-cancel")
            yield Static("y delete   n cancel   esc cancel", id="delete-modal-hint")

    def action_confirm_delete(self) -> None:
        self.dismiss(True)

    @on(Button.Pressed, "#btn-delete-confirm")
    def on_confirm(self) -> None:
        self.dismiss(True)

    @on(Button.Pressed, "#btn-delete-cancel")
    def on_cancel(self) -> None:
        self.dismiss(False)


class ConversationPickerScreen(ModalScreen[str | None]):
    CSS = """
    ConversationPickerScreen {
        align: center middle;
    }
    #conv-modal {
        width: 80;
        max-width: 95%;
        height: auto;
        max-height: 28;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #conv-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
        height: 1;
    }
    #conv-list {
        height: auto;
        min-height: 3;
        max-height: 20;
        overflow-y: auto;
        background: #000000;
        border: none;
    }
    #conv-modal-hint {
        height: 1;
        width: 100%;
        color: #aaaaaa;
        margin-top: 1;
        text-style: bold;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(None)", "Cancel"),
        Binding("enter", "open_selected", "Open", show=False),
        Binding("n", "new_chat", "New chat"),
        Binding("d", "delete_selected", "Delete"),
    ]

    def __init__(self, current_session_id: str | None = None) -> None:
        super().__init__()
        self.current_session_id = current_session_id
        self._sessions: list[dict] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="conv-modal"):
            yield Label("Conversations", id="conv-modal-title")
            yield OptionList(id="conv-list")
            yield Static(
                "Enter open  ·  n new  ·  d delete  ·  Esc cancel",
                id="conv-modal-hint",
            )

    def on_mount(self) -> None:
        self._reload_sessions()
        self.query_one("#conv-list", OptionList).focus()

    def _reload_sessions(self) -> None:
        self._sessions = list_sessions()
        option_list = self.query_one("#conv-list", OptionList)
        option_list.clear_options()
        if not self._sessions:
            option_list.add_option(Option("No saved conversations", None))
            return
        highlight = 0
        for i, session in enumerate(self._sessions):
            sid = str(session["id"])
            option_list.add_option(Option(_format_session_row(session), sid))
            if sid == self.current_session_id:
                highlight = i
        option_list.highlighted = highlight

    def action_new_chat(self) -> None:
        self.dismiss(NEW_CONVERSATION)

    def action_open_selected(self) -> None:
        option_list = self.query_one("#conv-list", OptionList)
        if not self._sessions or option_list.highlighted is None:
            return
        idx = option_list.highlighted
        if idx < 0 or idx >= len(self._sessions):
            return
        session_id = str(self._sessions[idx]["id"])
        self.dismiss(session_id)

    def action_delete_selected(self) -> None:
        option_list = self.query_one("#conv-list", OptionList)
        if not self._sessions or option_list.highlighted is None:
            return
        idx = option_list.highlighted
        if idx < 0 or idx >= len(self._sessions):
            return
        session = self._sessions[idx]
        session_id = str(session["id"])
        title = str(session.get("title") or "Untitled")

        def on_confirm(confirmed: bool | None) -> None:
            if not confirmed:
                return
            delete_session(session_id)
            if session_id == self.current_session_id:
                self.current_session_id = None
            self.notify("Conversation deleted")
            self._reload_sessions()

        self.app.push_screen(DeleteConfirmScreen(title), on_confirm)

    @on(OptionList.OptionSelected, "#conv-list")
    def on_conv_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id is None:
            return
        self.dismiss(str(event.option_id))


def parse_attach_paths(text: str) -> list[str]:
    paths: list[str] = []
    for raw in text.replace("\n", " ").split():
        raw = raw.strip().strip('"').strip("'")
        if raw:
            paths.append(raw)
    return paths


@dataclass
class AttachFilesResult:
    paths: list[str]
    parse: bool = False


class AttachFilesScreen(ModalScreen[AttachFilesResult | None]):
    CSS = """
    AttachFilesScreen {
        align: center middle;
    }
    #attach-modal {
        width: 72;
        max-width: 95%;
        height: auto;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #attach-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #attach-paths {
        width: 100%;
        margin-bottom: 1;
        background: #000000;
        border: tall #333333;
    }
    #attach-modal-hint {
        color: #666666;
        margin-bottom: 1;
    }
    #attach-modal-actions {
        height: auto;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(None)", "Cancel", show=False),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="attach-modal"):
            yield Label("Attach files to this session", id="attach-modal-title")
            yield Input(
                placeholder="report.pdf  screenshot.png  (space-separated paths)",
                id="attach-paths",
            )
            yield Static(
                "Files are copied into .agent/inbox/. Paste full paths or workspace-relative paths.",
                id="attach-modal-hint",
            )
            with Horizontal(id="attach-modal-actions"):
                yield Button("Attach", id="btn-attach-ok", variant="primary")
                yield Button("Attach & Parse", id="btn-attach-parse")
                yield Button("Cancel", id="btn-attach-cancel")

    def on_mount(self) -> None:
        self.query_one("#attach-paths", Input).focus()

    def _submit(self, *, parse: bool) -> None:
        paths = parse_attach_paths(self.query_one("#attach-paths", Input).value)
        if not paths:
            self.notify("Enter at least one file path.", severity="warning")
            return
        self.dismiss(AttachFilesResult(paths=paths, parse=parse))

    @on(Button.Pressed, "#btn-attach-ok")
    def on_attach_ok(self) -> None:
        self._submit(parse=False)

    @on(Button.Pressed, "#btn-attach-parse")
    def on_attach_parse(self) -> None:
        self._submit(parse=True)

    @on(Button.Pressed, "#btn-attach-cancel")
    def on_attach_cancel(self) -> None:
        self.dismiss(None)


@dataclass
class GoalMenuResult:
    action: str
    description: str = ""


class GoalMenuScreen(ModalScreen[GoalMenuResult | None]):
    CSS = """
    GoalMenuScreen {
        align: center middle;
    }
    #goal-modal {
        width: 70;
        max-width: 95%;
        height: auto;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #goal-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #goal-modal-status {
        color: #888888;
        margin-bottom: 1;
    }
    #goal-description {
        width: 100%;
        margin-bottom: 1;
        background: #000000;
        border: tall #333333;
    }
    #goal-modal-actions {
        height: auto;
    }
    #goal-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "dismiss(None)", "Cancel", show=False),
    ]

    def __init__(self, *, has_goal: bool, status_text: str) -> None:
        super().__init__()
        self.has_goal = has_goal
        self.status_text = status_text

    def compose(self) -> ComposeResult:
        with Vertical(id="goal-modal"):
            yield Label("Session goal", id="goal-modal-title")
            yield Static(self.status_text, id="goal-modal-status")
            if not self.has_goal:
                yield Input(
                    placeholder="Goal description (e.g. fix CI and add tests)",
                    id="goal-description",
                )
            with Horizontal(id="goal-modal-actions"):
                if not self.has_goal:
                    yield Button("Start goal", id="btn-goal-start", variant="primary")
                else:
                    yield Button("Pause", id="btn-goal-pause")
                    yield Button("Resume", id="btn-goal-resume", variant="primary")
                    yield Button("Status", id="btn-goal-status")
                    yield Button("Cancel goal", id="btn-goal-cancel", variant="error")
                yield Button("Close", id="btn-goal-close")
            yield Static("esc close", id="goal-modal-hint")

    def on_mount(self) -> None:
        if not self.has_goal:
            self.query_one("#goal-description", Input).focus()

    @on(Button.Pressed, "#btn-goal-start")
    def on_goal_start(self) -> None:
        description = self.query_one("#goal-description", Input).value.strip()
        if not description:
            self.notify("Enter a goal description.", severity="warning")
            return
        self.dismiss(GoalMenuResult(action="start", description=description))

    @on(Button.Pressed, "#btn-goal-pause")
    def on_goal_pause(self) -> None:
        self.dismiss(GoalMenuResult(action="pause"))

    @on(Button.Pressed, "#btn-goal-resume")
    def on_goal_resume(self) -> None:
        self.dismiss(GoalMenuResult(action="resume"))

    @on(Button.Pressed, "#btn-goal-status")
    def on_goal_status(self) -> None:
        self.dismiss(GoalMenuResult(action="status"))

    @on(Button.Pressed, "#btn-goal-cancel")
    def on_goal_cancel(self) -> None:
        self.dismiss(GoalMenuResult(action="cancel"))

    @on(Button.Pressed, "#btn-goal-close")
    def on_goal_close(self) -> None:
        self.dismiss(None)


@dataclass
class ScheduleMenuResult:
    action: str
    job_id: str = ""
    agent_prompt: str = ""


class ScheduleMenuScreen(ModalScreen[ScheduleMenuResult | None]):
    CSS = """
    ScheduleMenuScreen {
        align: center middle;
    }
    #schedule-modal {
        width: 78;
        max-width: 95%;
        height: 85%;
        max-height: 85%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #schedule-header {
        height: auto;
        margin-bottom: 1;
    }
    #schedule-body {
        height: 1fr;
        margin-bottom: 1;
    }
    #schedule-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #schedule-modal-status {
        color: #888888;
        margin-bottom: 1;
    }
    #schedule-table {
        height: auto;
        min-height: 3;
        max-height: 12;
        margin-bottom: 1;
    }
    #schedule-footer {
        height: auto;
        margin-top: 1;
    }
    #schedule-create-label {
        color: #aaaaaa;
        margin-bottom: 1;
    }
    #schedule-name, #schedule-cron, #schedule-template, #schedule-prompt {
        width: 100%;
        margin-bottom: 1;
        background: #000000;
        border: tall #333333;
    }
    #schedule-modal-actions, #schedule-create-actions, #schedule-job-actions {
        height: auto;
        margin-bottom: 1;
    }
    #schedule-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "close_modal", "Close", priority=True),
        Binding("f8", "close_modal", "Close", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="schedule-modal"):
            with Horizontal(id="schedule-header"):
                yield Label("Scheduled jobs", id="schedule-modal-title")
            with VerticalScroll(id="schedule-body"):
                yield Static("", id="schedule-modal-status")
                yield DataTable(id="schedule-table")
                yield Static("Create new job", id="schedule-create-label")
                yield Input(placeholder="Name (e.g. Daily report)", id="schedule-name")
                yield Input(
                    placeholder="Cron: daily_8am, 0 8 * * *, morning_brief",
                    id="schedule-cron",
                )
                yield Input(
                    placeholder="Template (optional): daily_report, morning_brief, web_digest",
                    id="schedule-template",
                )
                yield Input(
                    placeholder="Prompt (required unless template provides one)",
                    id="schedule-prompt",
                )
                with Horizontal(id="schedule-create-actions"):
                    yield Button("Create job", id="btn-schedule-create", variant="primary")
                    yield Button("Ask agent", id="btn-schedule-agent")
                with Horizontal(id="schedule-job-actions"):
                    yield Button("Enable", id="btn-schedule-enable")
                    yield Button("Disable", id="btn-schedule-disable")
                    yield Button("Run once", id="btn-schedule-run-once")
                    yield Button("Remove", id="btn-schedule-remove", variant="error")
            with Horizontal(id="schedule-footer"):
                yield Button("Close", id="btn-schedule-close", variant="default")
                yield Button("Refresh", id="btn-schedule-refresh")
            yield Static(
                "Esc / F8 / Close to exit · keep `agent schedule daemon` running",
                id="schedule-modal-hint",
            )

    def action_close_modal(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        from agent.config import get_settings
        from agent.schedule.models import ScheduledJob

        settings = get_settings()
        status = f"Timezone: {settings.schedule_timezone}"
        if not settings.schedule_enabled:
            status += " · SCHEDULE_ENABLED=false"
        self.query_one("#schedule-modal-status", Static).update(status)
        self._jobs: list[ScheduledJob] = []
        self._reload_jobs()
        table = self.query_one("#schedule-table", DataTable)
        table.cursor_type = "row"
        table.focus()

    def _reload_jobs(self) -> None:
        from agent.schedule.store import load_jobs
        from agent.cli.tui.schedule_ui import schedule_table_row

        self._jobs = load_jobs()
        table = self.query_one("#schedule-table", DataTable)
        table.clear(columns=True)
        table.add_columns("任务", "时间")
        if not self._jobs:
            table.add_row("(no scheduled jobs)", "-")
            return
        for job in self._jobs:
            name, cron = schedule_table_row(job)
            table.add_row(name, cron, key=job.id)

    def _selected_job_id(self) -> str | None:
        if not self._jobs:
            return None
        table = self.query_one("#schedule-table", DataTable)
        row = table.cursor_row
        if row is None or row < 0 or row >= len(self._jobs):
            return None
        return self._jobs[row].id

    @on(Button.Pressed, "#btn-schedule-create")
    def on_schedule_create(self) -> None:
        from agent.cli.tui.schedule_ui import create_job_from_form

        job, error = create_job_from_form(
            name=self.query_one("#schedule-name", Input).value,
            cron=self.query_one("#schedule-cron", Input).value,
            prompt=self.query_one("#schedule-prompt", Input).value,
            template=self.query_one("#schedule-template", Input).value,
        )
        if error:
            self.notify(error, severity="warning")
            return
        assert job is not None
        self.notify(f"Created job {job.id} ({job.name})", severity="information")
        self.query_one("#schedule-name", Input).value = ""
        self.query_one("#schedule-cron", Input).value = ""
        self.query_one("#schedule-template", Input).value = ""
        self.query_one("#schedule-prompt", Input).value = ""
        self._reload_jobs()

    @on(Button.Pressed, "#btn-schedule-agent")
    def on_schedule_agent(self) -> None:
        self.dismiss(
            ScheduleMenuResult(
                action="agent_create",
                agent_prompt=(
                    "Help me create a recurring scheduled agent job. Ask what I need, "
                    "then use create_schedule with an appropriate cron and prompt. "
                    "Remind me to keep agent schedule daemon running."
                ),
            )
        )

    @on(Button.Pressed, "#btn-schedule-enable")
    def on_schedule_enable(self) -> None:
        self._set_job_enabled(True)

    @on(Button.Pressed, "#btn-schedule-disable")
    def on_schedule_disable(self) -> None:
        self._set_job_enabled(False)

    def _set_job_enabled(self, enabled: bool) -> None:
        from agent.schedule.store import get_job, upsert_job

        job_id = self._selected_job_id()
        if not job_id:
            self.notify("Select a job first.", severity="warning")
            return
        job = get_job(job_id)
        if job is None:
            self.notify("Job not found.", severity="error")
            self._reload_jobs()
            return
        job.enabled = enabled
        upsert_job(job)
        label = "Enabled" if enabled else "Disabled"
        self.notify(f"{label} {job_id}", severity="information")
        self._reload_jobs()

    @on(Button.Pressed, "#btn-schedule-run-once")
    def on_schedule_run_once(self) -> None:
        job_id = self._selected_job_id()
        if not job_id:
            self.notify("Select a job first.", severity="warning")
            return
        self.dismiss(ScheduleMenuResult(action="run_once", job_id=job_id))

    @on(Button.Pressed, "#btn-schedule-remove")
    def on_schedule_remove(self) -> None:
        from agent.schedule.store import delete_job

        job_id = self._selected_job_id()
        if not job_id:
            self.notify("Select a job first.", severity="warning")
            return
        job = next((item for item in self._jobs if item.id == job_id), None)
        title = job.name if job else job_id

        def on_confirm(confirmed: bool | None) -> None:
            if not confirmed:
                return
            if delete_job(job_id):
                self.notify(f"Removed {job_id}", severity="information")
            else:
                self.notify("Job not found.", severity="error")
            self._reload_jobs()

        self.app.push_screen(DeleteConfirmScreen(title), on_confirm)

    @on(Button.Pressed, "#btn-schedule-refresh")
    def on_schedule_refresh(self) -> None:
        self._reload_jobs()
        self.notify("Refreshed job list.", severity="information")

    @on(Button.Pressed, "#btn-schedule-close")
    def on_schedule_close(self) -> None:
        self.action_close_modal()


@dataclass
class KbMenuResult:
    action: str
    agent_prompt: str = ""
    collection: str = ""


class KbMenuScreen(ModalScreen[KbMenuResult | None]):
    CSS = """
    KbMenuScreen {
        align: center middle;
    }
    #kb-modal {
        width: 78;
        max-width: 95%;
        height: 85%;
        max-height: 85%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #kb-header {
        height: auto;
        margin-bottom: 1;
    }
    #kb-body {
        height: 1fr;
        margin-bottom: 1;
    }
    #kb-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #kb-modal-status {
        color: #888888;
        margin-bottom: 1;
    }
    #kb-list {
        height: auto;
        min-height: 3;
        max-height: 12;
        overflow-y: auto;
        background: #000000;
        border: tall #333333;
        margin-bottom: 1;
    }
    #kb-upload-label, #kb-filter-label {
        color: #aaaaaa;
        margin-bottom: 1;
    }
    #kb-collection, #kb-filter, #kb-upload-paths, #kb-question {
        width: 100%;
        margin-bottom: 1;
        background: #000000;
        border: tall #333333;
    }
    #kb-upload-actions, #kb-doc-actions, #kb-modal-actions {
        height: auto;
        margin-bottom: 1;
    }
    #kb-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "close_modal", "Close", priority=True),
        Binding("f9", "close_modal", "Close", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="kb-modal"):
            with Horizontal(id="kb-header"):
                yield Label("Knowledge Base", id="kb-modal-title")
                yield Button("Close", id="btn-kb-close", variant="default")
            with VerticalScroll(id="kb-body"):
                yield Static("", id="kb-modal-status")
                yield Static("Filter by collection (empty = all)", id="kb-filter-label")
                yield Input(placeholder="Collection filter (e.g. ops)", id="kb-filter")
                yield OptionList(id="kb-list")
                yield Static("Upload files (paths under workspace or absolute)", id="kb-upload-label")
                yield Input(placeholder="Collection for upload", id="kb-collection")
                yield Input(
                    placeholder='File paths: manual.pdf "docs/a.docx"',
                    id="kb-upload-paths",
                )
                with Horizontal(id="kb-upload-actions"):
                    yield Button("Upload & index", id="btn-kb-upload", variant="primary")
                    yield Button("Sync index", id="btn-kb-sync")
                yield Input(
                    placeholder="Question for agent (optional)",
                    id="kb-question",
                )
                with Horizontal(id="kb-doc-actions"):
                    yield Button("Ask agent", id="btn-kb-ask")
                    yield Button("Remove", id="btn-kb-remove", variant="error")
                    yield Button("Index MEMORY.md", id="btn-kb-memory")
                with Horizontal(id="kb-modal-actions"):
                    yield Button("Refresh", id="btn-kb-refresh")
            yield Static(
                "Esc / F9 / Close to exit · set KB_ENABLED=true for agent kb_search tool",
                id="kb-modal-hint",
            )

    def action_close_modal(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        from agent.config import get_settings

        settings = get_settings()
        status = f"Default collection: {settings.kb_default_collection}"
        if not settings.kb_enabled:
            status += " · KB_ENABLED=false"
        if settings.kb_qna_enabled:
            status += " · KB_QNA mode on"
        self.query_one("#kb-modal-status", Static).update(status)
        self.query_one("#kb-collection", Input).value = settings.kb_default_collection
        self._docs: list[dict] = []
        self._reload_docs()
        self.query_one("#kb-list", OptionList).focus()

    def _filter_collection(self) -> str | None:
        value = self.query_one("#kb-filter", Input).value.strip()
        return value or None

    def _reload_docs(self) -> None:
        from agent.cli.tui.kb_ui import format_doc_row, load_document_rows

        self._docs = load_document_rows(self._filter_collection())
        option_list = self.query_one("#kb-list", OptionList)
        option_list.clear_options()
        if not self._docs:
            option_list.add_option(Option("(no indexed documents)", None))
            return
        for doc in self._docs:
            option_list.add_option(Option(format_doc_row(doc), doc["path"]))

    def _selected_doc_path(self) -> str | None:
        if not self._docs:
            return None
        option_list = self.query_one("#kb-list", OptionList)
        if option_list.highlighted is None:
            return None
        idx = option_list.highlighted
        if idx < 0 or idx >= len(self._docs):
            return None
        return self._docs[idx]["path"]

    @on(Button.Pressed, "#btn-kb-upload")
    def on_kb_upload(self) -> None:
        from agent.cli.tui.kb_ui import parse_kb_paths, upload_from_paths

        paths = parse_kb_paths(self.query_one("#kb-upload-paths", Input).value)
        collection = self.query_one("#kb-collection", Input).value
        count, error = upload_from_paths(paths, collection)
        if error:
            self.notify(error, severity="warning" if count else "error")
        if count:
            self.notify(f"Uploaded {count} file(s)", severity="information")
            self.query_one("#kb-upload-paths", Input).value = ""
            self._reload_docs()

    @on(Button.Pressed, "#btn-kb-sync")
    def on_kb_sync(self) -> None:
        from agent.cli.tui.kb_ui import run_kb_sync

        stats = run_kb_sync(self._filter_collection())
        self.notify(
            f"Sync: +{stats['added']} ~{stats['updated']} skip={stats['skipped']} stale={stats['stale']}",
            severity="information",
        )
        self._reload_docs()

    @on(Button.Pressed, "#btn-kb-remove")
    def on_kb_remove(self) -> None:
        from agent.cli.tui.kb_ui import remove_document

        path = self._selected_doc_path()
        if not path:
            self.notify("Select a document first.", severity="warning")
            return
        doc = next((item for item in self._docs if item["path"] == path), None)
        title = doc["path"] if doc else path

        def on_confirm(confirmed: bool | None) -> None:
            if not confirmed:
                return
            ok, error = remove_document(path)
            if error:
                self.notify(error, severity="error")
            elif ok:
                self.notify(f"Removed {path}", severity="information")
            self._reload_docs()

        self.app.push_screen(DeleteConfirmScreen(title), on_confirm)

    @on(Button.Pressed, "#btn-kb-memory")
    def on_kb_memory(self) -> None:
        from agent.kb.store import index_memory_file

        try:
            rel = index_memory_file()
        except FileNotFoundError as exc:
            self.notify(str(exc), severity="warning")
            return
        self.notify(f"Indexed {rel} → memory", severity="information")
        self._reload_docs()

    @on(Button.Pressed, "#btn-kb-ask")
    def on_kb_ask(self) -> None:
        question = self.query_one("#kb-question", Input).value.strip()
        collection = self._filter_collection() or self.query_one("#kb-collection", Input).value.strip()
        if not question:
            question = "Answer using only the knowledge base. What is relevant in the indexed documents?"
        coll_hint = f" Limit search to collection '{collection}'." if collection else ""
        self.dismiss(
            KbMenuResult(
                action="ask_agent",
                agent_prompt=(
                    f"{question}{coll_hint} "
                    "Use kb_search or kb_answer first; cite path and chunk_index. "
                    "If evidence is insufficient, say so clearly."
                ),
                collection=collection,
            )
        )

    @on(Button.Pressed, "#btn-kb-refresh")
    def on_kb_refresh(self) -> None:
        self._reload_docs()
        self.notify("Refreshed document list.", severity="information")

    @on(Button.Pressed, "#btn-kb-close")
    def on_kb_close(self) -> None:
        self.action_close_modal()

    @on(Input.Submitted, "#kb-filter")
    def on_kb_filter_submit(self) -> None:
        self._reload_docs()


@dataclass
class SkillMenuResult:
    action: str
    agent_prompt: str = ""


class SkillMenuScreen(ModalScreen[SkillMenuResult | None]):
    CSS = """
    SkillMenuScreen {
        align: center middle;
    }
    #skills-modal {
        width: 78;
        max-width: 95%;
        height: 70%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #skills-list {
        height: auto;
        min-height: 3;
        max-height: 10;
        margin-bottom: 1;
    }
    #skills-detail {
        color: #888888;
        margin-bottom: 1;
    }
    #skills-footer {
        height: auto;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "close_modal", "Close", priority=True),
        Binding("f1", "close_modal", "Close", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="skills-modal"):
            yield Label("Skills", id="skills-modal-title")
            yield OptionList(id="skills-list")
            yield Static("", id="skills-detail")
            yield Input(placeholder="New skill name (e.g. deploy-app)", id="skills-name")
            yield Input(placeholder="Description", id="skills-description")
            with Horizontal(id="skills-actions"):
                yield Button("Init skill", id="btn-skills-init", variant="primary")
                yield Button("Ask agent", id="btn-skills-agent")
            with Horizontal(id="skills-footer"):
                yield Button("Close", id="btn-skills-close")
                yield Button("Refresh", id="btn-skills-refresh")

    def action_close_modal(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        self._rows: list[dict[str, str]] = []
        self._reload_skills()
        self.query_one("#skills-list", OptionList).focus()

    def _reload_skills(self) -> None:
        from agent.cli.tui.skills_ui import format_skill_row, load_skill_rows

        self._rows = load_skill_rows()
        option_list = self.query_one("#skills-list", OptionList)
        option_list.clear_options()
        if not self._rows:
            option_list.add_option(Option("(no skills)", None))
            self.query_one("#skills-detail", Static).update("Run Init skill or agent skills init")
            return
        for row in self._rows:
            option_list.add_option(Option(format_skill_row(row), row["name"]))
        self._update_detail()

    def _update_detail(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        self.query_one("#skills-detail", Static).update(f"Path: {row['path']}")

    def _selected_row(self) -> dict[str, str] | None:
        if not self._rows:
            return None
        option_list = self.query_one("#skills-list", OptionList)
        if option_list.highlighted is None:
            return None
        idx = option_list.highlighted
        if idx < 0 or idx >= len(self._rows):
            return None
        return self._rows[idx]

    @on(OptionList.OptionHighlighted)
    def on_skill_highlighted(self, _event: OptionList.OptionHighlighted) -> None:
        self._update_detail()

    @on(Button.Pressed, "#btn-skills-init")
    def on_skills_init(self) -> None:
        from agent.cli.tui.skills_ui import init_skill

        path, error = init_skill(
            self.query_one("#skills-name", Input).value,
            self.query_one("#skills-description", Input).value,
        )
        if error:
            self.notify(error, severity="warning")
            return
        self.notify(f"Created {path}", severity="information")
        self._reload_skills()

    @on(Button.Pressed, "#btn-skills-agent")
    def on_skills_agent(self) -> None:
        row = self._selected_row()
        hint = f" for skill '{row['name']}'" if row else ""
        self.dismiss(
            SkillMenuResult(
                action="ask_agent",
                agent_prompt=(
                    f"Help me manage agent skills{hint}. "
                    "Use list_skills/load_skill/save_skill as needed."
                ),
            )
        )

    @on(Button.Pressed, "#btn-skills-refresh")
    def on_skills_refresh(self) -> None:
        self._reload_skills()

    @on(Button.Pressed, "#btn-skills-close")
    def on_skills_close(self) -> None:
        self.action_close_modal()


@dataclass
class PluginsMenuResult:
    action: str
    agent_prompt: str = ""


class PluginsMenuScreen(ModalScreen[PluginsMenuResult | None]):
    CSS = """
    PluginsMenuScreen {
        align: center middle;
    }
    #plugins-modal {
        width: 78;
        max-width: 95%;
        height: 70%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #plugins-list {
        height: auto;
        min-height: 3;
        max-height: 10;
        margin-bottom: 1;
    }
    #plugins-footer {
        height: auto;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "close_modal", "Close", priority=True),
        Binding("f12", "close_modal", "Close", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="plugins-modal"):
            yield Label("Plugins", id="plugins-modal-title")
            yield OptionList(id="plugins-list")
            yield Input(placeholder="Install source (name, URL, path, zip)", id="plugins-install")
            with Horizontal(id="plugins-actions"):
                yield Button("Install", id="btn-plugins-install", variant="primary")
                yield Button("Enable", id="btn-plugins-enable")
                yield Button("Disable", id="btn-plugins-disable")
                yield Button("Ask agent", id="btn-plugins-agent")
            with Horizontal(id="plugins-footer"):
                yield Button("Close", id="btn-plugins-close")
                yield Button("Refresh", id="btn-plugins-refresh")

    def action_close_modal(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        self._rows: list[dict[str, object]] = []
        self._reload_plugins()
        self.query_one("#plugins-list", OptionList).focus()

    def _reload_plugins(self) -> None:
        from agent.cli.tui.plugins_ui import format_plugin_row, load_plugin_rows

        self._rows = load_plugin_rows()
        option_list = self.query_one("#plugins-list", OptionList)
        option_list.clear_options()
        if not self._rows:
            option_list.add_option(Option("(no plugins)", None))
            return
        for plugin in self._rows:
            name = str(plugin.get("name", ""))
            option_list.add_option(Option(format_plugin_row(plugin), name))

    def _selected_name(self) -> str | None:
        if not self._rows:
            return None
        option_list = self.query_one("#plugins-list", OptionList)
        if option_list.highlighted is None:
            return None
        idx = option_list.highlighted
        if idx < 0 or idx >= len(self._rows):
            return None
        return str(self._rows[idx].get("name", ""))

    @on(Button.Pressed, "#btn-plugins-install")
    def on_plugins_install(self) -> None:
        from agent.cli.tui.plugins_ui import install_plugin_source

        name, error = install_plugin_source(self.query_one("#plugins-install", Input).value)
        if error:
            self.notify(error, severity="warning")
            return
        self.notify(f"Installed {name}", severity="information")
        self.query_one("#plugins-install", Input).value = ""
        self._reload_plugins()

    @on(Button.Pressed, "#btn-plugins-enable")
    def on_plugins_enable(self) -> None:
        self._toggle_plugin(True)

    @on(Button.Pressed, "#btn-plugins-disable")
    def on_plugins_disable(self) -> None:
        self._toggle_plugin(False)

    def _toggle_plugin(self, enabled: bool) -> None:
        from agent.cli.tui.plugins_ui import toggle_plugin

        name = self._selected_name()
        if not name:
            self.notify("Select a plugin first.", severity="warning")
            return
        error = toggle_plugin(name, enabled=enabled)
        if error:
            self.notify(error, severity="warning")
            return
        self._reload_plugins()

    @on(Button.Pressed, "#btn-plugins-agent")
    def on_plugins_agent(self) -> None:
        self.dismiss(
            PluginsMenuResult(
                action="ask_agent",
                agent_prompt="Help me manage installed plugins (list, enable, disable, install).",
            )
        )

    @on(Button.Pressed, "#btn-plugins-refresh")
    def on_plugins_refresh(self) -> None:
        self._reload_plugins()

    @on(Button.Pressed, "#btn-plugins-close")
    def on_plugins_close(self) -> None:
        self.action_close_modal()


@dataclass
class MemoryMenuResult:
    action: str
    agent_prompt: str = ""


class MemoryMenuScreen(ModalScreen[MemoryMenuResult | None]):
    CSS = """
    MemoryMenuScreen {
        align: center middle;
    }
    #memory-modal {
        width: 78;
        max-width: 95%;
        height: 85%;
        max-height: 85%;
        background: #1a1a1a;
        border: tall #333333;
        padding: 1 2;
    }
    #memory-modal-title {
        color: #e5e5e5;
        margin-bottom: 1;
    }
    #memory-modal-status {
        color: #888888;
        margin-bottom: 1;
    }
    #memory-preview {
        height: auto;
        min-height: 4;
        max-height: 10;
        overflow-y: auto;
        background: #000000;
        border: tall #333333;
        padding: 0 1;
        margin-bottom: 1;
    }
    #memory-proposals-label {
        color: #aaaaaa;
        margin-bottom: 1;
    }
    #memory-proposals {
        height: auto;
        min-height: 3;
        max-height: 8;
        margin-bottom: 1;
    }
    #memory-actions, #memory-footer {
        height: auto;
        margin-bottom: 1;
    }
    #memory-modal-hint {
        color: #666666;
        margin-top: 1;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "close_modal", "Close", priority=True),
        Binding("f6", "close_modal", "Close", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="memory-modal"):
            yield Label("Memory", id="memory-modal-title")
            yield Static("", id="memory-modal-status")
            yield Static("", id="memory-preview")
            yield Static("Draft proposals", id="memory-proposals-label")
            yield OptionList(id="memory-proposals")
            with Horizontal(id="memory-actions"):
                yield Button("Index MEMORY.md", id="btn-memory-index", variant="primary")
                yield Button("Export pack", id="btn-memory-export")
                yield Button("Cluster", id="btn-memory-cluster")
                yield Button("Decay", id="btn-memory-decay")
            with Horizontal(id="memory-footer"):
                yield Button("Ask agent", id="btn-memory-agent")
                yield Button("Refresh", id="btn-memory-refresh")
                yield Button("Close", id="btn-memory-close")
            yield Static(
                "Esc / F6 / Close to exit · tiered L1 session + L2 long-term recall",
                id="memory-modal-hint",
            )

    def action_close_modal(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        self._proposal_rows: list[dict] = []
        self._reload()
        self.query_one("#memory-proposals", OptionList).focus()

    def _reload(self) -> None:
        from agent.config import get_settings
        from agent.cross_memory import memory_path, read_memory
        from agent.memory_system.proposals import list_proposals
        from agent.memory_system.vector.factory import get_vector_store

        settings = get_settings()
        store = get_vector_store()
        stats = store.stats()
        status = (
            f"Backend: {settings.memory_vector_backend} · "
            f"tiered={settings.memory_tiered_recall_enabled} · "
            f"L1 top_k={settings.memory_l1_top_k} · L2 top_k={settings.memory_l2_top_k} · "
            f"chunks={stats.get('chunks', 0)}"
        )
        if not settings.cross_memory_enabled:
            status += " · CROSS_MEMORY_ENABLED=false"
        self.query_one("#memory-modal-status", Static).update(status)

        text = read_memory()
        if not text.strip():
            preview = f"(empty — edit via agent memory edit or update_memory tool)\n{memory_path()}"
        else:
            preview = text if len(text) <= 1200 else text[:1197] + "..."
        self.query_one("#memory-preview", Static).update(preview)

        self._proposal_rows = list_proposals(status="draft", limit=20)
        option_list = self.query_one("#memory-proposals", OptionList)
        option_list.clear_options()
        if not self._proposal_rows:
            option_list.add_option(Option("(no draft proposals)", None))
        else:
            for row in self._proposal_rows:
                label = f"{row['title']} (conf={row['confidence']:.2f})"
                option_list.add_option(Option(label, row["id"]))

    @on(Button.Pressed, "#btn-memory-index")
    def on_memory_index(self) -> None:
        from agent.kb.store import index_memory_file

        try:
            rel = index_memory_file()
        except FileNotFoundError as exc:
            self.notify(str(exc), severity="warning")
            return
        self.notify(f"Indexed {rel} → memory", severity="information")
        self._reload()

    @on(Button.Pressed, "#btn-memory-export")
    def on_memory_export(self) -> None:
        from datetime import date

        from agent.config import get_settings
        from agent.memory_system.export import export_memory_pack

        workspace = get_settings().resolve_workspace()
        backup_dir = workspace / ".agent" / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        out = backup_dir / f"memory-{date.today().isoformat()}.agentmem.zip"
        try:
            result = export_memory_pack(out)
        except OSError as exc:
            self.notify(str(exc), severity="error")
            return
        self.notify(f"Exported {result['files']} files → {out.name}", severity="information")

    @on(Button.Pressed, "#btn-memory-cluster")
    def on_memory_cluster(self) -> None:
        from agent.memory_system.cluster import run_clustering_job

        result = run_clustering_job(limit=50)
        self.notify(f"Clustered {result['clustered']} records", severity="information")
        self._reload()

    @on(Button.Pressed, "#btn-memory-decay")
    def on_memory_decay(self) -> None:
        from agent.memory_system.meta import run_decay_maintenance

        result = run_decay_maintenance(stale_days=90)
        self.notify(f"Decayed {result['decayed']} records", severity="information")
        self._reload()

    @on(Button.Pressed, "#btn-memory-agent")
    def on_memory_agent(self) -> None:
        option_list = self.query_one("#memory-proposals", OptionList)
        proposal_hint = ""
        if self._proposal_rows and option_list.highlighted is not None:
            idx = option_list.highlighted
            if 0 <= idx < len(self._proposal_rows):
                proposal_hint = f" Review proposal '{self._proposal_rows[idx]['title']}'."
        self.dismiss(
            MemoryMenuResult(
                action="ask_agent",
                agent_prompt=(
                    "Help me manage agent memory: cross-session MEMORY.md, tiered recall, "
                    "list_proposals/apply_proposal, pin_memory, export/import."
                    + proposal_hint
                ),
            )
        )

    @on(Button.Pressed, "#btn-memory-refresh")
    def on_memory_refresh(self) -> None:
        self._reload()

    @on(Button.Pressed, "#btn-memory-close")
    def on_memory_close(self) -> None:
        self.action_close_modal()

