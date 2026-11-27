from __future__ import annotations
import logging



import threading

from enum import Enum

from pathlib import Path


from textual import on, work

from textual.app import App, ComposeResult

from textual.binding import Binding

from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen

from textual.widgets import Button, RichLog, Static, TextArea

from textual.worker import Worker


from agent.branding import APP_NAME
from agent.config import all_available_models, get_recent_workspaces, get_settings, reset_settings, update_settings

from agent.interaction import apply_answer, apply_approval

from agent.loop import AgentLoop

from agent.memory import AgentEvent, TaskMemory

from agent.goal.integration import update_goal_tokens
from agent.goal.parser import parse_goal_command
from agent.goal.service import GoalTransitionError
from agent.session_store import create_session, load_session, save_session

from agent.cli.tui.prompt_input import PromptTextArea
from agent.cli.tui.renderer import format_goal_bar, format_header_stats, render_event, render_user_message

from agent.cli.tui.replay import interleave_turns, stats_from_memory

from agent.cli.tui.screens import (
    NEW_CONVERSATION,
    AttachFilesResult,
    AttachFilesScreen,
    ConversationPickerScreen,
    GoalMenuResult,
    GoalMenuScreen,
    ModelSelectScreen,
    PromptProfileSelectScreen,
    WorkspaceSelectScreen,
    ScheduleMenuResult,
    ScheduleMenuScreen,
    SkillMenuResult,
    SkillMenuScreen,
    PluginsMenuResult,
    PluginsMenuScreen,
    KbMenuResult,
    KbMenuScreen,
    MemoryMenuResult,
    MemoryMenuScreen,
)
from agent.cli.tui.trace_replay_ui import TraceReplayScreen

from agent.cli.tui.stats import SessionStats

logger = logging.getLogger(__name__)


THEME_PATH = Path(__file__).with_name("theme.tcss")




class InputMode(str, Enum):

    GOAL = "goal"

    APPROVAL = "approval"

    QUESTION = "question"




