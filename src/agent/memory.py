from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import threading

from agent.ingest.inbox import Attachment

if TYPE_CHECKING:
    from agent.multi.bus import AgentMessageBus

    from agent.goal.models import SessionGoal

AgentEventType = Literal[
    "thought",
    "thought_delta",
    "tool_call",
    "tool_result",
    "tool_output",
    "final",
    "error",
    "step_limit",
    "status",
    "plan",
    "approval_required",
    "user_question",
    "usage",
    "goal_status",
    "goal_resume",
    "skill_created",
    "skill_proposed",
    "skill_proposal_dismissed",
    "subagent_start",
    "subagent_step",
    "subagent_done",
    "interrupted",
    "checkpoint",
    "observe",
    "reflect",
    "replan",
    "plan_progress",
]

EPHEMERAL_EVENT_TYPES = frozenset({
    "status",
    "thought_delta",
    "usage",
    "checkpoint",
    "tool_output",
})

PLACEHOLDER_TITLES = frozenset({
    "",
    "new task",
    "new chat",
    "untitled",
    "新建任务",
    "新任务",
    "新对话",
    "未命名",
})


def is_placeholder_title(title: str | None) -> bool:
    if title is None:
        return True
    return title.strip().lower() in PLACEHOLDER_TITLES


def title_from_user_text(content: str, *, max_len: int = 40) -> str | None:
    text = content.strip().split("\n", 1)[0].strip()
    if not text:
        return None
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


# Marker for agent-injected user turns (nudges, gate instructions). Structural, so newly
# added nudges are hidden from the UI history without touching the text sniffing below.
INTERNAL_TURN_PREFIX = "[agent-internal] "


def is_internal_user_message(content: str | None) -> bool:
    """True for agent-injected user turns (goal/plan nudges) — hide in UI history."""
    text = (content or "").strip()
    if not text:
        return False
    if text.startswith(INTERNAL_TURN_PREFIX.strip()):
        return True
    if text.startswith("[Goal continuation]"):
        return True
    if text.startswith("Focus on the CURRENT plan step only:"):
        return True
    if text.startswith("Consider delegating with sub-agents:") or text.startswith(
        "建议用子 Agent 分工："
    ):
        return True
    if "Continue remaining work. Call update_goal(status=\"complete\")" in text:
        return True
    if "Continue the task using tools until it is fully complete." in text:
        return True
    if "but never verified the result" in text:
        return True
    if "but the verification run reported failures" in text:
        return True
    if "Verification was run for the changes in" in text:
        return True
    if text.startswith("[stuck]") or text.startswith("[卡住]"):
        return True
    # Legacy sessions: review/gate nudges were stored without the marker.
    if text.startswith("An independent review of ") and "found problems before delivery" in text:
        return True
    return False


@dataclass
class PendingInteraction:
    kind: Literal["approval", "ask_user", "skill_proposal", "step_limit"]
    tool_call: dict[str, Any]
    step: int
    assistant_content: str | None = None
    remaining_calls: list[dict[str, Any]] = field(default_factory=list)
    approved: bool | None = None
    answer: str | None = None


