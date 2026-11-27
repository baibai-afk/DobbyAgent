from __future__ import annotations
import logging


import json
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

from agent.approval import is_ask_user, requires_approval
from agent.tools.ask_user import normalize_ask_user_arguments, summarize_ask_user_arguments
from agent.config import get_settings
from agent.context import compress_messages_for_memory
from agent.goal.integration import (
    record_tool_blocker,
    record_usage_tokens,
    update_goal_tokens,
)
from agent.goal.models import GoalState
from agent.interaction import clear_pending
from agent.llm import LLMClient
from agent.memory import AgentEvent, PendingInteraction, TaskMemory
from agent.planner import run_planning_outcome, should_plan
from agent.task_complexity import (
    apply_task_complexity,
    effective_bool,
    effective_max_steps,
)
from agent.prompts import build_system_prompt
from agent.tool_batch import collect_parallel_batch
from agent.tool_runner import ApprovalCallback, ExecutedToolCall, execute_tool_calls
from agent.registry_factory import build_agent_registry
from agent.routing.model_router import pick_model
from agent.skills.creator import draft_auto_skill, maybe_auto_create_skill
from agent.tools.base import ToolRegistry, ToolResult
from agent.tools.schema_selector import select_tool_names
from agent.tools.skills import maybe_auto_load_skill
from agent.trace.store import start_run_trace, write_run_event
from agent.i18n.messages import agent_msg, locale_from_mem

# Providers occasionally answer with a completely empty completion (no text and
# no tool call). Ending the run on the first one made subagents look like they
# "return nothing" whenever the upstream hiccuped, so retry a couple of times
# with a short corrective nudge before giving up.
_EMPTY_RESPONSE_RETRIES = 2

_EMPTY_RETRY_NUDGE = (
    "Your previous reply was empty. Respond now: either call one of the available "
    "tools, or answer directly with the final conclusion."
)


def _is_empty_completion(response: dict[str, Any] | None) -> bool:
    """True when the model produced neither tool calls nor visible text."""
    if not isinstance(response, dict):
        return True
    if response.get("tool_calls"):
        return False
    return not str(response.get("content") or "").strip()


def _merge_usage(total: dict[str, Any], extra: dict[str, Any]) -> None:
    """Accumulate token usage across retried attempts of the same step."""
    for key, value in (extra or {}).items():
        if isinstance(value, bool):
            total[key] = value
        elif isinstance(value, (int, float)):
            total[key] = (total.get(key) or 0) + value
        elif key not in total:
            total[key] = value

FINISH_TOOL = "finish_task"
COMPLETE_PLAN_STEP_TOOL = "complete_plan_step"
TERMINAL_TOOLS = frozenset({FINISH_TOOL, COMPLETE_PLAN_STEP_TOOL})

# How many times the delivery gate may bounce finish_task before letting it through
# (with an explicit "unverified" caveat appended to the final answer).
DELIVERY_GATE_MAX_BLOCKS = 2


def _guard_input(mem: TaskMemory, goal: str) -> AgentEvent | None:
    settings = get_settings()
    if not settings.guardrails_enabled or not settings.guardrails_block_input:
        return None
    from agent.security.audit import log_guardrail_block
    from agent.security.guardrails import check_input

    result = check_input(goal)
    if result.allowed:
        return None
    log_guardrail_block(layer=result.layer, reason=result.reason, session_id=mem.session_id)

    return AgentEvent(
        type="error",
        content=agent_msg("guardrail_blocked", locale_from_mem(mem), reason=result.reason),
        metadata={},
    )


# Step labelling, gating decisions and text-answer handling live in their own
# module (agent/loop_support.py); re-exported so `agent.loop.<name>` still works.
from agent.loop_support import (  # noqa: E402, F401 - re-export shim, kept after the constants on purpose
    _final_content,
    _iter_steps,
    _profile_score,
    _step_label,
    _step_status_metadata,
    _step_status_content,
    _recent_tool_names,
    _SIMPLE_QA_HINTS,
    _looks_like_simple_qa,
    _is_cancelled,
    _was_interrupted,
    _step_had_failure,
    _should_refresh_last_user_message,
    _recall_include_l2,
    _step_failures,
    _should_finalize_task,
    _has_incomplete_work,
    _had_tool_activity,
    _should_continue_after_text,
    _plan_current_task,
    _latest_user_goal,
    _is_final_answer,
    _extract_final_answer,
    _has_pending_execution,
    _text_answer_body,
    _should_stop_with_goal,
)

# Progress nudges, stuck detection and system-prompt refresh live in
# agent/loop_nudges.py; re-exported so ``agent.loop.<name>`` keeps working.
from agent.loop_nudges import (  # noqa: E402, F401 - re-export shim
    STUCK_ABORT_STEPS,
    STUCK_REPORT_STEPS,
    STUCK_WARN_STEPS,
    _after_act_step,
    _delegation_hint_already_sent,
    _maybe_report_stuck,
    _refresh_system_prompt,
    _should_nudge_subagent_delegation,
    _stuck_nudge,
    _stuck_report_body,
)

# Step progression (plan/execution nudges, checkpoints, goal auto-resume) lives
# in agent/loop_steps.py; re-exported for `agent.loop.<name>` compatibility.
from agent.loop_steps import (  # noqa: E402, F401 - re-export shim
    _EXECUTION_NUDGE,
    _emit_text_as_final,
    _goal_auto_resume,
    _inject_execution_nudge,
    _inject_plan_nudge,
    _make_plan_progress_event,
    _maybe_continue_executing,
    _yield_checkpoint_helper,
)

logger = logging.getLogger(__name__)