class AgentTuiApp(App):

    CSS_PATH = THEME_PATH

    BINDINGS = [

        Binding("escape", "request_interrupt", "Interrupt", priority=True),

        Binding("ctrl+shift+w", "pick_workspace", show=False, priority=True),
        Binding("f2", "pick_model", "Model", priority=True),

        Binding("ctrl+shift+m", "pick_model", show=False, priority=True),

        Binding("ctrl+o", "pick_conversation", "Chats", priority=True),

        Binding("ctrl+n", "new_conversation", "New chat", priority=True),

        Binding("f3", "attach_files", "Attach", priority=True),

        Binding("f4", "list_attachments", "Files", priority=True),

        Binding("f5", "goal_menu", "Goal", priority=True),

        Binding("f6", "memory_menu", "Memory", priority=True),

        Binding("ctrl+shift+p", "goal_pause", "Pause", show=False, priority=True),

        Binding("f7", "goal_resume", "Resume", show=False, priority=True),

        Binding("f1", "skills_menu", "Skills", priority=True),

        Binding("f8", "schedule_menu", "Schedule", priority=True),

        Binding("f9", "kb_menu", "KB", priority=True),

        Binding("f10", "dashboard_url", "Dashboard", priority=True),

        Binding("f11", "pick_prompt_profile", "Profile", priority=True),

        Binding("f12", "plugins_menu", "Plugins", priority=True),

        Binding("ctrl+shift+r", "trace_replay", "Trace", priority=True),

        Binding("ctrl+c", "quit", "Quit", priority=True),

    ]


    def __init__(

        self,

        agent: AgentLoop,

        memory: TaskMemory | None = None,

        *,

        initial_goal: str | None = None,

        interactive: bool = True,

        exit_on_done: bool = False,

        models: list[str] | None = None,

    ) -> None:

        super().__init__()

        self.agent = agent

        self.memory = memory or TaskMemory()

        self.initial_goal = initial_goal

        self.interactive = interactive

        self.exit_on_done = exit_on_done

        self.available_models = models or all_available_models()

        self.stats = SessionStats()

        self.model = agent.llm.model

        self.task_title = initial_goal[:60] if initial_goal else "New task"

        self.input_mode = InputMode.GOAL

        self._agent_worker: Worker | None = None
        self._stream_buffer = ""
        self._prompt_watch_stop: threading.Event | None = None
        self._pending_profile_reload: str | None = None


    def compose(self) -> ComposeResult:

        with Vertical(id="top-panel"):

            yield Static(self._meta_line_text(), id="meta-line", markup=True)

            yield Static(self._footer_text(), id="footer-bar")

            with Horizontal(id="header-bar"):

                yield Static(self._title_text(), id="header-title")

                yield Static(self._stats_text(), id="header-stats")

            yield Static(self._goal_bar_text(), id="goal-bar", markup=True)

        yield RichLog(id="activity-log", highlight=True, markup=True, wrap=True, auto_scroll=True)
        yield Static("", id="stream-preview", markup=True)

        with Vertical(id="error-panel"):
            with Horizontal(id="error-header"):
                yield Static("Error details (select to copy)", id="error-title")
                yield Button("Copy", id="btn-copy-error", variant="default")
            yield TextArea("", id="error-detail", read_only=True)

        with Vertical(id="bottom-panel"):
            with Horizontal(id="input-row"):
                yield PromptTextArea(
                    placeholder="Enter task… (Ctrl+Enter send, Enter newline)",
                    id="prompt-input",
                )
                yield Button("Send", id="btn-send", variant="primary")
            with Horizontal(id="approval-actions"):
                yield Static("", id="approval-label", markup=True)
                yield Button("Approve", id="btn-approve", variant="success")
                yield Button("Deny", id="btn-deny", variant="error")


    def on_mount(self) -> None:

        if self.interactive and not self.memory.session_id:

            self.memory.session_id = create_session(self.memory.title or "New task")

        self.query_one("#approval-actions").display = False
        self.query_one("#error-panel").display = False
        self.query_one("#stream-preview").display = False

        self.query_one("#prompt-input", PromptTextArea).focus()

        if self.initial_goal:

            self._start_turn(self.initial_goal)

        elif self.interactive:

            self._show_welcome()

        self._update_goal_bar()

        if self.memory.mcp_errors:
            for err in self.memory.mcp_errors:
                self.notify(f"MCP unavailable: {err}", severity="warning")

        self._start_prompt_profile_watcher()


    def _current_profile_label(self) -> str:
        from agent.config import get_settings

        settings = get_settings()
        return self.memory.prompt_profile or settings.prompt_profile or "default"


    def _start_prompt_profile_watcher(self) -> None:
        from agent.config import get_settings

        settings = get_settings()
        if not settings.prompt_profiles_enabled:
            return
        try:
            from agent.prompts.watcher import start_background_watcher
        except ImportError:
            return

        def on_profile_changed(name: str) -> None:
            self.call_from_thread(lambda: self._handle_profile_file_changed(name))

        _, self._prompt_watch_stop = start_background_watcher(on_profile_changed)


    def _effective_profile_name(self) -> str | None:
        if self.memory.prompt_profile:
            return self.memory.prompt_profile
        from agent.config import get_settings

        env = get_settings().prompt_profile
        return None if not env or env == "default" else env


    def _handle_profile_file_changed(self, name: str) -> None:
        effective = self._effective_profile_name()
        if effective != name:
            return
        if self._is_task_active():
            self._pending_profile_reload = name
            return
        self._apply_prompt_profile(self.memory.prompt_profile, reload_only=True)
        self.notify(f"Profile reloaded: {name}", severity="information")


    def _apply_pending_profile_reload(self) -> None:
        if self._pending_profile_reload is None:
            return
        self._pending_profile_reload = None
        self._apply_prompt_profile(self.memory.prompt_profile, reload_only=True)


    def on_unmount(self) -> None:
        if self._prompt_watch_stop is not None:
            self._prompt_watch_stop.set()
            self._prompt_watch_stop = None


    def _show_welcome(self) -> None:

        log = self.query_one("#activity-log", RichLog)

        log.write("[dim]Type a task below. F1 skills · F3 attach · F4 files · F5 goal · F6 memory · F8 schedule · F9 KB · F12 plugins · Ctrl+Shift+R trace · F2 model · Ctrl+Shift+W workspace · F11 profile · Ctrl+O chats[/dim]")


    def _title_text(self) -> str:

        return f"# {self.task_title}"


    def _stats_text(self) -> str:

        return format_header_stats(
            self.stats.total_tokens,
            self.stats.total_cost,
            self.model,
            prompt_profile=self.memory.prompt_profile,
        )


    def _meta_line_text(self) -> str:

        profile = self._current_profile_label()
        workspace = get_settings().resolve_workspace().name
        return (
            f"[accent]{APP_NAME}[/]  {self.model}  [hint]ws: {workspace}[/]  [hint]profile: {profile}[/]    "
            f"[hint]F1 skills[/]  [hint]F3 attach[/]  [hint]F4 files[/]  [hint]F5 goal[/]  [hint]F6 memory[/]  [hint]F8 schedule[/]  [hint]F9 KB[/]  "
            f"[hint]F12 plugins[/]  [hint]F11 profile[/]  [hint]ctrl+shift+r trace[/]  [hint]ctrl+o chats[/]  "
            f"[hint]f2 model[/]  [hint]ctrl+shift+w workspace[/]  [hint]esc stop[/]"
        )


    def _footer_text(self) -> str:

        return "esc interrupt · ctrl+enter send · enter newline · ctrl+c quit"


    def _update_header(self) -> None:

        self.query_one("#header-title", Static).update(self._title_text())

        self.query_one("#header-stats", Static).update(self._stats_text())


    def _goal_bar_text(self) -> str:

        return format_goal_bar(self.memory.session_goal)


    def _update_goal_bar(self) -> None:

        self.query_one("#goal-bar", Static).update(self._goal_bar_text())


    def _update_meta_line(self) -> None:

        self.query_one("#meta-line", Static).update(self._meta_line_text())


    def _handle_slash_command(self, value: str) -> tuple[bool, str | None]:
        from agent.ingest.commands import parse_slash_command

        cmd = parse_slash_command(value)
        if cmd is None:
            return False, None

        if cmd.name == "attachments":
            self._list_attachments()
            return True, None

        if not cmd.paths:
            self.notify("Press F3 to attach files.", severity="warning")
            return True, None

        return self._attach_paths(cmd.paths, parse=cmd.parse)

    def _attach_paths(self, paths: list[str], *, parse: bool = False) -> tuple[bool, str | None]:
        from agent.ingest.attach import attach_files, quick_parse_attachment

        log = self.query_one("#activity-log", RichLog)
        try:
            attached = attach_files(self.memory, paths)
        except (FileNotFoundError, ValueError, OSError) as exc:
            self.notify(str(exc), severity="error")
            return True, None

        names = ", ".join(a.original_name for a in attached)
        log.write(f"[dim]Attached: {names}[/dim]")
        self.notify(f"Attached {len(attached)} file(s)")
        self._persist_session(force=True)

        if parse and attached:
            try:
                parsed = quick_parse_attachment(attached[-1])
                preview = parsed[:500] + ("..." if len(parsed) > 500 else "")
                log.write(f"[dim]Parse preview:\n{preview}[/dim]")
                return True, f"Attachment parse result:\n\n{parsed}"
            except Exception as exc:  # noqa: BLE001 - intentional fallback
                self.notify(f"Parse failed: {exc}", severity="error")
        return True, None

    def _list_attachments(self) -> None:
        from agent.ingest.attach import format_attachments_summary

        summary = format_attachments_summary(self.memory) or "No attachments."
        log = self.query_one("#activity-log", RichLog)
        log.write(f"[dim]{summary}[/dim]")
        self.notify(summary if len(summary) < 80 else "See activity log for attachments.")

    def _run_goal_action(self, action: str, *, description: str = "") -> str | None:
        from agent.goal.commands import execute_goal_command
        from agent.goal.parser import GoalCommand

        mapping = {
            "start": GoalCommand(action="start", description=description),
            "pause": GoalCommand(action="pause"),
            "resume": GoalCommand(action="resume"),
            "status": GoalCommand(action="status"),
            "cancel": GoalCommand(action="cancel"),
        }
        cmd = mapping.get(action)
        if cmd is None:
            return None
        try:
            message = execute_goal_command(self.memory, cmd)
        except (GoalTransitionError, ValueError) as exc:
            self.notify(str(exc), severity="error")
            return None
        self._update_goal_bar()
        self._persist_session()
        self.query_one("#activity-log", RichLog).write(f"[dim]{message}[/dim]")
        self.notify(message)
        return cmd.description if cmd.action == "start" else None

    def _handle_goal_command(self, value: str) -> tuple[bool, str | None]:

        try:

            cmd = parse_goal_command(value)

            if cmd is None:

                return False, None

            run_prompt = self._run_goal_action(cmd.action, description=cmd.description)

            return True, run_prompt

        except (GoalTransitionError, ValueError) as exc:

            self.notify(str(exc), severity="error")

            return True, None


    def _has_conversation_content(self) -> bool:

        return bool(self.memory.messages or self.memory.events)


    def _persist_session(self, *, force: bool = False) -> None:

        if not self.interactive or not self._has_conversation_content():

            return

        save_session(self.memory, force=force)


    def _append_user(self, goal: str) -> None:

        log = self.query_one("#activity-log", RichLog)

        log.write(render_user_message(goal))

        if not self.memory.title:

            self.task_title = goal[:60]

            self._update_header()


    def _progress_footer_text(self, metadata: dict) -> str:
        parts: list[str] = []
        step = metadata.get("step")
        max_steps = metadata.get("max_steps")
        if step is not None:
            if max_steps:
                parts.append(f"step {step}/{max_steps}")
            else:
                parts.append(f"step {step}")
        tool = metadata.get("tool")
        if tool:
            parts.append(str(tool))
        subtask = metadata.get("subtask")
        sub_idx = metadata.get("subtask_index")
        sub_total = metadata.get("subtask_total")
        if subtask and sub_idx and sub_total:
            label = str(subtask)
            if len(label) > 24:
                label = label[:21] + "..."
            parts.append(f"sub {sub_idx}/{sub_total}: {label}")
        parts.append(f"{self.stats.total_tokens:,} tok")
        return " · ".join(parts)

    def _append_event(self, event: AgentEvent) -> None:

        if event.type == "thought_delta":
            self._stream_buffer += event.content
            preview = self.query_one("#stream-preview", Static)
            preview.display = True
            preview.update(self._stream_buffer)
            return

        if event.type == "thought":
            self._stream_buffer = ""
            self.query_one("#stream-preview", Static).display = False

        if event.type == "checkpoint":
            self._persist_session(force=True)
            return

        if event.type == "usage":

            self.stats.add_usage(

                int(event.metadata.get("prompt_tokens", 0)),

                int(event.metadata.get("completion_tokens", 0)),

                float(event.metadata.get("cost", 0.0) or 0.0),

            )

            self._update_header()

            update_goal_tokens(self.memory)

            self._update_goal_bar()

            return

        if event.type in {"goal_status", "goal_resume"}:

            self._update_goal_bar()

        if event.type == "status" and not event.metadata.get("paused"):
            self.query_one("#footer-bar", Static).update(
                self._progress_footer_text(event.metadata)
            )

        rendered = render_event(event, model=self.model)

        if rendered is not None:

            self.query_one("#activity-log", RichLog).write(rendered)

        if event.type == "error":
            self._show_error_detail(event.content)


    def _show_error_detail(self, content: str) -> None:
        detail = self.query_one("#error-detail", TextArea)
        detail.load_text(content.strip())
        self.query_one("#error-panel").display = True
        self._persist_error_file(content.strip())


    def _clear_error_detail(self) -> None:
        self.query_one("#error-panel").display = False
        self.query_one("#error-detail", TextArea).clear()


    def _persist_error_file(self, content: str) -> None:
        try:
            from agent.config import get_settings

            path = get_settings().resolve_workspace() / ".agent" / "last-error.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except Exception:
            logger.debug("_persist_error_file suppressed exception", exc_info=True)


    def _set_input_mode(
        self,
        mode: InputMode,
        placeholder: str,
        *,
        approval_tool: str | None = None,
        approval_warning: str | None = None,
    ) -> None:

        self.input_mode = mode

        widget = self.query_one("#prompt-input", PromptTextArea)

        widget.placeholder = placeholder

        widget.clear()

        if mode == InputMode.APPROVAL and approval_tool:
            label = f"Approval required: [bold]{approval_tool}[/]"
            if approval_warning:
                label += f"\n[bold red]{approval_warning}[/]"
            self.query_one("#approval-label", Static).update(label)
            self.query_one("#footer-bar", Static).update(
                "Waiting for approval — Approve or Deny (Esc closes modals only)"
            )

        self._sync_action_buttons()

        if mode != InputMode.APPROVAL:
            widget.focus()


    def _sync_action_buttons(self) -> None:
        send_btn = self.query_one("#btn-send", Button)
        approval_row = self.query_one("#approval-actions")
        prompt = self.query_one("#prompt-input", PromptTextArea)
        active = self._is_task_active()

        if self.input_mode == InputMode.APPROVAL:
            approval_row.display = True
            send_btn.display = False
            prompt.disabled = True
            self.query_one("#btn-approve", Button).disabled = active
            self.query_one("#btn-deny", Button).disabled = active
            return

        approval_row.display = False
        send_btn.display = True
        send_btn.label = "Send"
        send_btn.disabled = active
        prompt.disabled = active


    def _is_task_active(self) -> bool:

        worker = self._agent_worker

        if worker is None:

            return False

        return not worker.is_finished


    def _ensure_cancel_event(self, *, reset: bool = False) -> threading.Event:
        if reset or self.memory.cancel_event is None:
            self.memory.cancel_event = threading.Event()
        return self.memory.cancel_event

    def _begin_worker(self, goal: str, *, resume: bool) -> None:

        self._sync_action_buttons()

        self._ensure_cancel_event(reset=True)

        self._agent_worker = self._run_agent_worker(goal, resume=resume)


    def _start_turn(self, goal: str) -> None:

        if self._is_task_active():

            return

        self._clear_error_detail()

        self._append_user(goal)

        self._set_input_mode(InputMode.GOAL, "Running...")

        self._begin_worker(goal, resume=False)


    @work(thread=True, exclusive=True)

    def _run_agent_worker(self, goal: str, resume: bool) -> None:

        try:

            for event in self.agent.run_stream(goal, memory=self.memory, resume=resume):

                self.app.call_from_thread(self._append_event, event)

        finally:

            self.app.call_from_thread(self._on_worker_done)


    def _restore_pending_input_mode(self) -> bool:

        pending = self.memory.pending

        if pending is None:

            return False

        if pending.kind == "approval":

            tool = pending.tool_call.get("name", "tool")
            warning = None
            if tool == "run_command":
                from agent.approval import command_risk_warning

                warning = command_risk_warning(
                    str(pending.tool_call.get("arguments", {}).get("command", ""))
                )

            self._set_input_mode(
                InputMode.APPROVAL,
                "Click Approve or Deny below",
                approval_tool=tool,
                approval_warning=warning,
            )

            return True

        if pending.kind == "ask_user":

            question = str(pending.tool_call.get("arguments", {}).get("question", ""))

            self._set_input_mode(InputMode.QUESTION, question or "Type your answer…")

            return True

        return False


    def _on_worker_done(self) -> None:

        self._agent_worker = None

        self.memory.cancel_event = None

        self.query_one("#footer-bar", Static).update(self._footer_text())

        goal = self.memory.session_goal

        if goal is not None and goal.state.value in {"Blocked", "BudgetLimited", "UsageLimited"}:

            self.query_one("#footer-bar", Static).update(

                f"Goal {goal.state.value} — press F7 or F5 to continue"

            )


        if self.memory.pending is None:
            self._persist_session()
        else:
            self._persist_session(force=True)


        if self._restore_pending_input_mode():

            self._apply_pending_profile_reload()
            return


        self._apply_pending_profile_reload()


        if self.exit_on_done and not self.interactive:

            self.exit()

            return


        self._set_input_mode(InputMode.GOAL, "Enter task… (Enter for newline)")


    def _restore_conversation(self, memory: TaskMemory) -> None:

        self.memory = memory

        self.task_title = memory.title or "New task"

        self.stats = stats_from_memory(memory)

        log = self.query_one("#activity-log", RichLog)

        log.clear()

        for line in interleave_turns(memory, model=self.model):

            log.write(line)

        self._update_header()

        self._update_goal_bar()

        if self._restore_pending_input_mode():

            return

        self._set_input_mode(InputMode.GOAL, "Enter task… (Enter for newline)")


    def _apply_model(self, model: str) -> None:

        self.model = model

        self.agent.llm.model = model

        self._update_header()

        self._update_meta_line()

        self.notify(f"Model: {self.model}")


    def _apply_prompt_profile(self, profile: str | None, *, reload_only: bool = False) -> None:
        from agent.loop import _latest_user_goal, _refresh_system_prompt

        if not reload_only:
            self.memory.prompt_profile = profile
        goal = _latest_user_goal(self.memory) or self.initial_goal
        _refresh_system_prompt(self.memory, self.agent.registry, goal=goal)
        save_session(self.memory)
        self._update_header()
        self._update_meta_line()
        label = self.memory.prompt_profile or "default"
        if not reload_only:
            self.notify(f"Prompt profile: {label}")


    def _start_fresh_conversation(self) -> None:

        self._agent_worker = None

        self.memory = TaskMemory(session_id=create_session("New task"))

        self.stats = SessionStats()

        self.task_title = "New task"

        self.query_one("#activity-log", RichLog).clear()

        self._update_header()

        self._set_input_mode(InputMode.GOAL, "Enter task… (Enter for newline)")

        self._update_goal_bar()

        self._show_welcome()

        self.notify("New conversation started")


    def _resume_after_interaction(self) -> None:
        self.query_one("#prompt-input", PromptTextArea).clear()
        self._set_input_mode(InputMode.GOAL, "Running...")
        self._begin_worker("", resume=True)


    def _handle_prompt_submit(self) -> None:

        value = self.query_one("#prompt-input", PromptTextArea).text.strip()

        if not value:

            return

        if self.input_mode == InputMode.APPROVAL:
            return

        if self.input_mode == InputMode.QUESTION:

            apply_answer(self.memory, value)

            self._resume_after_interaction()

            return


        if value.lower() in {"exit", "quit"} and self.interactive:

            self.exit()

            return


        handled, run_prompt = self._handle_slash_command(value)
        if handled:
            self.query_one("#prompt-input", PromptTextArea).clear()
            if run_prompt:
                self._start_turn(run_prompt)
            return

        handled, run_prompt = self._handle_goal_command(value)

        if handled:

            self.query_one("#prompt-input", PromptTextArea).clear()

            if run_prompt:

                self._start_turn(run_prompt)

            return


        if self._is_task_active():

            return


        self.query_one("#prompt-input", PromptTextArea).clear()

        self._start_turn(value)


    @on(Button.Pressed, "#btn-copy-error")
    def on_copy_error_pressed(self) -> None:
        content = self.query_one("#error-detail", TextArea).text.strip()
        if not content:
            return
        self.copy_to_clipboard(content)
        self.notify("Error copied to clipboard")


    @on(Button.Pressed, "#btn-send")
    def on_send_pressed(self) -> None:
        self._handle_prompt_submit()


    @on(Button.Pressed, "#btn-approve")
    def on_approve_pressed(self) -> None:
        if self.input_mode != InputMode.APPROVAL or self._is_task_active():
            return
        apply_approval(self.memory, True)
        self._resume_after_interaction()


    @on(Button.Pressed, "#btn-deny")
    def on_deny_pressed(self) -> None:
        if self.input_mode != InputMode.APPROVAL or self._is_task_active():
            return
        apply_approval(self.memory, False)
        self._resume_after_interaction()

    def action_attach_files(self) -> None:
        if self._is_task_active():
            self.notify("Cannot attach while a task is running.", severity="warning")
            return

        def on_result(result: AttachFilesResult | None) -> None:
            if result is None:
                return
            handled, run_prompt = self._attach_paths(result.paths, parse=result.parse)
            if handled and run_prompt:
                self._start_turn(run_prompt)

        self.push_screen(AttachFilesScreen(), on_result)

    def action_list_attachments(self) -> None:
        if self._is_task_active():
            self.notify("Cannot list attachments while a task is running.", severity="warning")
            return
        self._list_attachments()

    def action_goal_menu(self) -> None:
        if self._is_task_active():
            self.notify("Cannot change goal while a task is running.", severity="warning")
            return
        from agent.goal.commands import format_goal_status

        has_goal = self.memory.session_goal is not None
        status = format_goal_status(self.memory.session_goal)

        def on_result(result: GoalMenuResult | None) -> None:
            if result is None:
                return
            run_prompt = self._run_goal_action(result.action, description=result.description)
            if run_prompt:
                self._start_turn(run_prompt)

        self.push_screen(GoalMenuScreen(has_goal=has_goal, status_text=status), on_result)

    def action_goal_pause(self) -> None:
        if self._is_task_active():
            return
        self._run_goal_action("pause")

    def action_goal_resume(self) -> None:
        if self._is_task_active():
            return
        self._run_goal_action("resume")

    def action_schedule_menu(self) -> None:
        if self._is_task_active():
            self.notify("Cannot manage schedules while a task is running.", severity="warning")
            return

        if isinstance(self.screen, ScheduleMenuScreen):
            self.screen.dismiss(None)
            return

        def on_result(result: ScheduleMenuResult | None) -> None:
            if result is None:
                return
            if result.action == "run_once" and result.job_id:
                self._run_schedule_once(result.job_id)
            elif result.action == "agent_create" and result.agent_prompt:
                self._start_turn(result.agent_prompt)

        self.push_screen(ScheduleMenuScreen(), on_result)

    def action_kb_menu(self) -> None:
        if self._is_task_active():
            self.notify("Cannot manage knowledge base while a task is running.", severity="warning")
            return

        if isinstance(self.screen, KbMenuScreen):
            self.screen.dismiss(None)
            return

        def on_result(result: KbMenuResult | None) -> None:
            if result is None:
                return
            if result.action == "ask_agent" and result.agent_prompt:
                self._start_turn(result.agent_prompt)

        self.push_screen(KbMenuScreen(), on_result)

    def action_skills_menu(self) -> None:
        if self._is_task_active():
            self.notify("Cannot manage skills while a task is running.", severity="warning")
            return
        if isinstance(self.screen, SkillMenuScreen):
            self.screen.dismiss(None)
            return

        def on_result(result: SkillMenuResult | None) -> None:
            if result is None:
                return
            if result.action == "ask_agent" and result.agent_prompt:
                self._start_turn(result.agent_prompt)

        self.push_screen(SkillMenuScreen(), on_result)

    def action_memory_menu(self) -> None:
        if self._is_task_active():
            self.notify("Cannot manage memory while a task is running.", severity="warning")
            return
        if isinstance(self.screen, MemoryMenuScreen):
            self.screen.dismiss(None)
            return

        def on_result(result: MemoryMenuResult | None) -> None:
            if result is None:
                return
            if result.action == "ask_agent" and result.agent_prompt:
                self._start_turn(result.agent_prompt)

        self.push_screen(MemoryMenuScreen(), on_result)

    def action_plugins_menu(self) -> None:
        if self._is_task_active():
            self.notify("Cannot manage plugins while a task is running.", severity="warning")
            return
        if isinstance(self.screen, PluginsMenuScreen):
            self.screen.dismiss(None)
            return

        def on_result(result: PluginsMenuResult | None) -> None:
            if result is None:
                return
            if result.action == "ask_agent" and result.agent_prompt:
                self._start_turn(result.agent_prompt)

        self.push_screen(PluginsMenuScreen(), on_result)

    def action_dashboard_url(self) -> None:
        from agent.config import get_settings

        settings = get_settings()
        url = f"http://{settings.dashboard_api_host}:{settings.dashboard_api_port}/"
        if not settings.dashboard_enabled:
            self.notify("Set DASHBOARD_ENABLED=true and run: agent dashboard serve", severity="warning")
        self.notify(f"Dashboard: {url}", title="Operations panel", timeout=8)

    def action_trace_replay(self) -> None:
        if self._is_task_active():
            self.notify("Cannot replay traces while a task is running.", severity="warning")
            return
        self.push_screen(TraceReplayScreen(), lambda _result: None)

    @work(thread=True)
    def _run_schedule_once(self, job_id: str) -> None:
        try:
            from agent.schedule.service import run_once

            run_once(job_id)
        except Exception as exc:  # noqa: BLE001 - surfaced to caller
            self.call_from_thread(
                self.notify,
                f"Schedule run failed: {exc}",
                severity="error",
            )
            return
        self.call_from_thread(
            self.notify,
            f"Job {job_id} finished.",
            severity="information",
        )

    def action_request_interrupt(self) -> None:
        screen = self.screen
        if isinstance(screen, ModalScreen) and screen is not self:
            if hasattr(screen, "action_close_modal"):
                screen.action_close_modal()
            else:
                screen.dismiss(None)
            return

        if (
            not self._is_task_active()
            and self.memory.pending is not None
            and self.memory.pending.kind == "approval"
        ):
            self.notify(
                "Task paused for approval — use Approve or Deny below",
                severity="warning",
            )
            return

        if not self._is_task_active():
            return

        self._ensure_cancel_event().set()

        self.query_one("#footer-bar", Static).update(
            "Stopping after current tool… (Esc)"
        )

        self.notify("Interrupt requested", severity="information")


    def action_pick_model(self) -> None:

        if self._is_task_active():

            self.notify("Cannot switch model while a task is running.", severity="warning")

            return


        def on_result(model: str | None) -> None:

            if model:

                self._apply_model(model)


        self.push_screen(
            ModelSelectScreen(self.available_models, self.model),
            on_result,
        )

    def action_pick_workspace(self) -> None:
        if self._is_task_active():
            self.notify("Cannot switch workspace while a task is running.", severity="warning")
            return

        settings = get_settings()
        current = str(settings.resolve_workspace())

        def on_result(path: str | None) -> None:
            if not path:
                return
            try:
                update_settings({"workspace_root": path})
                reset_settings()
            except ValueError as exc:
                self.notify(str(exc), severity="error")
                return
            self.query_one("#meta-line", Static).update(self._meta_line_text())
            self.notify(f"Workspace: {get_settings().resolve_workspace()}", severity="information")

        self.push_screen(
            WorkspaceSelectScreen(current, get_recent_workspaces()),
            on_result,
        )

    def action_pick_prompt_profile(self) -> None:
        if self._is_task_active():
            self.notify("Cannot switch profile while a task is running.", severity="warning")
            return

        from agent.config import get_settings
        from agent.prompts.profiles import list_prompt_profiles

        if not get_settings().prompt_profiles_enabled:
            self.notify("Prompt profiles are disabled (PROMPT_PROFILES_ENABLED=false).", severity="warning")
            return

        def on_result(profile: str | None) -> None:
            self._apply_prompt_profile(profile)

        self.push_screen(
            PromptProfileSelectScreen(list_prompt_profiles(), self.memory.prompt_profile),
            on_result,
        )


    def action_pick_conversation(self) -> None:

        if self._is_task_active():

            self.notify("Cannot switch chats while a task is running.", severity="warning")

            return


        def on_result(result: str | None) -> None:

            if result is None:

                if self.memory.session_id and load_session(self.memory.session_id) is None:
                    self._start_fresh_conversation()
                return

            if result == NEW_CONVERSATION:

                self._persist_session()

                self._start_fresh_conversation()

                return

            loaded = load_session(result)

            if loaded is None:

                self.notify("Conversation not found.", severity="error")

                return

            self._restore_conversation(loaded)

            self.notify(f"Switched: {loaded.title or result[:8]}")


        self.push_screen(

            ConversationPickerScreen(self.memory.session_id),

            on_result,

        )


    def action_new_conversation(self) -> None:

        if self._is_task_active():

            self.notify("Cannot start a new chat while a task is running.", severity="warning")

            return

        self._persist_session()

        self._start_fresh_conversation()


    def action_quit(self) -> None:

        self._persist_session()

        self.exit()




def run_agent_tui(

    agent: AgentLoop,

    *,

    goal: str | None = None,

    memory: TaskMemory | None = None,

    interactive: bool = True,

    exit_on_done: bool = False,

    models: list[str] | None = None,

) -> TaskMemory:

    app = AgentTuiApp(

        agent,

        memory=memory,

        initial_goal=goal,

        interactive=interactive,

        exit_on_done=exit_on_done,

        models=models,

    )

    app.run()

    return app.memory