@dataclass
class AgentEvent:
    type: AgentEventType
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskMemory:
    messages: list[dict[str, Any]] = field(default_factory=list)
    events: list[AgentEvent] = field(default_factory=list)
    tool_failures: dict[str, int] = field(default_factory=dict)
    subtasks: list[str] = field(default_factory=list)
    plan_nodes: list[Any] = field(default_factory=list)
    plan_reasoning: str = ""
    plan_total_steps: int = 0
    plan_deferred: bool = False
    plan_mode_turn: bool = False
    consecutive_thought_only_steps: int = 0
    # --- Stuck detection (see agent.loop._maybe_report_stuck) ---
    stuck_steps: int = 0
    stuck_reports: int = 0
    stuck_aborted: bool = False
    last_step_tool_names: list[str] = field(default_factory=list)
    reflection_snippet: str = ""
    last_observation: str = ""
    last_reflection: str = ""
    loop_phase: str = "act"
    replan_count: int = 0
    last_full_replan_step: int = 0
    rag_synced: bool = False
    session_id: str | None = None
    title: str | None = None
    pending: PendingInteraction | None = None
    resume_step: int = 1
    loaded_skills: list[str] = field(default_factory=list)
    skill_saved: str | None = None
    session_goal: SessionGoal | None = None
    subagent_depth: int = 0
    message_bus: AgentMessageBus | None = None
    current_subagent_run_id: str | None = None
    subagent_agent_id: str | None = None
    subagent_role: str | None = None
    recent_subagent_run: dict[str, Any] | None = None
    last_arbitration_text: str | None = None
    active_model: str | None = None
    approval_callback: Any = None
    ask_user_callback: Any = None
    subagent_event_sink: Any = None
    tool_output_sink: Any = None
    trusted_tools: set[str] = field(default_factory=set)
    trust_non_whitelist_commands: bool = False
    read_file_paths: set[str] = field(default_factory=set)
    # --- Delivery evidence (see agent.delivery) ---
    files_changed: set[str] = field(default_factory=set)
    # --- Pre-edit snapshots for undo (see agent.file_snapshots) ---
    file_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    verification_passed: bool = False
    verification_attempted: bool = False
    verification_detail: str = ""
    delivery_gate_blocks: int = 0
    delivery_gate_ran_auto_verify: bool = False
    delivery_gate_reviewed: bool = False
    # Provenance audit (fabricated ids/URLs) blocks at most once; the second
    # attempt ships with a system-generated caveat instead of looping forever.
    provenance_blocked: bool = False
    # Machine-generated summary of the last provenance audit ("3 of 12 ids in
    # a.csv untraced"), handed to the delivery reviewer as hard evidence.
    provenance_summary: str = ""
    budget_warned: bool = False
    budget_downgraded: bool = False
    budget_stopped: bool = False
    browser_session_id: str | None = None
    cancel_event: Any = None
    trace_run_id: str | None = None
    saved_message_count: int = 0
    saved_event_count: int = 0
    mcp_errors: list[str] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)
    last_recall_goal: str = ""
    recall_context_cache: str = ""
    prompt_profile: str | None = None
    client_context: dict[str, Any] | None = None
    client_locale: str = "en"
    output_format: str | None = None
    execution_profile: Any | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    llm_view: list[dict[str, Any]] | None = None
    llm_view_source_len: int = 0
    llm_view_step: int = -1

    def record_event(self, event: AgentEvent) -> None:
        with self._lock:
            self.events.append(event)
            self._compact_events_locked()
        # Structured JSONL mirror for run diagnostics (fire-and-forget).
        if self.session_id and not getattr(self, "_run_log_muted", False):
            from agent.run_log import record_event as _log_event

            _log_event(self.session_id, event)

    def record_events(self, events: list[AgentEvent]) -> None:
        if not events:
            return
        with self._lock:
            self.events.extend(events)
            self._compact_events_locked()
        # Mirror the batch too (e.g. sub-agent buffers), same filtering rules.
        if self.session_id and not getattr(self, "_run_log_muted", False):
            from agent.run_log import record_event as _log_event

            for event in events:
                _log_event(self.session_id, event)

    def trust_tool(self, tool_name: str) -> None:
        if not tool_name:
            return
        self.trusted_tools.add(tool_name)

    @staticmethod
    def normalize_file_path(path: str) -> str:
        return path.replace("\\", "/").strip().lstrip("./")

    def mark_file_read(self, path: str) -> None:
        normalized = self.normalize_file_path(path)
        if normalized:
            self.read_file_paths.add(normalized)

    def mark_file_changed(self, path: str) -> None:
        normalized = self.normalize_file_path(path)
        if normalized:
            self.files_changed.add(normalized)

    def record_file_snapshot(
        self, path: str, *, backup_path: str | None, existed: bool
    ) -> None:
        normalized = self.normalize_file_path(path)
        if not normalized:
            return
        self.file_snapshots[normalized] = {
            "backup": backup_path,
            "existed": bool(existed),
        }

    def latest_file_snapshot(self, path: str) -> dict[str, Any] | None:
        return self.file_snapshots.get(self.normalize_file_path(path))

    def drop_file_snapshot(self, path: str) -> None:
        self.file_snapshots.pop(self.normalize_file_path(path), None)

    def record_verification(self, *, passed: bool, detail: str = "") -> None:
        self.verification_attempted = True
        if passed:
            self.verification_passed = True
        if detail:
            self.verification_detail = detail[:400]

    def has_unverified_changes(self) -> bool:
        """True when files were modified this session but no verification passed."""
        return bool(self.files_changed) and not self.verification_passed

    def file_was_read(self, path: str) -> bool:
        normalized = self.normalize_file_path(path)
        return bool(normalized) and normalized in self.read_file_paths

    def emit_tool_output(self, content: str, *, tool: str = "run_command", step: int | None = None) -> None:
        if not content:
            return
        metadata: dict[str, Any] = {"tool": tool, "phase": "tool_stdout"}
        if step is not None:
            metadata["step"] = step
        event = AgentEvent(type="tool_output", content=content, metadata=metadata)
        sink = self.tool_output_sink
        if callable(sink):
            sink(event)
        else:
            self.record_event(event)

    def _compact_events_locked(self) -> None:
        from agent.config import get_settings

        limit = int(get_settings().session_events_soft_limit or 0)
        if limit <= 0 or len(self.events) <= limit:
            return
        overflow = len(self.events) - limit
        dropped = 0
        rebuilt: list[AgentEvent] = []
        for event in self.events:
            if event.type in EPHEMERAL_EVENT_TYPES and dropped < overflow:
                dropped += 1
                continue
            rebuilt.append(event)
        self.events = rebuilt

    def invalidate_llm_view(self) -> None:
        self.llm_view = None
        self.llm_view_source_len = 0
        self.llm_view_step = -1

    def add_user_message(self, content: str, *, internal: bool = False) -> None:
        """Append a user turn. ``internal`` marks agent-injected instructions.

        Internal turns still reach the model (with a visible marker) but are hidden
        from the UI conversation history — they are not something the user said.
        """
        text = str(content)
        if internal and not text.startswith(INTERNAL_TURN_PREFIX):
            text = INTERNAL_TURN_PREFIX + text
        self.messages.append({"role": "user", "content": text})
        self.maybe_update_title_from_user(text)

    def maybe_update_title_from_user(self, content: str) -> None:
        """Set session title from the first real user message when still a placeholder."""
        if is_internal_user_message(content):
            return
        if not is_placeholder_title(self.title):
            return
        derived = title_from_user_text(content)
        if derived:
            self.title = derived

    def add_assistant_message(
        self,
        content: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
    ) -> None:
        if tool_calls:
            message: dict[str, Any] = {
                "role": "assistant",
                "content": content if content else None,
                "tool_calls": [
                    {
                        "id": call["id"] or f"call_{index}",
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": _stringify_arguments(call["arguments"]),
                        },
                    }
                    for index, call in enumerate(tool_calls)
                ],
            }
        else:
            message = {"role": "assistant", "content": content or ""}
        self.messages.append(message)

    def add_tool_result(self, tool_call_id: str, name: str, output: str) -> None:
        self.messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "name": name,
                "content": output,
            }
        )

    def add_plan(self, subtasks: list[str]) -> None:
        self.subtasks = subtasks
        self.plan_total_steps = len(subtasks)
        from agent.reasoning.plan import build_linear_plan_user_message

        plan_text = build_linear_plan_user_message(subtasks)
        self.messages.append({"role": "assistant", "content": plan_text.strip()})

    def add_dag_plan(self, *, reasoning: str, nodes: list[Any]) -> None:
        from agent.reasoning.plan import PlanResult, build_dag_plan_user_message, nodes_to_subtasks

        self.plan_nodes = nodes
        self.plan_reasoning = reasoning
        self.subtasks = nodes_to_subtasks(nodes)
        self.plan_total_steps = len(nodes)
        plan_text = build_dag_plan_user_message(PlanResult(reasoning=reasoning, nodes=nodes), nodes)
        self.messages.append({"role": "assistant", "content": plan_text.strip()})

    def sync_plan_progress_message(self) -> None:
        if not self.subtasks and not self.plan_nodes:
            if self.plan_total_steps <= 0:
                return
            total = self.plan_total_steps
            text = f"Plan progress ({total}/{total} done). All steps complete."
        elif self.subtasks:
            total = self.plan_total_steps or len(self.subtasks)
            done = max(0, total - len(self.subtasks))
            current = self.subtasks[0]
            text = f"Plan progress ({done}/{total} done). Current step: {current}"
        else:
            total = self.plan_total_steps or len(self.plan_nodes)
            done = sum(
                1 for n in self.plan_nodes if getattr(n, "status", "") in {"done", "skipped"}
            )
            from agent.reasoning.plan import active_nodes

            active = active_nodes(self.plan_nodes)
            current = active[0].task if active else "none"
            text = f"Plan progress ({done}/{total} done). Current node: {current}"
        for msg in reversed(self.messages):
            if msg.get("role") == "assistant" and str(msg.get("content", "")).startswith(
                "Plan progress"
            ):
                msg["content"] = text
                self.invalidate_llm_view()
                return
        self.messages.append({"role": "assistant", "content": text})
        self.invalidate_llm_view()

    def get_final_answer(self) -> str | None:
        for event in reversed(self.events):
            if event.type == "final":
                return event.content
        return None

    def infer_final_answer(self) -> str | None:
        """Best-effort final text: explicit final event, else last assistant/thought."""
        final = self.get_final_answer()
        if final and final.strip():
            return final.strip()
        for message in reversed(self.messages):
            if message.get("role") != "assistant":
                continue
            text = message.get("content")
            if isinstance(text, str) and text.strip():
                return text.strip()
        for event in reversed(self.events):
            if event.type == "thought" and event.content.strip():
                return event.content.strip()
        return None

    def record_tool_failure(self, fingerprint: str) -> None:
        self.tool_failures[fingerprint] = self.tool_failures.get(fingerprint, 0) + 1

    def reset_ephemeral_context(self) -> None:
        """Clear cached recall/observation state for a fresh conversation turn."""
        self.recall_context_cache = ""
        self.last_recall_goal = ""
        self.last_observation = ""
        self.reflection_snippet = ""
        self.last_reflection = ""
        self.consecutive_thought_only_steps = 0
        self.invalidate_llm_view()

    def clear_tool_failure(self, fingerprint: str) -> None:
        self.tool_failures.pop(fingerprint, None)

    def is_tool_blocked(self, fingerprint: str) -> bool:
        return self.tool_failures.get(fingerprint, 0) >= 2


def _stringify_arguments(arguments: Any) -> str:
    import json

    if isinstance(arguments, str):
        return arguments
    return json.dumps(arguments, ensure_ascii=False)