class AgentLoop:
    def __init__(
        self,
        model: str | None = None,
        registry: ToolRegistry | None = None,
        max_steps: int | None = None,
        approval_callback: ApprovalCallback | None = None,
        ask_user_callback: Callable[[str], str | None] | None = None,
        *,
        subagent_mode: bool = False,
    ) -> None:
        settings = get_settings()
        self.llm = LLMClient(model=model)
        self.registry = registry or build_agent_registry()
        raw_max = settings.loop_max_steps() if max_steps is None else max_steps
        self.max_steps = int(raw_max)
        self.approval_callback = approval_callback
        self.ask_user_callback = ask_user_callback
        self.subagent_mode = subagent_mode

    def run(self, goal: str, memory: TaskMemory | None = None, *, resume: bool = False) -> TaskMemory:
        mem = memory or TaskMemory()
        for _ in self.run_stream(goal, mem, resume=resume):
            pass
        return mem

    def run_stream(
        self,
        goal: str,
        memory: TaskMemory | None = None,
        *,
        resume: bool = False,
        plan_mode: bool = False,
        goal_mode: bool = False,
    ) -> Iterator[AgentEvent]:
        mem = memory or TaskMemory()
        from agent.memory_system.idle_worker import maybe_run_idle_inference, touch_activity

        touch_activity()
        run_id = self._begin_trace(mem, goal)
        try:
            yield from self._stream_with_trace(
                mem, goal, resume=resume, run_id=run_id, plan_mode=plan_mode, goal_mode=goal_mode
            )
        finally:
            self._end_trace(run_id, mem)
            if not self.subagent_mode and mem.browser_session_id:
                from agent.browser.session import close_browser_session

                close_browser_session(mem.browser_session_id)
                mem.browser_session_id = None
            if not self.subagent_mode:
                maybe_run_idle_inference()

    def run_subagent_stream(
        self,
        goal: str,
        memory: TaskMemory,
        *,
        resume: bool = False,
    ) -> Iterator[AgentEvent]:
        run_id = memory.trace_run_id if get_settings().trace_enabled else None
        try:
            yield from self._stream_with_trace(memory, goal, resume=resume, run_id=run_id)
        finally:
            self._end_trace(run_id, memory)

    def _begin_trace(self, mem: TaskMemory, goal: str) -> str | None:
        settings = get_settings()
        if not settings.trace_enabled or self.subagent_mode:
            return None
        run_id = start_run_trace(
            session_id=mem.session_id,
            goal=goal,
            model=self.llm.model,
            kind="main",
        )
        mem.trace_run_id = run_id
        return run_id

    def _stream_with_trace(
        self,
        mem: TaskMemory,
        goal: str,
        *,
        resume: bool,
        run_id: str | None,
        plan_mode: bool = False,
        goal_mode: bool = False,
    ) -> Iterator[AgentEvent]:
        for event in self._run_stream_body(
            goal, mem, resume=resume, plan_mode=plan_mode, goal_mode=goal_mode
        ):
            if run_id is not None:
                write_run_event(run_id, event)
            yield event
        if not self.subagent_mode:
            for event in self._maybe_emit_skill_created(mem):
                if run_id is not None:
                    write_run_event(run_id, event)
                yield event

    def _end_trace(self, run_id: str | None, mem: TaskMemory) -> None:
        if run_id is None:
            return
        from agent.trace.store import finalize_run, infer_status

        finalize_run(run_id, mem, status=infer_status(mem))

    def _maybe_emit_skill_created(self, mem: TaskMemory) -> Iterator[AgentEvent]:
        if mem.pending is not None:
            return
        if mem.events and mem.events[-1].type == "interrupted":
            return

        settings = get_settings()
        if settings.skills_auto_create_confirm:
            draft = draft_auto_skill(mem, self.llm)
            if draft is None:
                return
            mem.pending = PendingInteraction(
                kind="skill_proposal",
                tool_call={
                    "name": draft.name,
                    "description": draft.description,
                    "body": draft.body,
                    "keywords": draft.keywords or "",
                },
                step=mem.resume_step or 1,
            )
            event = AgentEvent(
                type="skill_proposed",
                content=agent_msg("skill_proposed", locale_from_mem(mem), name=draft.name),
                metadata={
                    "name": draft.name,
                    "description": draft.description,
                    "body": draft.body,
                    "keywords": draft.keywords or "",
                },
            )
            mem.record_event(event)
            yield event
            return
        event = maybe_auto_create_skill(mem, self.llm)
        if event is None:
            return
        mem.record_event(event)
        yield event

    def _effective_max_steps(self, mem: TaskMemory) -> int:
        if self.max_steps <= 0:
            return self.max_steps
        plan_len = 0
        if mem.subtasks or mem.plan_nodes:
            plan_len = mem.plan_total_steps or len(mem.subtasks) or len(mem.plan_nodes)
        return effective_max_steps(mem, self.max_steps, plan_len=plan_len)

    def _emit_plan_events(
        self,
        mem: TaskMemory,
        goal: str,
        *,
        plan_mode: bool = False,
        goal_mode: bool = False,
    ) -> Iterator[AgentEvent]:

        user_plan_ui = plan_mode or goal_mode

        plan_status = AgentEvent(
            type="status",
            content=agent_msg("planning", locale_from_mem(mem)),
            metadata={"phase": "planning"},
        )
        mem.record_event(plan_status)
        yield plan_status
        outcome = run_planning_outcome(goal, self.llm)
        if outcome.needs_clarification and outcome.questions:
            clarify_event = AgentEvent(
                type="status",
                content=agent_msg(
                    "plan_needs_clarification",
                    locale_from_mem(mem),
                    questions="\n".join(f"- {q}" for q in outcome.questions),
                ),
                metadata={"phase": "plan_clarify", "questions": outcome.questions},
            )
            mem.record_event(clarify_event)
            yield clarify_event
            return
        if outcome.dag is not None:
            dag_result = outcome.dag
            mem.add_dag_plan(
                reasoning=dag_result.reasoning,
                nodes=dag_result.nodes,
            )
            plan_content = "\n".join(
                f"{node.id}: {node.task}" for node in dag_result.nodes
            )
            event = AgentEvent(
                type="plan",
                content=plan_content,
                metadata={
                    "subtasks": mem.subtasks,
                    "plan_nodes": [n.to_dict() for n in dag_result.nodes],
                    "reasoning": dag_result.reasoning,
                    "forced": user_plan_ui,
                },
            )
            mem.record_event(event)
            yield event
            if mem.messages and mem.messages[0].get("role") == "system":
                _refresh_system_prompt(mem, self.registry, goal=goal)
        elif outcome.subtasks:
            subtasks = outcome.subtasks
            mem.add_plan(subtasks)
            plan_content = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(subtasks))
            event = AgentEvent(
                type="plan",
                content=plan_content,
                metadata={
                    "subtasks": subtasks,
                    "subtask_total": len(subtasks),
                    "completed_index": 0,
                    "forced": user_plan_ui,
                },
            )
            mem.record_event(event)
            yield event
            if mem.messages and mem.messages[0].get("role") == "system":
                _refresh_system_prompt(mem, self.registry, subtasks, goal=goal)

    def _maybe_emit_deferred_plan(
        self,
        mem: TaskMemory,
        goal: str,
    ) -> Iterator[AgentEvent]:
        if not mem.plan_deferred or mem.subtasks or mem.plan_nodes:
            return
        cleaned = goal.strip()
        if not cleaned:
            return
        mem.plan_deferred = False
        yield from self._emit_plan_events(mem, cleaned, plan_mode=mem.plan_mode_turn, goal_mode=False)
        if _is_cancelled(mem):
            return
        if mem.messages and mem.messages[0].get("role") == "system":
            _refresh_system_prompt(mem, self.registry, goal=cleaned)

    def _run_stream_body(
        self,
        goal: str,
        mem: TaskMemory,
        *,
        resume: bool,
        plan_mode: bool = False,
        goal_mode: bool = False,
    ) -> Iterator[AgentEvent]:
        mem.ask_user_callback = self.ask_user_callback
        mem.active_model = self.llm.model

        if resume and mem.pending:
            yield from self._resume_pending(mem)
            if mem.pending:
                return

        if not resume:
            stop = yield from self._init_new_run(
                goal, mem, plan_mode=plan_mode, goal_mode=goal_mode
            )
            if stop:
                return

        start_step = mem.resume_step
        if (mem.subtasks or mem.plan_nodes) and not mem.plan_total_steps:
            mem.plan_total_steps = len(mem.subtasks) or len(mem.plan_nodes)
        effective_max = self._effective_max_steps(mem)
        if (
            not self.subagent_mode
            and not _delegation_hint_already_sent(mem)
            and _should_nudge_subagent_delegation(mem, goal)
        ):
            hint_text = agent_msg("delegate_hint", locale_from_mem(mem))
            # Inject into the conversation too — a UI-only status event never reached the model.
            mem.add_user_message(hint_text, internal=True)
            hint = AgentEvent(
                type="status",
                content=hint_text,
                metadata={"phase": "delegate_hint", "step": start_step},
            )
            mem.record_event(hint)
            yield hint
            if self.registry is not None:
                _refresh_system_prompt(mem, self.registry, goal=goal)
        while True:
            last_step_error = False
            for step in _iter_steps(start_step, effective_max):
                action, last_step_error = yield from self._run_stream_step(
                    mem,
                    goal,
                    step,
                    start_step=start_step,
                    effective_max=effective_max,
                    last_step_error=last_step_error,
                )
                if action != "continue":
                    return
            yield from self._handle_step_limit(mem, effective_max)
            break

    def _init_new_run(
        self,
        goal: str,
        mem: TaskMemory,
        *,
        plan_mode: bool,
        goal_mode: bool,
    ) -> Iterator[bool]:
        """One-time setup for a fresh (non-resume) run.

        Returns ``True`` (via ``return``) when the caller must stop the run.
        """
        if self.subagent_mode:
            if self.registry is None:
                self.registry = build_agent_registry(mem)
            return False
        blocked = _guard_input(mem, goal)
        if blocked is not None:
            mem.record_event(blocked)
            yield blocked
            return True
        from agent.security.audit import log_session_start

        log_session_start(
            session_id=mem.session_id,
            goal=goal,
            run_id=mem.trace_run_id,
        )
        is_new_session = not mem.messages
        if self.registry is None:
            init_event = AgentEvent(
                type="status",
                content=agent_msg("init_workspace", locale_from_mem(mem)),
                metadata={"phase": "init"},
            )
            mem.record_event(init_event)
            yield init_event
            self.registry = build_agent_registry(mem)
        else:
            yield AgentEvent(
                type="status",
                content=agent_msg("continue_session", locale_from_mem(mem)),
                metadata={"phase": "continue"},
            )

        yield AgentEvent(
            type="status",
            content=agent_msg("prepare_memory", locale_from_mem(mem)),
            metadata={"phase": "memory"},
        )
        _prepare_memory(mem, goal, self.registry)
        if is_new_session:
            mem.reset_ephemeral_context()
        complexity_event = apply_task_complexity(
            mem,
            goal,
            plan_mode=plan_mode,
            goal_mode=goal_mode,
            is_new_session=is_new_session,
        )
        if complexity_event is not None:
            mem.record_event(complexity_event)
            yield complexity_event
        for err in mem.mcp_errors:
            mcp_event = AgentEvent(
                type="status",
                content=agent_msg("mcp_unavailable", locale_from_mem(mem), err=err),
                metadata={"mcp_error": True},
            )
            mem.record_event(mcp_event)
            yield mcp_event
        maybe_auto_load_skill(goal, mem)
        settings = get_settings()
        if (
            effective_bool(mem, "memory_auto_recall")
            or settings.rag_auto_recall
            or effective_bool(mem, "lessons_auto_recall")
            or settings.memory_tiered_recall_enabled
        ):
            recall_event = AgentEvent(
                type="status",
                content=agent_msg("recall_context", locale_from_mem(mem)),
                metadata={"phase": "recall"},
            )
            mem.record_event(recall_event)
            yield recall_event
        mem.subtasks = []
        mem.plan_nodes = []
        mem.plan_total_steps = 0
        mem.plan_reasoning = ""
        mem.plan_deferred = False
        mem.plan_mode_turn = False
        _refresh_system_prompt(mem, self.registry, goal=goal)

        if settings.rag_enabled and settings.rag_auto_index and not mem.rag_synced:
            from agent.rag.index import ensure_rag_index

            index_event = AgentEvent(
                type="status",
                content=agent_msg("rag_index", locale_from_mem(mem)),
                metadata={"phase": "rag_index"},
            )
            mem.record_event(index_event)
            yield index_event
            rag_stats = ensure_rag_index()
            mem.rag_synced = True
            if rag_stats is not None:
                added = int(rag_stats.get("added", 0))
                updated = int(rag_stats.get("updated", 0))
                if added or updated:
                    rag_event = AgentEvent(
                        type="status",
                        content=agent_msg(
                            "rag_updated",
                            locale_from_mem(mem),
                            added=added,
                            updated=updated,
                        ),
                        metadata={"rag_index": rag_stats},
                    )
                    mem.record_event(rag_event)
                    yield rag_event
            if _is_cancelled(mem):
                yield from self._emit_interrupted(mem, 0)
                return True

        profile = mem.execution_profile
        force_plan = plan_mode or (profile.force_plan if profile else False)
        wants_plan = force_plan or should_plan(goal)
        if wants_plan:
            mem.plan_mode_turn = plan_mode
            if force_plan:
                yield from self._emit_plan_events(
                    mem, goal, plan_mode=plan_mode, goal_mode=goal_mode
                )
                if _is_cancelled(mem):
                    yield from self._emit_interrupted(mem, 0)
                    return True
            else:
                mem.plan_deferred = True
        return False

    def _run_stream_step(
        self,
        mem: TaskMemory,
        goal: str,
        step: int,
        *,
        start_step: int,
        effective_max: int,
        last_step_error: bool,
    ) -> Iterator[tuple[str, bool]]:
        """Execute a single agent step.

        Returns ``(action, last_step_error)`` where ``action`` is either
        ``"continue"`` (proceed to the next step) or ``"stop"`` (end the run).
        """
        if _is_cancelled(mem):
            yield from self._emit_interrupted(mem, step)
            return "stop", False
        if mem.stuck_aborted:
            # A blocker report was already emitted — end the run cleanly.
            return "stop", False
        mem.resume_step = step
        # Budget is checked first: a session that is out of tokens must
        # not start another (expensive) step.
        yield from self._enforce_session_budget(mem, step)
        if mem.budget_stopped:
            yield from self._finalize_budget_stop(mem, step)
            return "stop", False
        settings = get_settings()
        if not effective_bool(mem, "paor_enabled"):
            if step > start_step and last_step_error:
                failures = _step_failures(mem, step - 1)
                mem.reflection_snippet = _build_step_reflection(
                    self.llm, mem=mem, step=step - 1, failures=failures
                )
                if mem.reflection_snippet and mem.messages and mem.messages[0].get("role") == "system":
                    _refresh_system_prompt(mem, self.registry, goal=goal)
            elif not last_step_error:
                mem.reflection_snippet = ""

        if settings.routing_enabled and not self.subagent_mode:
            prev_tools = [{"name": n} for n in mem.last_step_tool_names]
            self.llm.model = pick_model(
                step=step,
                tool_calls=prev_tools or None,
                last_error=last_step_error,
                session_goal=mem.session_goal,
                current_model=self.llm.model,
                complexity_score=_profile_score(mem),
                force_fast=mem.budget_downgraded,
            )
        status_meta = _step_status_metadata(mem, step, effective_max)
        status_content = _step_status_content(
            mem, step, effective_max, phase="act"
        )
        # UI-only: surfaces "calling model (step n/m)" on the live activity line.
        # Not persisted, so it never becomes a timeline row.
        status_event = AgentEvent(
            type="status",
            content=status_content,
            metadata={**status_meta, "transient": True},
        )
        yield status_event
        llm_messages = compress_messages_for_memory(
            mem.messages, step=step, memory=mem, llm=self.llm
        )
        tool_schemas = _tool_schemas_for_step(
            mem,
            goal=goal,
            step=step,
            registry=self.registry,
            subagent_mode=self.subagent_mode,
        )
        result = yield from self._call_model_step(mem, step, llm_messages, tool_schemas)
        if result is None:
            return "stop", False
        response, usage, cost, llm_ms_total = result

        if usage:
            usage_event = AgentEvent(
                type="usage",
                content="",
                metadata={
                    "step": step,
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                    "cost": cost,
                    "model": self.llm.model,
                    "llm_ms": llm_ms_total,
                },
            )
            mem.record_event(usage_event)
            yield usage_event
        completion_tokens = int(usage.get("completion_tokens", 0))
        if not self.subagent_mode:
            record_usage_tokens(mem, completion_tokens)
            update_goal_tokens(mem)

        content = response["content"].strip()
        tool_calls = response["tool_calls"]
        mem.last_step_tool_names = [str(c.get("name", "")) for c in tool_calls if c.get("name")]

        if tool_calls:
            mem.consecutive_thought_only_steps = 0
        elif content and _has_pending_execution(mem):
            mem.consecutive_thought_only_steps += 1
            if mem.consecutive_thought_only_steps >= 2:
                _inject_plan_nudge(mem, force=True)
        else:
            mem.consecutive_thought_only_steps = 0

        if _is_cancelled(mem):
            yield from self._emit_interrupted(mem, step)
            return "stop", False

        if content and tool_calls:
            # Reasoning alongside tool use stays in the thought channel.
            event = AgentEvent(type="thought", content=content, metadata={"step": step})
            mem.record_event(event)
            yield event

        action, last_step_error = yield from self._dispatch_model_output(
            mem, goal, step, content, tool_calls, last_step_error=last_step_error
        )
        return action, last_step_error

    def _call_model_step(
        self,
        mem: TaskMemory,
        step: int,
        llm_messages: list[dict[str, Any]],
        tool_schemas: list[dict[str, Any]],
    ) -> Iterator[tuple[dict[str, Any], dict[str, Any], float, int] | None]:
        """Call the LLM with empty-completion retries, aggregating usage.

        Returns ``(response, usage, cost, llm_ms)`` or ``None`` when the run
        must stop (cancelled or hard LLM failure).
        """
        try:
            if _is_cancelled(mem):
                yield from self._emit_interrupted(mem, step)
                return None
            attempts = 0
            usage_total: dict[str, Any] = {}
            cost_total = 0.0
            llm_ms_total = 0
            response: dict[str, Any] | None = None
            while True:
                llm_out: dict[str, Any] = {}
                yield from self._call_llm_with_progress(
                    mem,
                    step,
                    llm_messages,
                    tool_schemas,
                    llm_out,
                )
                if llm_out.get("cancelled"):
                    return None
                candidate = llm_out["response"]
                llm_ms_total += int(llm_out.get("llm_ms", 0) or 0)
                cost_total += float(candidate.get("cost", 0.0) or 0.0)
                _merge_usage(usage_total, candidate.get("usage") or {})
                response = candidate
                if (
                    not _is_empty_completion(candidate)
                    or attempts >= _EMPTY_RESPONSE_RETRIES
                ):
                    break
                # Providers occasionally return a completely empty
                # completion (no text, no tool call). Retrying it once
                # recovers the turn instead of ending it with nothing.
                attempts += 1
                yield AgentEvent(
                    type="status",
                    content=agent_msg(
                        "empty_response_retry",
                        locale_from_mem(mem),
                        attempt=attempts,
                    ),
                    metadata={"phase": "retry", "step": step, "transient": True},
                )
                llm_messages = [
                    *llm_messages,
                    {"role": "user", "content": _EMPTY_RETRY_NUDGE},
                ]
            if response is None:  # pragma: no cover - loop always assigns
                raise RuntimeError("Model returned no response.")
        except RuntimeError as exc:
            event = AgentEvent(type="error", content=str(exc), metadata={"step": step})
            mem.record_event(event)
            yield event
            return None
        return response, usage_total, cost_total, llm_ms_total

    def _dispatch_model_output(
        self,
        mem: TaskMemory,
        goal: str,
        step: int,
        content: str,
        tool_calls: list[dict[str, Any]],
        *,
        last_step_error: bool,
    ) -> Iterator[tuple[str, bool]]:
        """Route the model output: final answer, tool batch, text or empty.

        Returns ``(action, last_step_error)``.
        """
        if _is_final_answer(content) and not tool_calls:
            if _should_stop_with_goal(mem, complete=True):
                yield from _emit_text_as_final(
                    mem, step, content, via="fallback_text"
                )
                mem.add_assistant_message(content=content)
                return "stop", False
            # User-marked answer should be visible even while goal/plan continues.
            yield from _emit_text_as_final(
                mem, step, content, via="final_answer_while_active"
            )
            mem.add_assistant_message(content=content)
            if not self.subagent_mode and (yield from _goal_auto_resume(mem, self.registry, finish_called=False)):
                mem.resume_step = step + 1
                return "continue", last_step_error
            if not self.subagent_mode and (yield from _maybe_continue_executing(
                mem, step, goal, self.registry, self.llm, content=content
            )):
                last_step_error = yield from _after_act_step(
                    mem, step, goal, self.registry, self.llm, self
                )
                return "continue", last_step_error
            return "stop", False

        if tool_calls:
            terminal_call = next(
                (call for call in tool_calls if call["name"] in TERMINAL_TOOLS),
                None,
            )
            if terminal_call and len(tool_calls) == 1:
                paused = yield from self._handle_tool_batch(
                    mem, step, content, tool_calls, single_finish=True
                )
                if paused:
                    return "stop", False
                if _was_interrupted(mem):
                    return "stop", False
                if mem.events and mem.events[-1].type == "final":
                    return "stop", False
                yield from self._yield_checkpoint(mem, step)
                last_step_error = yield from _after_act_step(
                    mem, step, goal, self.registry, self.llm, self
                )
                return "continue", last_step_error

            paused = yield from self._handle_tool_batch(mem, step, content, tool_calls)
            if paused:
                return "stop", False
            if _was_interrupted(mem):
                return "stop", False
            if mem.events and mem.events[-1].type == "final":
                return "stop", False
            yield from self._yield_checkpoint(mem, step)
            last_step_error = yield from _after_act_step(
                mem, step, goal, self.registry, self.llm, self
            )
            return "continue", last_step_error

        if content:
            mem.add_assistant_message(content=content)
            if not self.subagent_mode and (yield from _goal_auto_resume(mem, self.registry, finish_called=False)):
                # Still working a goal — show this as thought, then continue.
                event = AgentEvent(type="thought", content=content, metadata={"step": step})
                mem.record_event(event)
                yield event
                mem.resume_step = step + 1
                yield from self._yield_checkpoint(mem, step)
                last_step_error = yield from _after_act_step(
                    mem, step, goal, self.registry, self.llm, self
                )
                return "continue", last_step_error
            if not self.subagent_mode and (yield from _maybe_continue_executing(
                mem, step, goal, self.registry, self.llm, content=content
            )):
                event = AgentEvent(type="thought", content=content, metadata={"step": step})
                mem.record_event(event)
                yield event
                last_step_error = yield from _after_act_step(
                    mem, step, goal, self.registry, self.llm, self
                )
                return "continue", last_step_error
            # Direct Q&A / chat reply: surface as the final answer, not "thinking".
            via = "subagent_text" if self.subagent_mode else "text_reply"
            yield from _emit_text_as_final(mem, step, content, via=via)
            return "stop", False

        # Empty model output
        if content.strip() == "" and _should_stop_with_goal(mem, complete=False):
            # Do not emit empty final — treat as error unless continuing.
            pass

        mem.add_assistant_message(content=content)
        if not self.subagent_mode and (yield from _goal_auto_resume(mem, self.registry, finish_called=False)):
            mem.resume_step = step + 1
            yield from self._yield_checkpoint(mem, step)
            last_step_error = yield from _after_act_step(
                mem, step, goal, self.registry, self.llm, self
            )
            return "continue", last_step_error
        if not self.subagent_mode and (yield from _maybe_continue_executing(
            mem, step, goal, self.registry, self.llm, content=content
        )):
            last_step_error = yield from _after_act_step(
                mem, step, goal, self.registry, self.llm, self
            )
            return "continue", last_step_error
        event = AgentEvent(
            type="error",
            content=agent_msg("empty_response", locale_from_mem(mem)),
            metadata={"step": step},
        )
        mem.record_event(event)
        yield event
        return "stop", False

    def _handle_step_limit(
        self, mem: TaskMemory, effective_max: int
    ) -> Iterator[AgentEvent]:
        """Emit the step-limit event once all steps are exhausted."""
        if self.max_steps <= 0:
            return
        event = AgentEvent(
            type="step_limit",
            content=agent_msg(
                "step_limit",
                locale_from_mem(mem),
                max_steps=self.max_steps,
            ),
            metadata={"step": self.max_steps, "max_steps": effective_max},
        )
        mem.record_event(event)
        yield event
        if self.subagent_mode and mem.get_final_answer() is None:
            partial = mem.infer_final_answer()
            if partial:
                final_event = AgentEvent(
                    type="final",
                    content=_final_content(mem, partial),
                    metadata={"step": self.max_steps, "via": "step_limit_partial"},
                )
                mem.record_event(final_event)
                yield final_event
        elif not self.subagent_mode:
            mem.pending = PendingInteraction(
                kind="step_limit",
                tool_call={"max_steps": effective_max},
                step=effective_max,
            )
            yield from self._yield_pause(mem)

    def _yield_checkpoint(self, mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
        settings = get_settings()
        interval = settings.session_checkpoint_steps
        if interval <= 0 or step % interval != 0:
            return
        yield AgentEvent(type="checkpoint", content="", metadata={"step": step})

    def _handle_tool_batch(
        self,
        mem: TaskMemory,
        step: int,
        content: str | None,
        tool_calls: list[dict[str, Any]],
        *,
        single_finish: bool = False,
    ) -> Iterator[AgentEvent]:
        mem.add_assistant_message(content=content or None, tool_calls=tool_calls)
        return (yield from self._execute_tool_calls_loop(
            mem,
            step,
            content,
            tool_calls,
            single_finish=single_finish,
        ))

    def _execute_tool_calls_loop(
        self,
        mem: TaskMemory,
        step: int,
        content: str | None,
        tool_calls: list[dict[str, Any]],
        *,
        single_finish: bool = False,
    ) -> Iterator[AgentEvent]:
        index = 0
        while index < len(tool_calls):
            if _is_cancelled(mem):
                yield from self._emit_interrupted(mem, step)
                return False

            call = tool_calls[index]
            remaining = tool_calls[index + 1 :]

            if is_ask_user(call["name"]):
                # Canonicalise once so the pending payload, the SSE event and the
                # persisted session all carry the same `questions[]` shape.
                normalized = normalize_ask_user_arguments(call["arguments"])
                pause_call = {**call, "arguments": normalized or call["arguments"]}
                question = summarize_ask_user_arguments(pause_call["arguments"])
                if self.ask_user_callback:
                    answer = self.ask_user_callback(question)
                    if answer is None:
                        yield from self._pause_for_question(
                            mem, pause_call, step, content, remaining, question
                        )
                        return True
                    result = ToolResult(success=True, output=answer)
                    executed = ExecutedToolCall(call=call, result=result)
                else:
                    yield from self._pause_for_question(
                        mem, pause_call, step, content, remaining, question
                    )
                    return True
            elif requires_approval(
                call["name"],
                require_approval=get_settings().require_tool_approval,
                arguments=call["arguments"],
                trusted_tools=mem.trusted_tools,
                trust_non_whitelist_commands=mem.trust_non_whitelist_commands,
                memory=mem,
            ):
                if self.approval_callback is not None:
                    decision = self.approval_callback(call["name"], call["arguments"])
                    if decision is None:
                        mem.pending = PendingInteraction(
                            kind="approval",
                            tool_call=call,
                            step=step,
                            assistant_content=content,
                            remaining_calls=remaining,
                        )
                        yield from self._emit_approval_required(mem, step, call)
                        return True
                    if not decision:
                        executed = ExecutedToolCall(
                            call=call,
                            result=ToolResult(success=False, output="User denied the operation."),
                        )
                    else:
                        mem.trust_tool(call["name"])
                        yield from self._emit_tool_running_status(mem, step, call["name"])
                        executed = None
                        for item in self._execute_tools_with_progress(
                            mem, step, call["name"], [call]
                        ):
                            if isinstance(item, list):
                                executed = item[0]
                            else:
                                yield item
                        if executed is None:
                            return False
                else:
                    mem.pending = PendingInteraction(
                        kind="approval",
                        tool_call=call,
                        step=step,
                        assistant_content=content,
                        remaining_calls=remaining,
                    )
                    yield from self._emit_approval_required(mem, step, call)
                    return True
            else:
                batch, next_index = collect_parallel_batch(
                    tool_calls,
                    index,
                    trusted_tools=mem.trusted_tools,
                    trust_non_whitelist_commands=mem.trust_non_whitelist_commands,
                    memory=mem,
                )
                remaining_after_batch = tool_calls[next_index:]
                if len(batch) == 1:
                    tool_label = batch[0]["name"]
                else:
                    tool_label = f"{len(batch)} tools"
                yield from self._emit_tool_running_status(mem, step, tool_label)
                executed_list = None
                for item in self._execute_tools_with_progress(mem, step, tool_label, batch):
                    if isinstance(item, list):
                        executed_list = item
                    else:
                        yield item
                if executed_list is None:
                    return False
                for executed in executed_list:
                    if executed.deferred:
                        call = executed.call
                        mem.pending = PendingInteraction(
                            kind="approval",
                            tool_call=call,
                            step=step,
                            assistant_content=content,
                            remaining_calls=remaining_after_batch,
                        )
                        yield from self._emit_approval_required(mem, step, call)
                        return True

                    stop = yield from self._handle_executed_tool(
                        mem,
                        step,
                        executed,
                        single_finish=single_finish,
                    )
                    if stop is False:
                        return False

                index = next_index
                continue

            stop = yield from self._handle_executed_tool(
                mem,
                step,
                executed,
                single_finish=single_finish,
            )
            if stop is False:
                return False

            if single_finish:
                return False

            index += 1

        return False

    def _handle_executed_tool(
        self,
        mem: TaskMemory,
        step: int,
        executed: ExecutedToolCall,
        *,
        single_finish: bool,
    ) -> Iterator[AgentEvent]:

        yield from self._emit_tool_events(mem, step, executed)

        if executed.call["name"] == "load_skill" and executed.result.success:
            goal_text = _latest_user_goal(mem)
            _refresh_system_prompt(mem, self.registry, goal=goal_text or None)

        if executed.call["name"] == "apply_prompt_profile" and executed.result.success:
            profile_name = executed.result.metadata.get("prompt_profile")
            if profile_name == "default":
                mem.prompt_profile = None
            elif profile_name:
                mem.prompt_profile = str(profile_name)
            _refresh_system_prompt(mem, self.registry, goal=_latest_user_goal(mem) or None)

        if executed.call["name"] == "update_plan_node" and executed.result.success:
            from agent.reasoning.plan import nodes_to_subtasks

            if mem.plan_nodes:
                mem.subtasks = nodes_to_subtasks(mem.plan_nodes)
            mem.sync_plan_progress_message()
            _refresh_system_prompt(mem, self.registry, goal=_latest_user_goal(mem) or None)
            progress = _make_plan_progress_event(mem, step)
            mem.record_event(progress)
            yield progress

        if executed.call["name"] == COMPLETE_PLAN_STEP_TOOL and executed.result.success:
            mem.sync_plan_progress_message()
            goal_text = _latest_user_goal(mem)
            _refresh_system_prompt(mem, self.registry, goal=goal_text or None)
            progress = _make_plan_progress_event(mem, step)
            mem.record_event(progress)
            yield progress
            if not self.subagent_mode and _has_pending_execution(mem):
                status = AgentEvent(
                    type="status",
                    content=agent_msg("plan_continue", locale_from_mem(mem)),
                    metadata={"step": step, "plan_continue": True},
                )
                mem.record_event(status)
                yield status
                return False
            return False

        if executed.call["name"] == FINISH_TOOL and executed.result.success:
            if not self.subagent_mode and _has_pending_execution(mem):
                goal_text = _latest_user_goal(mem)
                _inject_plan_nudge(mem, force=True)
                _refresh_system_prompt(mem, self.registry, goal=goal_text or None)
                status = AgentEvent(
                    type="status",
                    content=(
                        "finish_task called but plan steps remain; complete the current step "
                        "with tools, then call complete_plan_step."
                    ),
                    metadata={"step": step, "plan_continue": True},
                )
                mem.record_event(status)
                yield status
                return False
            if (yield from self._delivery_gate(mem, step)):
                return False
            final_event = _finalize_finish_task(
                mem,
                step,
                executed.result.output,
                subagent_mode=self.subagent_mode,
            )
            mem.record_event(final_event)
            yield final_event
            return False

        if single_finish:
            return False
        return True

    def _call_llm_with_progress(
        self,
        mem: TaskMemory,
        step: int,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        out: dict[str, Any],
    ) -> Iterator[AgentEvent]:
        """Call the LLM while emitting progress so the UI is never silent during long waits."""
        settings = get_settings()
        # Do not record wait heartbeats into session history — UI-only.

        llm_started = time.monotonic()

        yield AgentEvent(
            type="status",
            content=agent_msg("llm_wait", locale_from_mem(mem)),
            metadata={"phase": "llm", "step": step, "transient": True},
        )

        q: queue.Queue[tuple[str, Any]] = queue.Queue()

        def worker() -> None:
            try:
                if settings.llm_stream_enabled:
                    for chunk in self.llm.stream_complete(
                        messages, tools=tools, memory=mem, prepared=True
                    ):
                        if _is_cancelled(mem):
                            break
                        q.put(("chunk", chunk))
                    q.put(("done", None))
                else:
                    if _is_cancelled(mem):
                        q.put(("cancelled", None))
                        return
                    resp = self.llm.complete(
                        messages=messages, tools=tools, memory=mem, prepared=True
                    )
                    if _is_cancelled(mem):
                        q.put(("cancelled", None))
                        return
                    q.put(("response", resp))
            except Exception as exc:  # noqa: BLE001 — forwarded to main thread
                if _is_cancelled(mem) and "cancel" in str(exc).lower():
                    q.put(("cancelled", None))
                else:
                    q.put(("error", exc))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        response: dict[str, Any] | None = None
        last_progress = time.monotonic()
        progress_interval = 2.0

        while True:
            if _is_cancelled(mem):
                # Drain worker so late results never reach out["response"].
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        break
                thread.join(timeout=max(0.1, deadline - time.monotonic()))
                while True:
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        break
                yield from self._emit_interrupted(mem, step)
                out.clear()
                out["cancelled"] = True
                return
            try:
                kind, payload = q.get(timeout=0.25)
            except queue.Empty:
                now = time.monotonic()
                if now - last_progress >= progress_interval:

                    yield AgentEvent(
                        type="status",
                        content=agent_msg("llm_wait_heartbeat", locale_from_mem(mem)),
                        metadata={"phase": "llm_wait", "step": step, "transient": True},
                    )
                    last_progress = now
                continue

            last_progress = time.monotonic()
            if kind == "cancelled":
                yield from self._emit_interrupted(mem, step)
                out.clear()
                out["cancelled"] = True
                thread.join(timeout=2.0)
                return
            if kind == "chunk":
                if _is_cancelled(mem):
                    continue
                chunk = payload
                if getattr(chunk, "text", None):
                    yield AgentEvent(
                        type="thought_delta",
                        content=chunk.text,
                        metadata={"step": step},
                    )
                if getattr(chunk, "done", False) and getattr(chunk, "final", None) is not None:
                    response = chunk.final
            elif kind == "response":
                if _is_cancelled(mem):
                    yield from self._emit_interrupted(mem, step)
                    out.clear()
                    out["cancelled"] = True
                    thread.join(timeout=2.0)
                    return
                response = payload
                break
            elif kind == "done":
                break
            elif kind == "error":
                exc = payload
                if isinstance(exc, RuntimeError):
                    raise exc
                raise RuntimeError(str(exc)) from exc

        thread.join(timeout=2.0)
        if _is_cancelled(mem):
            yield from self._emit_interrupted(mem, step)
            out.clear()
            out["cancelled"] = True
            return
        if response is None:
            if _is_cancelled(mem):
                yield from self._emit_interrupted(mem, step)
                out.clear()
                out["cancelled"] = True
                return
            raise RuntimeError("Model stream ended without a final response.")
        out["response"] = response
        out["llm_ms"] = int((time.monotonic() - llm_started) * 1000)

    def _enforce_session_budget(self, mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
        """Warn / downgrade / stop when the session token budget runs out.

        Each state is announced at most once per session so the timeline does not
        fill up with repeated notices.
        """
        from agent.budget import budget_message, session_budget_status

        status = session_budget_status(mem)
        if not status.enforced:
            return
        loc = locale_from_mem(mem)
        base_meta = {
            "phase": "budget",
            "step": step,
            "used": status.used,
            "limit": status.limit,
            "pct": status.pct,
        }

        if status.should_downgrade:
            if mem.budget_downgraded:
                return
            mem.budget_downgraded = True
            event = AgentEvent(
                type="status",
                content=budget_message(status, loc, kind="downgraded"),
                metadata={**base_meta, "action": "downgrade"},
            )
            mem.record_event(event)
            yield event
            return

        if status.should_stop:
            if mem.budget_stopped:
                return
            mem.budget_stopped = True
            event = AgentEvent(
                type="status",
                content=budget_message(status, loc, kind="stopped"),
                metadata={**base_meta, "action": "stop"},
            )
            mem.record_event(event)
            yield event
            return

        if status.warning and not mem.budget_warned:
            mem.budget_warned = True
            event = AgentEvent(
                type="status",
                content=budget_message(status, loc, kind="warning"),
                metadata={**base_meta, "action": "warn"},
            )
            mem.record_event(event)
            yield event

    def _finalize_budget_stop(self, mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
        """Close out the run with a final answer when the budget is exhausted."""
        from agent.budget import budget_message, session_budget_status

        status = session_budget_status(mem)
        notice = budget_message(status, locale_from_mem(mem), kind="stopped")
        partial = mem.infer_final_answer()
        body = f"{notice}\n\n{partial}" if partial else notice
        final_event = AgentEvent(
            type="final",
            content=_final_content(mem, body),
            metadata={"step": step, "via": "budget_stop"},
        )
        mem.record_event(final_event)
        yield final_event

    def _delivery_gate(self, mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
        """Block ``finish_task`` while changed files are unverified.

        Yields events; returns True when completion must be blocked so the model keeps
        working. Returns False when finishing is allowed (nothing to check, gate
        disabled, verification already passed, or the block budget is exhausted).
        """
        settings = get_settings()
        if self.subagent_mode or not settings.delivery_gate_enabled:
            return False

        # Provenance is deliberately checked before (and independently of) the
        # "verified?" test: an agent that ran the project's tests has
        # verification_passed=True, which used to skip this whole gate — the exact
        # path where fabricated rows shipped with green tests behind them.
        if mem.files_changed:
            provenance_blocked = yield from self._provenance_gate(
                mem, step, locale_from_mem(mem)
            )
            if provenance_blocked:
                return True

        if not mem.has_unverified_changes():
            return False

        from agent.delivery import build_gate_nudge

        mem.delivery_gate_blocks += 1
        if mem.delivery_gate_blocks > DELIVERY_GATE_MAX_BLOCKS:
            return False


        loc = locale_from_mem(mem)
        changed = sorted(mem.files_changed)
        changed_text = "、".join(changed[:4]) if loc == "zh" else ", ".join(changed[:4])
        if len(changed) > 4:
            changed_text += f" 等 {len(changed)} 个文件" if loc == "zh" else f" (+{len(changed) - 4} more)"

        blocked_event = AgentEvent(
            type="status",
            content=agent_msg("delivery_gate_blocked", loc, changed=changed_text),
            metadata={
                "phase": "delivery_gate",
                "step": step,
                "files_changed": changed,
                "attempt": mem.delivery_gate_blocks,
            },
        )
        mem.record_event(blocked_event)
        yield blocked_event

        auto_verified = False
        verify_failed = False
        if (
            not mem.delivery_gate_ran_auto_verify
            and self.registry is not None
            and self.registry.get("verify_project") is not None
        ):
            from agent.approval import requires_approval
            from agent.tools.verify_project import detect_verify_command

            workspace = settings.resolve_workspace()
            if detect_verify_command(workspace) and not requires_approval(
                "verify_project",
                require_approval=settings.require_tool_approval,
                arguments={},
                trusted_tools=mem.trusted_tools,
                trust_non_whitelist_commands=mem.trust_non_whitelist_commands,
                memory=mem,
            ):
                mem.delivery_gate_ran_auto_verify = True
                auto_event = AgentEvent(
                    type="status",
                    content=agent_msg(
                        "delivery_gate_auto_verify", loc, index=mem.delivery_gate_blocks
                    ),
                    metadata={"phase": "delivery_gate", "step": step, "auto": True},
                )
                mem.record_event(auto_event)
                yield auto_event
                auto_call = {
                    "id": f"auto_verify_{step}",
                    "name": "verify_project",
                    "arguments": {},
                }
                auto_started = time.monotonic()
                auto_result = self.registry.execute("verify_project", {}, memory=mem)
                yield from self._emit_tool_events(
                    mem,
                    step,
                    ExecutedToolCall(
                        call=auto_call,
                        result=auto_result,
                        duration_ms=int((time.monotonic() - auto_started) * 1000),
                    ),
                )
                auto_verified = True
                verify_failed = not auto_result.success
                from agent.delivery import summarize_verification

                mem.record_verification(
                    passed=auto_result.success,
                    detail=summarize_verification(auto_result.output),
                )
            else:
                skip_event = AgentEvent(
                    type="status",
                    content=agent_msg("delivery_gate_skipped", loc),
                    metadata={"phase": "delivery_gate", "step": step, "auto": False},
                )
                mem.record_event(skip_event)
                yield skip_event

        if auto_verified and not verify_failed:
            if settings.delivery_gate_reviewer_enabled and not mem.delivery_gate_reviewed:
                review_blocked = yield from self._run_delivery_review(
                    mem, step, changed, loc
                )
                if review_blocked:
                    return True
            done_event = AgentEvent(
                type="status",
                content=agent_msg("delivery_gate_passed", loc),
                metadata={"phase": "delivery_gate", "step": step, "passed": True},
            )
            mem.record_event(done_event)
            yield done_event
            return False

        nudge = build_gate_nudge(
            changed,
            auto_verified=auto_verified,
            verify_failed=verify_failed,
        )
        mem.add_user_message(nudge, internal=True)
        if self.registry is not None:
            _refresh_system_prompt(mem, self.registry, goal=_latest_user_goal(mem) or None)
        return True

    def _run_delivery_review(
        self, mem: TaskMemory, step: int, changed: list[str], loc: str
    ) -> Iterator[bool]:
        """Independent pre-delivery review, in a single model round-trip.

        Yields status events; returns True when the review found problems (so the
        caller blocks completion and asks the model to fix them).

        A slow or failing review degrades to a skip rather than blocking
        delivery — see ``agent.delivery_review`` for why this is one-shot
        instead of a reviewer sub-agent.
        """
        from agent.delivery import build_review_nudge
        from agent.delivery_review import format_elapsed, run_delivery_review

        mem.delivery_gate_reviewed = True
        start_event = AgentEvent(
            type="status",
            content=agent_msg("delivery_gate_review_start", loc),
            metadata={"phase": "delivery_gate_review", "step": step},
        )
        mem.record_event(start_event)
        yield start_event

        settings = get_settings()
        outcome = run_delivery_review(
            llm=self.llm,
            changed=changed,
            workspace=settings.resolve_workspace(),
            verification_detail=mem.verification_detail,
            locale=loc,
            timeout_s=float(settings.delivery_gate_review_timeout),
            provenance_summary=mem.provenance_summary,
        )
        elapsed = format_elapsed(outcome.elapsed_ms)

        if outcome.verdict == "fail":
            blocked_event = AgentEvent(
                type="status",
                content=agent_msg(
                    "delivery_gate_review_blocked",
                    loc,
                    reason=outcome.reason,
                    elapsed=elapsed,
                ),
                metadata={
                    "phase": "delivery_gate_review",
                    "step": step,
                    "verdict": "fail",
                    "elapsed_ms": outcome.elapsed_ms,
                },
            )
            mem.record_event(blocked_event)
            yield blocked_event
            mem.add_user_message(
                build_review_nudge(changed, reason=outcome.reason), internal=True
            )
            if self.registry is not None:
                _refresh_system_prompt(
                    mem, self.registry, goal=_latest_user_goal(mem) or None
                )
            return True

        if outcome.verdict == "pass":
            done_event = AgentEvent(
                type="status",
                content=agent_msg("delivery_gate_review_ok", loc, elapsed=elapsed),
                metadata={
                    "phase": "delivery_gate_review",
                    "step": step,
                    "verdict": "pass",
                    "elapsed_ms": outcome.elapsed_ms,
                },
            )
        else:
            done_event = AgentEvent(
                type="status",
                content=agent_msg(
                    "delivery_gate_review_skipped",
                    loc,
                    reason=outcome.note or outcome.verdict,
                ),
                metadata={
                    "phase": "delivery_gate_review",
                    "step": step,
                    "verdict": outcome.verdict,
                    "note": outcome.note,
                    "elapsed_ms": outcome.elapsed_ms,
                },
            )
        mem.record_event(done_event)
        yield done_event
        return False

    def _provenance_gate(
        self, mem: TaskMemory, step: int, loc: str
    ) -> Iterator[bool]:
        """Block delivery once when the deliverable's ids have no traceable source.

        Tests going green says nothing about whether the rows of a CSV are real —
        ``agent.provenance`` compares identifiers in the deliverable against what
        this session actually saw. A miss blocks completion once so the model can
        go back and re-check; if it fails again we ship with a visible caveat
        rather than looping forever (the caveat is prepended in finalize).
        """
        if mem.provenance_blocked:
            return False

        from agent.provenance import audit_deliverables, build_provenance_nudge

        try:
            report = audit_deliverables(mem, get_settings().resolve_workspace())
        except Exception:  # noqa: BLE001 - the audit must never block delivery
            logger.debug("deliverable provenance audit failed", exc_info=True)
            return False
        # Cache the hard numbers for the delivery reviewer: "I could not see a
        # problem" is much weaker than "the audit already counted N untraced ids".
        parts: list[str] = []
        if report.missing:
            parts.append(
                f"{report.missing} of {report.total} identifiers in "
                f"{', '.join(report.checked_files[:3])} have no traceable source "
                f"in this session (samples: {', '.join(report.missing_samples)})"
            )
        if report.field_worth_reporting:
            parts.append(
                f"field audit: {report.field_missing} of {report.field_total} sampled "
                f"table cells ({report.field_missing / report.field_total:.0%}) appear "
                f"nowhere in the session's data (samples: "
                f"{', '.join(report.field_samples)})"
            )
        mem.provenance_summary = "; ".join(parts)
        if not report.worth_reporting:
            return False

        mem.provenance_blocked = True
        files = "、".join(report.checked_files[:3]) if loc == "zh" else ", ".join(
            report.checked_files[:3]
        )
        event = AgentEvent(
            type="status",
            content=agent_msg(
                "delivery_gate_provenance_blocked",
                loc,
                files=files,
                missing=report.missing,
                total=report.total,
            ),
            metadata={
                "phase": "delivery_gate_provenance",
                "step": step,
                "missing": report.missing,
                "total": report.total,
                "files": list(report.checked_files),
                "samples": list(report.missing_samples),
            },
        )
        mem.record_event(event)
        yield event
        mem.add_user_message(
            build_provenance_nudge(report, loc),
            internal=True,
        )
        return True

    def _emit_interrupted(self, mem: TaskMemory, step: int) -> Iterator[AgentEvent]:

        event = AgentEvent(
            type="interrupted",
            content=agent_msg("cancelled", locale_from_mem(mem)),
            metadata={"step": step},
        )
        mem.record_event(event)
        yield event

    def _resume_pending(self, mem: TaskMemory) -> Iterator[AgentEvent]:

        pending = mem.pending
        if pending is None:
            return

        step = pending.step
        call = pending.tool_call
        remaining = pending.remaining_calls

        if pending.kind == "approval":
            if pending.approved is None:
                return
            if not pending.approved:
                executed = ExecutedToolCall(
                    call=call,
                    result=ToolResult(success=False, output="User denied the operation."),
                )
            else:
                if call.get("name") == "spawn_subagents":
                    from agent.tools.spawn_subagent import coder_tasks_from_arguments

                    if coder_tasks_from_arguments(call.get("arguments", {})):
                        mem.trust_tool("spawn_subagents_coder")
                mem.trust_tool(call["name"])
                executed = execute_tool_calls(
                    [call], self.registry, mem, approval_callback=lambda *_: True
                )[0]
            clear_pending(mem)
            yield from self._emit_tool_events(mem, step, executed)
            if executed.call["name"] == COMPLETE_PLAN_STEP_TOOL and executed.result.success:
                mem.sync_plan_progress_message()
                goal_text = _latest_user_goal(mem)
                _refresh_system_prompt(mem, self.registry, goal=goal_text or None)
                progress = _make_plan_progress_event(mem, step)
                mem.record_event(progress)
                yield progress
                if not self.subagent_mode and _has_pending_execution(mem):
                    status = AgentEvent(
                        type="status",
                        content=agent_msg("plan_continue", locale_from_mem(mem)),
                        metadata={"step": step, "plan_continue": True},
                    )
                    mem.record_event(status)
                    yield status
            elif executed.call["name"] == FINISH_TOOL and executed.result.success:
                if not self.subagent_mode and _has_pending_execution(mem):
                    goal_text = _latest_user_goal(mem)
                    _inject_plan_nudge(mem, force=True)
                    _refresh_system_prompt(mem, self.registry, goal=goal_text or None)
                    status = AgentEvent(
                        type="status",
                        content=(
                            "finish_task called but plan steps remain; complete the current step "
                            "with tools, then call complete_plan_step."
                        ),
                        metadata={"step": step, "plan_continue": True},
                    )
                    mem.record_event(status)
                    yield status
                elif not (yield from self._delivery_gate(mem, step)):
                    final_event = _finalize_finish_task(
                        mem,
                        step,
                        executed.result.output,
                        subagent_mode=self.subagent_mode,
                    )
                    mem.record_event(final_event)
                    yield final_event
                    return
            yield from self._continue_remaining(mem, step, remaining)
            return

        if pending.kind == "ask_user":
            if not pending.answer:
                return
            executed = ExecutedToolCall(
                call=call,
                result=ToolResult(success=True, output=pending.answer),
            )
            clear_pending(mem)
            yield from self._emit_tool_events(mem, step, executed)
            goal_text = _latest_user_goal(mem) or ""
            yield from self._maybe_emit_deferred_plan(mem, goal_text)
            yield from self._continue_remaining(mem, step, remaining)
            return

        if pending.kind == "skill_proposal":
            if pending.approved is None:
                return

            draft_data = call if isinstance(call, dict) else {}
            clear_pending(mem)
            if pending.approved:
                from agent.skills.creator import SkillDraft, persist_skill_draft

                draft = SkillDraft(
                    name=str(draft_data.get("name", "")).strip(),
                    description=str(draft_data.get("description", "")).strip(),
                    body=str(draft_data.get("body", "")).strip(),
                    keywords=str(draft_data.get("keywords", "")).strip() or None,
                )
                event = persist_skill_draft(draft, mem)
                if event is not None:
                    mem.record_event(event)
                    yield event
            else:
                name = str(draft_data.get("name", "")).strip() or "skill"
                dismissed = AgentEvent(
                    type="skill_proposal_dismissed",
                    content=agent_msg("skill_skipped", locale_from_mem(mem), name=name),
                    metadata={"name": name},
                )
                mem.record_event(dismissed)
                yield dismissed
            return

    def _continue_remaining(
        self,
        mem: TaskMemory,
        step: int,
        remaining: list[dict[str, Any]],
    ) -> Iterator[AgentEvent]:
        if not remaining:
            mem.resume_step = step + 1
            return
        paused = yield from self._execute_tool_calls_loop(
            mem,
            step,
            None,
            remaining,
            single_finish=False,
        )
        if _was_interrupted(mem):
            return
        if not paused:
            mem.resume_step = step + 1

    def _execute_tools_with_progress(
        self,
        mem: TaskMemory,
        step: int,
        tool_label: str,
        calls: list[dict[str, Any]],
    ) -> Iterator[AgentEvent | list[ExecutedToolCall]]:
        """Run tools in a worker thread while emitting heartbeat status to the UI."""
        result_q: queue.Queue[tuple[str, Any]] = queue.Queue()
        started = time.monotonic()

        def worker() -> None:
            try:
                executed = execute_tool_calls(
                    calls,
                    self.registry,
                    mem,
                    approval_callback=self.approval_callback,
                )
                result_q.put(("done", executed))
            except Exception:  # noqa: BLE001 — forwarded to main thread
                result_q.put(("error", sys.exc_info()))

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        last_progress = started
        progress_interval = 2.0

        while True:
            if _is_cancelled(mem):
                yield from self._emit_interrupted(mem, step)
                thread.join(timeout=5.0)
                return
            try:
                kind, payload = result_q.get(timeout=0.25)
            except queue.Empty:
                now = time.monotonic()
                if now - last_progress >= progress_interval:
                    elapsed = int(now - started)
                    event = AgentEvent(
                        type="status",
                        content=_step_status_content(
                            mem, step, self.max_steps, phase="tool", tool=tool_label
                        ),
                        metadata={
                            **_step_status_metadata(mem, step, self.max_steps, tool=tool_label),
                            "elapsed_s": elapsed,
                            # UI-only progress ping: feeds the live activity line, never the timeline.
                            "transient": True,
                        },
                    )
                    yield event
                    last_progress = now
                continue

            if kind == "error":
                exc_type, exc_value, exc_tb = payload
                raise exc_value.with_traceback(exc_tb)
            thread.join(timeout=5.0)
            yield payload
            return

    def _emit_tool_running_status(
        self,
        mem: TaskMemory,
        step: int,
        tool_name: str,
    ) -> Iterator[AgentEvent]:
        """UI-only progress ping. Not persisted: the tool_call/tool_result rows already
        describe the step in the timeline, so this must not become a second row."""
        event = AgentEvent(
            type="status",
            content=_step_status_content(mem, step, self.max_steps, phase="tool", tool=tool_name),
            metadata={
                **_step_status_metadata(mem, step, self.max_steps, tool=tool_name),
                "transient": True,
            },
        )
        yield event

    def _emit_approval_required(
        self, mem: TaskMemory, step: int, call: dict[str, Any]
    ) -> Iterator[AgentEvent]:
        from agent.approval import command_risk_warning, extract_run_command

        warning = None
        if call["name"] == "run_command":
            # Arguments arrive either as a dict or as the raw JSON string the
            # model emitted; the latter used to raise AttributeError here, which
            # the sub-agent runner swallowed into an empty result.
            warning = command_risk_warning(extract_run_command(call.get("arguments")))

        metadata: dict[str, Any] = {"step": step, "arguments": call["arguments"]}
        if warning:
            metadata["warning"] = warning

        content = call["name"]
        if warning:
            content = f"{call['name']}\n{warning}"

        if self.subagent_mode:
            # A sub-agent has no user channel. Emitting an interactive approval
            # card would render a button nobody can honour (the parent's resume
            # path never sees this pending entry), so surface it as a plain
            # notice; the runner turns it into an actionable handoff message.
            note = AgentEvent(
                type="observe",
                content=agent_msg(
                    "subagent_needs_approval",
                    locale_from_mem(mem),
                    tool=call["name"],
                ),
                metadata={**metadata, "subagent_blocked": "approval"},
            )
            mem.record_event(note)
            yield note
            return

        event = AgentEvent(
            type="approval_required",
            content=content,
            metadata=metadata,
        )
        mem.record_event(event)
        yield event
        yield from self._yield_pause(mem)

    def _emit_tool_events(
        self, mem: TaskMemory, step: int, executed: ExecutedToolCall
    ) -> Iterator[AgentEvent]:
        call = executed.call
        call_event = AgentEvent(
            type="tool_call",
            content=call["name"],
            metadata={
                "step": step,
                "arguments": call["arguments"],
                "blocked": executed.blocked,
            },
        )
        mem.record_event(call_event)
        yield call_event

        result_event = AgentEvent(
            type="tool_result",
            content=executed.result.output,
            metadata={
                "step": step,
                "tool": call["name"],
                "success": executed.result.success,
                "blocked": executed.blocked,
                "arguments": call["arguments"],
                "duration_ms": executed.duration_ms,
            },
        )
        mem.record_event(result_event)
        yield result_event
        mem.add_tool_result(call["id"], call["name"], executed.result.output)

        if get_settings().memory_tiered_recall_enabled and mem.session_id:
            from agent.memory_system.session_ops import record_session_op

            record_session_op(
                session_id=mem.session_id,
                step=step,
                tool_name=call["name"],
                arguments=call.get("arguments"),
                result_excerpt=executed.result.output,
                success=executed.result.success,
            )

        if not executed.result.success and not executed.blocked:
            blocker_event = record_tool_blocker(
                mem,
                f"{call['name']}:{executed.result.output[:120]}",
            )
            if blocker_event is not None:
                mem.record_event(blocker_event)
                yield blocker_event
                settings = get_settings()
                if settings.lessons_enabled:
                    from agent.reasoning.lessons import record_lesson

                    record_lesson(
                        category="GoalBlocked",
                        summary=f"Repeated tool failure: {call['name']}",
                        context=executed.result.output[:200],
                    )

    def _pause_for_question(
        self,
        mem: TaskMemory,
        call: dict[str, Any],
        step: int,
        content: str,
        remaining: list[dict[str, Any]],
        question: str,
    ) -> Iterator[AgentEvent]:
        mem.pending = PendingInteraction(
            kind="ask_user",
            tool_call=call,
            step=step,
            assistant_content=content,
            remaining_calls=remaining,
        )
        if self.subagent_mode:
            note = AgentEvent(
                type="observe",
                content=agent_msg(
                    "subagent_needs_input",
                    locale_from_mem(mem),
                    tool=call.get("name", "ask_user"),
                ),
                metadata={
                    "step": step,
                    "arguments": call.get("arguments", {}),
                    "subagent_blocked": "ask_user",
                },
            )
            mem.record_event(note)
            yield note
            return
        event = AgentEvent(
            type="user_question",
            content=question,
            metadata={"step": step, "arguments": call.get("arguments", {})},
        )
        mem.record_event(event)
        yield event
        yield from self._yield_pause(mem)

    def _yield_pause(self, mem: TaskMemory) -> Iterator[AgentEvent]:

        pause_event = AgentEvent(
            type="status",
            content=agent_msg("pause", locale_from_mem(mem)),
            metadata={"paused": True},
        )
        mem.record_event(pause_event)
        yield pause_event



def _tool_schemas_for_step(
    mem: TaskMemory,
    *,
    goal: str,
    step: int,
    registry: ToolRegistry,
    subagent_mode: bool,
) -> list[dict[str, Any]] | None:
    settings = get_settings()
    if (
        not subagent_mode
        and step == 1
        and not mem.subtasks
        and not mem.plan_nodes
        and mem.session_goal is None
        and (mem.execution_profile is None or mem.execution_profile.level == "simple")
        and _looks_like_simple_qa(goal)
    ):
        from agent.tools.schema_selector import needs_factual_lookup

        if needs_factual_lookup(goal) and settings.web_search_enabled:
            names = [n for n in ("finish_task", "ask_user", "web_search", "extract_page") if registry.get(n)]
            if names:
                return registry.openai_schemas(names)
        return None
    if subagent_mode or not settings.schema_trim_enabled:
        return registry.openai_schemas()
    names = select_tool_names(
        registry=registry,
        step=step,
        goal=goal,
        loaded_skills=list(mem.loaded_skills),
        recent_tool_names=_recent_tool_names(mem),
        subagent_depth=mem.subagent_depth,
        has_session_goal=mem.session_goal is not None,
        has_active_plan=bool(mem.subtasks or mem.plan_nodes),
    )
    return registry.openai_schemas(names)


def _prepare_memory(mem: TaskMemory, goal: str, registry: ToolRegistry) -> None:
    from agent.ingest.attach import format_attachments_summary

    full_goal = goal
    summary = format_attachments_summary(mem)
    if summary:
        full_goal = goal.rstrip() + "\n\n" + summary

    if not mem.messages:
        from agent.prompts.client_context import format_client_context_block

        mem.messages.append({
            "role": "system",
            "content": build_system_prompt(
                mem.subtasks or None,
                registry=registry,
                loaded_skills=mem.loaded_skills,
                session_goal=mem.session_goal,
                prompt_profile=mem.prompt_profile,
                output_format=mem.output_format,
                client_context=format_client_context_block(mem.client_context),
            ),
        })
        mem.add_user_message(full_goal)
    elif mem.messages[-1].get("role") != "user":
        mem.add_user_message(full_goal)
    elif _should_refresh_last_user_message(
        str(mem.messages[-1].get("content", "")), full_goal
    ):
        mem.messages[-1]["content"] = full_goal
        mem.maybe_update_title_from_user(full_goal)
    else:
        mem.add_user_message(full_goal)


def _build_step_reflection(
    llm: LLMClient,
    *,
    mem: TaskMemory,
    step: int,
    failures: list[str],
) -> str:
    from agent.reasoning.reflect import build_reflection_llm_prompt, build_reflection_prompt

    settings = get_settings()
    prompt = build_reflection_prompt(step=step, failures=failures, mem=mem)
    if not prompt:
        return ""
    if settings.reflection_llm_enabled:
        try:
            response = llm.complete([
                {"role": "system", "content": "You are a concise debugging assistant."},
                {"role": "user", "content": build_reflection_llm_prompt(failures=failures)},
            ])
            text = response.get("content", "").strip()
            if text:
                return f"Reflection (step {step}): {text}"
        except RuntimeError:
            pass
    return prompt


def _recent_step_thought_text(mem: TaskMemory, step: int) -> str:
    delta_chunks: list[str] = []
    for event in reversed(mem.events):
        if event.type == "thought":
            meta = event.metadata or {}
            if meta.get("step") == step and event.content.strip():
                return event.content.strip()
            if delta_chunks:
                break
        if event.type == "thought_delta":
            meta = event.metadata or {}
            if meta.get("step") == step:
                delta_chunks.append(event.content)
            elif delta_chunks:
                break
        elif delta_chunks:
            break
    return "".join(reversed(delta_chunks)).strip()


def _finalize_finish_task(
    mem: TaskMemory,
    step: int,
    summary: str,
    *,
    subagent_mode: bool,
) -> AgentEvent:
    """Emit one final answer for finish_task; auto-complete an active session goal."""
    if not subagent_mode:
        goal = mem.session_goal
        if goal is not None and goal.state == GoalState.Active and not goal.complete_requested:
            from agent.goal.service import GoalService

            GoalService(goal).mark_complete()
    body = summary.strip()
    if len(body) < 80:
        alt = _recent_step_thought_text(mem, step)
        if len(alt) > len(body):
            body = alt
    if not subagent_mode and mem.has_unverified_changes():
        from agent.delivery import build_unverified_caveat

        caveat = build_unverified_caveat(
            sorted(mem.files_changed),
            mem.verification_detail,
        )
        body = f"{caveat}\n\n{body}" if body else caveat
    if not subagent_mode:
        # "Tests were green" says nothing about whether the *content* is real.
        # Compare ids in the deliverable against what this session actually saw,
        # so a fabricated URL can never ship silently.
        from agent.provenance import build_delivery_audit_caveat

        audit_caveat = build_delivery_audit_caveat(mem, get_settings().resolve_workspace())
        if audit_caveat:
            body = f"{audit_caveat}\n\n{body}" if body else audit_caveat
    return AgentEvent(
        type="final",
        content=_final_content(mem, body),
        metadata={"step": step, "via": "finish_task"},
    )


def event_to_sse(event: AgentEvent) -> str:
    payload: dict[str, Any] = {
        "type": event.type,
        "content": event.content,
        "metadata": event.metadata,
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
