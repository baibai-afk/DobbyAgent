from __future__ import annotations

import json
import queue
import re
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

from agent.approval import ASK_USER_TOOL, is_ask_user, requires_approval
from agent.config import get_settings
from agent.context import compress_messages_for_memory
from agent.goal.integration import (
    GoalContinuation,
    evaluate_continuation,
    inject_continuation_prompt,
    make_goal_event,
    record_tool_blocker,
    record_usage_tokens,
    update_goal_tokens,
)
from agent.goal.models import GoalState
from agent.interaction import clear_pending
from agent.llm import LLMClient
from agent.memory import AgentEvent, PendingInteraction, TaskMemory
from agent.planner import run_dag_planning, run_planning, should_plan
from agent.prompts import FINAL_ANSWER_PREFIX, build_system_prompt
from agent.tool_batch import collect_parallel_batch
from agent.tool_runner import ApprovalCallback, ExecutedToolCall, execute_tool_calls
from agent.registry_factory import build_agent_registry
from agent.routing.model_router import pick_model
from agent.skills.creator import draft_auto_skill, maybe_auto_create_skill, persist_skill_draft
from agent.tools.base import ToolRegistry, ToolResult
from agent.tools.schema_selector import select_tool_names
from agent.tools.skills import maybe_auto_load_skill
from agent.trace.store import start_run_trace, write_run_event

FINISH_TOOL = "finish_task"
COMPLETE_PLAN_STEP_TOOL = "complete_plan_step"
TERMINAL_TOOLS = frozenset({FINISH_TOOL, COMPLETE_PLAN_STEP_TOOL})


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
        content=f"Input blocked by guardrails: {result.reason}",
        metadata={},
    )


def _final_content(mem: TaskMemory, text: str) -> str:
    settings = get_settings()
    if settings.guardrails_enabled and settings.guardrails_block_output:
        from agent.security.audit import log_guardrail_block
        from agent.security.guardrails import check_output

        result = check_output(text)
        if not result.allowed:
            log_guardrail_block(layer=result.layer, reason=result.reason, session_id=mem.session_id)
            return f"Output blocked by guardrails: {result.reason}"

    from agent.output.engine import format_final_answer, resolve_output_format

    fmt = resolve_output_format(mem.output_format or settings.output_format, text)
    if fmt != "markdown":
        title = _latest_user_goal(mem) or "Result"
        return format_final_answer(text, fmt=fmt, title=title)
    return text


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
        self.max_steps = settings.max_steps if max_steps is None else max_steps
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
    ) -> Iterator[AgentEvent]:
        mem = memory or TaskMemory()
        from agent.memory_system.idle_worker import maybe_run_idle_inference, touch_activity

        touch_activity()
        run_id = self._begin_trace(mem, goal)
        try:
            yield from self._stream_with_trace(
                mem, goal, resume=resume, run_id=run_id, plan_mode=plan_mode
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
    ) -> Iterator[AgentEvent]:
        for event in self._run_stream_body(goal, mem, resume=resume, plan_mode=plan_mode):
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
                content=f"Proposed skill '{draft.name}'",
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
        if not (mem.subtasks or mem.plan_nodes):
            return self.max_steps
        plan_len = mem.plan_total_steps or len(mem.subtasks) or len(mem.plan_nodes)
        if plan_len <= 0:
            return self.max_steps
        return max(self.max_steps, plan_len * 2 + 5)

    def _emit_plan_events(
        self,
        mem: TaskMemory,
        goal: str,
        *,
        plan_mode: bool = False,
    ) -> Iterator[AgentEvent]:
        plan_status = AgentEvent(type="status", content="正在规划子任务…", metadata={"phase": "planning"})
        mem.record_event(plan_status)
        yield plan_status
        settings = get_settings()
        if settings.dag_planning_enabled:
            dag_result = run_dag_planning(goal, self.llm)
            if dag_result is not None:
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
                        "forced": plan_mode,
                    },
                )
                mem.record_event(event)
                yield event
                if mem.messages and mem.messages[0].get("role") == "system":
                    _refresh_system_prompt(mem, self.registry, goal=goal)
        else:
            subtasks = run_planning(goal, self.llm)
            if subtasks:
                mem.add_plan(subtasks)
                plan_content = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(subtasks))
                event = AgentEvent(
                    type="plan",
                    content=plan_content,
                    metadata={"subtasks": subtasks, "forced": plan_mode},
                )
                mem.record_event(event)
                yield event
                if mem.messages and mem.messages[0].get("role") == "system":
                    _refresh_system_prompt(mem, self.registry, subtasks, goal=goal)

    def _run_stream_body(
        self,
        goal: str,
        mem: TaskMemory,
        *,
        resume: bool,
        plan_mode: bool = False,
    ) -> Iterator[AgentEvent]:
        mem.approval_callback = self.approval_callback
        mem.ask_user_callback = self.ask_user_callback
        mem.active_model = self.llm.model

        if resume and mem.pending:
            yield from self._resume_pending(mem)
            if mem.pending:
                return

        if not resume:
            if self.subagent_mode:
                if self.registry is None:
                    self.registry = build_agent_registry(mem)
            else:
                blocked = _guard_input(mem, goal)
                if blocked is not None:
                    mem.record_event(blocked)
                    yield blocked
                    return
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
                        content="Initializing workspace and tools...",
                        metadata={"phase": "init"},
                    )
                    mem.record_event(init_event)
                    yield init_event
                    self.registry = build_agent_registry(mem)
                else:
                    # Reuse session registry — avoid re-scanning MCP/skills every turn.
                    yield AgentEvent(
                        type="status",
                        content="Continuing session...",
                        metadata={"phase": "continue"},
                    )
                yield AgentEvent(
                    type="status",
                    content="Preparing session memory...",
                    metadata={"phase": "memory"},
                )
                _prepare_memory(mem, goal, self.registry)
                if is_new_session:
                    mem.reset_ephemeral_context()
                for err in mem.mcp_errors:
                    mcp_event = AgentEvent(
                        type="status",
                        content=f"MCP unavailable: {err}",
                        metadata={"mcp_error": True},
                    )
                    mem.record_event(mcp_event)
                    yield mcp_event
                maybe_auto_load_skill(goal, mem)
                settings = get_settings()
                if (
                    settings.memory_auto_recall
                    or settings.rag_auto_recall
                    or settings.lessons_auto_recall
                    or settings.memory_tiered_recall_enabled
                ):
                    recall_event = AgentEvent(
                        type="status",
                        content="Recalling workspace context...",
                        metadata={"phase": "recall"},
                    )
                    mem.record_event(recall_event)
                    yield recall_event
                _refresh_system_prompt(mem, self.registry, goal=goal)

                if settings.rag_enabled and settings.rag_auto_index and not mem.rag_synced:
                    from agent.rag.index import ensure_rag_index

                    index_event = AgentEvent(
                        type="status",
                        content="Updating search index...",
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
                                content=f"RAG index updated ({added} added, {updated} updated)",
                                metadata={"rag_index": rag_stats},
                            )
                            mem.record_event(rag_event)
                            yield rag_event
                    if _is_cancelled(mem):
                        yield from self._emit_interrupted(mem, 0)
                        return

                wants_plan = (
                    (plan_mode or (is_new_session and should_plan(goal)))
                    and not _has_pending_execution(mem)
                )
                if wants_plan:
                    yield from self._emit_plan_events(mem, goal, plan_mode=plan_mode)
                    if _is_cancelled(mem):
                        yield from self._emit_interrupted(mem, 0)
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
            hint = AgentEvent(
                type="status",
                content=(
                    "建议用子 Agent 分工：探索/读代码 → spawn_subagent(role=explorer)；"
                    "实现/改代码 → spawn_subagent(role=coder)；"
                    "互不依赖的多件事 → spawn_subagents 并行。"
                ),
                metadata={"phase": "delegate_hint", "step": start_step},
            )
            mem.record_event(hint)
            yield hint
        while True:
            last_step_error = False
            for step in _iter_steps(start_step, effective_max):
                if _is_cancelled(mem):
                    yield from self._emit_interrupted(mem, step)
                    return
                mem.resume_step = step
                settings = get_settings()
                if not settings.paor_enabled:
                    if step > start_step and last_step_error:
                        failures = _step_failures(mem, step - 1)
                        mem.reflection_snippet = _build_step_reflection(
                            self.llm, step=step - 1, failures=failures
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
                    )
                status_meta = _step_status_metadata(mem, step, effective_max)
                status_content = _step_status_content(
                    mem, step, effective_max, phase="act"
                )
                status_event = AgentEvent(
                    type="status",
                    content=status_content,
                    metadata=status_meta,
                )
                mem.record_event(status_event)
                yield status_event
                llm_messages = compress_messages_for_memory(mem.messages, step=step, memory=mem)
                tool_schemas = _tool_schemas_for_step(
                    mem,
                    goal=goal,
                    step=step,
                    registry=self.registry,
                    subagent_mode=self.subagent_mode,
                )
                try:
                    if _is_cancelled(mem):
                        yield from self._emit_interrupted(mem, step)
                        return
                    llm_out: dict[str, Any] = {}
                    yield from self._call_llm_with_progress(
                        mem,
                        step,
                        llm_messages,
                        tool_schemas,
                        llm_out,
                    )
                    if llm_out.get("cancelled"):
                        return
                    response = llm_out["response"]
                except RuntimeError as exc:
                    event = AgentEvent(type="error", content=str(exc), metadata={"step": step})
                    mem.record_event(event)
                    yield event
                    return

                usage = response.get("usage", {})
                cost = float(response.get("cost", 0.0) or 0.0)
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
                    return

                if content and tool_calls:
                    # Reasoning alongside tool use stays in the thought channel.
                    event = AgentEvent(type="thought", content=content, metadata={"step": step})
                    mem.record_event(event)
                    yield event

                if _is_final_answer(content) and not tool_calls:
                    if _should_stop_with_goal(mem, complete=True):
                        yield from _emit_text_as_final(
                            mem, step, content, via="fallback_text"
                        )
                        mem.add_assistant_message(content=content)
                        return
                    # Intermediate text while a goal is still active: keep as thought.
                    event = AgentEvent(type="thought", content=content, metadata={"step": step})
                    mem.record_event(event)
                    yield event
                    mem.add_assistant_message(content=content)
                    if not self.subagent_mode and (yield from _goal_auto_resume(mem, self.registry, finish_called=False)):
                        mem.resume_step = step + 1
                        continue
                    if not self.subagent_mode and (yield from _maybe_continue_executing(
                        mem, step, goal, self.registry, self.llm, content=content
                    )):
                        last_step_error = yield from _after_act_step(
                            mem, step, goal, self.registry, self.llm
                        )
                        continue
                    return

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
                            return
                        if _was_interrupted(mem):
                            return
                        if mem.events and mem.events[-1].type == "final":
                            return
                        yield from self._yield_checkpoint(mem, step)
                        last_step_error = yield from _after_act_step(
                            mem, step, goal, self.registry, self.llm
                        )
                        continue

                    paused = yield from self._handle_tool_batch(mem, step, content, tool_calls)
                    if paused:
                        return
                    if _was_interrupted(mem):
                        return
                    if mem.events and mem.events[-1].type == "final":
                        return
                    yield from self._yield_checkpoint(mem, step)
                    last_step_error = yield from _after_act_step(
                        mem, step, goal, self.registry, self.llm
                    )
                    continue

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
                            mem, step, goal, self.registry, self.llm
                        )
                        continue
                    if not self.subagent_mode and (yield from _maybe_continue_executing(
                        mem, step, goal, self.registry, self.llm, content=content
                    )):
                        event = AgentEvent(type="thought", content=content, metadata={"step": step})
                        mem.record_event(event)
                        yield event
                        last_step_error = yield from _after_act_step(
                            mem, step, goal, self.registry, self.llm
                        )
                        continue
                    # Direct Q&A / chat reply: surface as the final answer, not "thinking".
                    via = "subagent_text" if self.subagent_mode else "text_reply"
                    yield from _emit_text_as_final(mem, step, content, via=via)
                    return

                # Empty model output
                if content.strip() == "" and _should_stop_with_goal(mem, complete=False):
                    # Do not emit empty final — treat as error unless continuing.
                    pass

                mem.add_assistant_message(content=content)
                if not self.subagent_mode and (yield from _goal_auto_resume(mem, self.registry, finish_called=False)):
                    mem.resume_step = step + 1
                    yield from self._yield_checkpoint(mem, step)
                    last_step_error = yield from _after_act_step(
                        mem, step, goal, self.registry, self.llm
                    )
                    continue
                if not self.subagent_mode and (yield from _maybe_continue_executing(
                    mem, step, goal, self.registry, self.llm, content=content
                )):
                    last_step_error = yield from _after_act_step(
                        mem, step, goal, self.registry, self.llm
                    )
                    continue
                event = AgentEvent(
                    type="error",
                    content="Model returned an empty response.",
                    metadata={"step": step},
                )
                mem.record_event(event)
                yield event
                return

            if self.max_steps > 0:
                event = AgentEvent(
                    type="step_limit",
                    content=f"Reached maximum steps ({self.max_steps}) without a final answer.",
                    metadata={"step": self.max_steps},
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
                if not self.subagent_mode and (
                    yield from _goal_auto_resume(
                        mem,
                        self.registry,
                        finish_called=False,
                        step_limit_reached=True,
                    )
                ):
                    start_step = 1
                    mem.resume_step = 1
                    continue
            break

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
                question = str(call["arguments"].get("question", ""))
                if self.ask_user_callback:
                    answer = self.ask_user_callback(question)
                    if answer is None:
                        mem.pending = PendingInteraction(
                            kind="ask_user",
                            tool_call=call,
                            step=step,
                            assistant_content=content,
                            remaining_calls=remaining,
                        )
                        event = AgentEvent(
                            type="user_question",
                            content=question,
                            metadata={"step": step, "arguments": call["arguments"]},
                        )
                        mem.record_event(event)
                        yield event
                        yield from self._yield_pause(mem)
                        return True
                    result = ToolResult(success=True, output=answer)
                    executed = ExecutedToolCall(call=call, result=result)
                else:
                    mem.pending = PendingInteraction(
                        kind="ask_user",
                        tool_call=call,
                        step=step,
                        assistant_content=content,
                        remaining_calls=remaining,
                    )
                    event = AgentEvent(
                        type="user_question",
                        content=question,
                        metadata={"step": step, "arguments": call["arguments"]},
                    )
                    mem.record_event(event)
                    yield event
                    yield from self._yield_pause(mem)
                    return True
            elif requires_approval(
                call["name"],
                require_approval=get_settings().require_tool_approval,
                arguments=call["arguments"],
                trusted_tools=mem.trusted_tools,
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
                    tool_calls, index, trusted_tools=mem.trusted_tools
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
                    content="Plan step complete; continuing with next step...",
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
        yield AgentEvent(
            type="status",
            content="正在等待模型响应…",
            metadata={"phase": "llm", "step": step},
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
                        content="仍在等待模型响应…",
                        metadata={"phase": "llm_wait", "step": step},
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

    def _emit_interrupted(self, mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
        event = AgentEvent(
            type="interrupted",
            content="Cancelled",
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
                        content="Plan step complete; continuing with next step...",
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
                else:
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
                    content=f"Skipped saving skill '{name}'",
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
                        )
                        + (f" 已 {elapsed}s" if elapsed >= 2 else ""),
                        metadata={
                            **_step_status_metadata(mem, step, self.max_steps, tool=tool_label),
                            "elapsed_s": elapsed,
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
        event = AgentEvent(
            type="status",
            content=_step_status_content(mem, step, self.max_steps, phase="tool", tool=tool_name),
            metadata=_step_status_metadata(mem, step, self.max_steps, tool=tool_name),
        )
        mem.record_event(event)
        yield event

    def _emit_approval_required(
        self, mem: TaskMemory, step: int, call: dict[str, Any]
    ) -> Iterator[AgentEvent]:
        from agent.approval import command_risk_warning

        warning = None
        if call["name"] == "run_command":
            warning = command_risk_warning(str(call["arguments"].get("command", "")))

        metadata: dict[str, Any] = {"step": step, "arguments": call["arguments"]}
        if warning:
            metadata["warning"] = warning

        content = call["name"]
        if warning:
            content = f"{call['name']}\n{warning}"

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

    def _yield_pause(self, mem: TaskMemory) -> Iterator[AgentEvent]:
        pause_event = AgentEvent(
            type="status",
            content="等待用户确认…",
            metadata={"paused": True},
        )
        mem.record_event(pause_event)
        yield pause_event


def _after_act_step(
    mem: TaskMemory,
    step: int,
    goal: str,
    registry: ToolRegistry,
    llm: LLMClient,
) -> Iterator[bool]:
    err = _step_had_failure(mem, step)
    settings = get_settings()
    if (
        settings.plan_fast_exec
        and _has_pending_execution(mem)
        and not err
    ):
        mem.last_observation = ""
        return err
    if settings.paor_enabled and (
        settings.reflection_enabled or settings.replan_enabled
    ):
        from agent.reasoning.paor import run_post_act_paor

        yield from run_post_act_paor(mem, step, goal, registry, llm)
        _refresh_system_prompt(mem, registry, goal=goal)
    return err


def _iter_steps(start_step: int, max_steps: int) -> Iterator[int]:
    if max_steps <= 0:
        step = start_step
        while True:
            yield step
            step += 1
    else:
        yield from range(start_step, max_steps + 1)


def _step_label(step: int, max_steps: int) -> str:
    if max_steps <= 0:
        return f"step {step}"
    return f"step {step}/{max_steps}"


def _step_status_metadata(
    mem: TaskMemory,
    step: int,
    max_steps: int,
    **extra: Any,
) -> dict[str, Any]:
    meta: dict[str, Any] = {"step": step, "max_steps": max_steps if max_steps > 0 else None, **extra}
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            node = active[0]
            meta["plan_node_id"] = node.id
            meta["plan_node_task"] = node.task
            meta["subtask"] = node.task
            meta["subtask_index"] = mem.plan_nodes.index(node) + 1
            meta["subtask_total"] = len(mem.plan_nodes)
            return meta
    if mem.subtasks:
        meta["subtask_index"] = (mem.plan_total_steps or len(mem.subtasks)) - len(mem.subtasks) + 1
        meta["subtask_total"] = mem.plan_total_steps or len(mem.subtasks)
        meta["subtask"] = mem.subtasks[0]
    return meta


def _step_status_content(
    mem: TaskMemory,
    step: int,
    max_steps: int,
    *,
    phase: str,
    tool: str | None = None,
) -> str:
    prefix = ""
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            node = active[0]
            task = node.task
            if len(task) > 36:
                task = task[:33] + "..."
            prefix = f"Plan {node.id}: {task} — "
    elif mem.subtasks:
        task = mem.subtasks[0]
        if len(task) > 36:
            task = task[:33] + "..."
        idx = (mem.plan_total_steps or len(mem.subtasks)) - len(mem.subtasks) + 1
        total = mem.plan_total_steps or len(mem.subtasks)
        prefix = f"Subtask {idx}/{total}: {task} — "
    label = _step_label(step, max_steps)
    if phase == "tool" and tool:
        return f"{prefix}正在执行 {tool}（{label}）…"
    if phase == "act":
        return f"{prefix}正在调用模型（{label}）…"
    if phase in {"observe", "reflect", "replan"}:
        phase_labels = {"observe": "观察", "reflect": "反思", "replan": "重新规划"}
        return f"{prefix}{phase_labels.get(phase, phase)}（{label}）…"
    return f"{prefix}处理中（{label}）…"


def _recent_tool_names(mem: TaskMemory, limit: int = 6) -> list[str]:
    names: list[str] = []
    for event in reversed(mem.events):
        if event.type != "tool_call":
            continue
        name = str(event.content or event.metadata.get("tool", ""))
        if name:
            names.append(name)
        if len(names) >= limit:
            break
    return names


def _delegation_hint_already_sent(mem: TaskMemory) -> bool:
    return any(
        event.type == "status" and (event.metadata or {}).get("phase") == "delegate_hint"
        for event in mem.events
    )


def _should_nudge_subagent_delegation(mem: TaskMemory, goal: str) -> bool:
    settings = get_settings()
    if not settings.multi_agent_enabled or mem.subagent_depth > 0:
        return False
    from agent.tools.schema_selector import prefers_subagent_delegation

    return prefers_subagent_delegation(
        goal,
        has_active_plan=bool(mem.subtasks or mem.plan_nodes),
        has_session_goal=mem.session_goal is not None,
    )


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


_SIMPLE_QA_HINTS = re.compile(
    r"(?:"
    r"\b(what|why|how|who|when|where|explain|meaning|difference|define)\b"
    r"|[？?]"
    r"|什么是|为什么|怎么|如何|谁是|何时|哪里|解释一下|是什么意思|有什么区别"
    r")",
    re.I,
)


def _looks_like_simple_qa(goal: str) -> bool:
    text = (goal or "").strip()
    if not text or len(text) > 240:
        return False
    from agent.tools.schema_selector import CODE_EDIT_VERBS, CODE_KEYWORDS, CODE_PATH_HINTS

    if CODE_KEYWORDS.search(text) or CODE_PATH_HINTS.search(text) or CODE_EDIT_VERBS.search(text):
        return False
    return bool(_SIMPLE_QA_HINTS.search(text))


def _is_cancelled(mem: TaskMemory) -> bool:
    event = mem.cancel_event
    return event is not None and event.is_set()


def _was_interrupted(mem: TaskMemory) -> bool:
    return bool(mem.events) and mem.events[-1].type == "interrupted"


def _step_had_failure(mem: TaskMemory, step: int) -> bool:
    return any(
        event.type == "tool_result"
        and event.metadata.get("step") == step
        and not event.metadata.get("success", True)
        for event in mem.events
    )


def _prepare_memory(mem: TaskMemory, goal: str, registry: ToolRegistry) -> None:
    from agent.ingest.attach import format_attachments_summary

    full_goal = goal
    summary = format_attachments_summary(mem)
    if summary:
        full_goal = goal.rstrip() + "\n\n" + summary

    if not mem.messages:
        mem.messages.append({
            "role": "system",
            "content": build_system_prompt(
                mem.subtasks or None,
                registry=registry,
                loaded_skills=mem.loaded_skills,
                session_goal=mem.session_goal,
                prompt_profile=mem.prompt_profile,
                output_format=mem.output_format,
            ),
        })
        mem.add_user_message(full_goal)
    elif mem.messages[-1].get("role") != "user":
        mem.add_user_message(full_goal)
    else:
        mem.messages[-1]["content"] = full_goal
        mem.maybe_update_title_from_user(full_goal)


def _recall_include_l2(mem: TaskMemory) -> bool:
    settings = get_settings()
    if not settings.memory_recall_new_sessions:
        user_turns = sum(1 for msg in mem.messages if msg.get("role") == "user")
        if user_turns <= 1:
            return False
    return True


def _refresh_system_prompt(
    mem: TaskMemory,
    registry: ToolRegistry,
    subtasks: list[str] | None = None,
    *,
    goal: str | None = None,
) -> None:
    settings = get_settings()
    recall = mem.recall_context_cache
    if goal and (
        settings.memory_auto_recall
        or settings.rag_auto_recall
        or settings.lessons_auto_recall
        or settings.memory_tiered_recall_enabled
    ):
        if goal != mem.last_recall_goal:
            from agent.recall_context import build_recall_context

            recall = build_recall_context(
                goal=goal,
                memory=mem,
                include_l2=_recall_include_l2(mem),
            )
            mem.recall_context_cache = recall
            mem.last_recall_goal = goal

    if mem.messages and mem.messages[0].get("role") == "system":
        mem.messages[0]["content"] = build_system_prompt(
            subtasks or mem.subtasks or None,
            registry=registry,
            loaded_skills=mem.loaded_skills,
            session_goal=mem.session_goal,
            recall_context=recall or None,
            plan_nodes=mem.plan_nodes or None,
            plan_reasoning=mem.plan_reasoning,
            plan_total_steps=mem.plan_total_steps,
            reflection_snippet=mem.reflection_snippet or None,
            observation_snippet=mem.last_observation or None,
            prompt_profile=mem.prompt_profile,
            output_format=mem.output_format,
        )


def _step_failures(mem: TaskMemory, step: int) -> list[str]:
    from agent.reasoning.reflect import step_failures

    return step_failures(mem, step)


def _build_step_reflection(llm: LLMClient, *, step: int, failures: list[str]) -> str:
    from agent.reasoning.reflect import build_reflection_llm_prompt, build_reflection_prompt

    settings = get_settings()
    prompt = build_reflection_prompt(step=step, failures=failures)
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
    return AgentEvent(
        type="final",
        content=_final_content(mem, summary),
        metadata={"step": step, "via": "finish_task"},
    )


def _should_finalize_task(mem: TaskMemory) -> bool:
    if mem.subagent_depth > 0:
        return not _has_incomplete_work(mem)
    if _has_incomplete_work(mem):
        return False
    goal = mem.session_goal
    if goal is not None and goal.state == GoalState.Active:
        return goal.complete_requested
    return True


def _has_incomplete_work(mem: TaskMemory) -> bool:
    if _has_pending_execution(mem):
        return True
    goal = mem.session_goal
    if goal is not None and goal.state == GoalState.Active and not goal.complete_requested:
        return True
    return False


def _had_tool_activity(mem: TaskMemory) -> bool:
    return any(event.type == "tool_call" for event in mem.events)


def _should_continue_after_text(mem: TaskMemory) -> bool:
    if _has_incomplete_work(mem):
        return True
    return _had_tool_activity(mem) and mem.get_final_answer() is None


_EXECUTION_NUDGE = (
    "Continue the task using tools until it is fully complete. "
    "Call finish_task only when everything requested is done."
)


def _plan_current_task(mem: TaskMemory) -> str:
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes

        active = active_nodes(mem.plan_nodes)
        if active:
            return active[0].task
    if mem.subtasks:
        return mem.subtasks[0]
    return ""


def _make_plan_progress_event(mem: TaskMemory, step: int) -> AgentEvent:
    total = mem.plan_total_steps or len(mem.subtasks) or len(mem.plan_nodes)
    if mem.plan_nodes:
        done = sum(1 for n in mem.plan_nodes if n.status in {"done", "skipped"})
    else:
        done = max(0, total - len(mem.subtasks))
    metadata: dict[str, Any] = {
        "step": step,
        "subtasks": list(mem.subtasks),
        "completed_index": done,
        "subtask_total": total,
    }
    if mem.plan_nodes:
        metadata["plan_nodes"] = [n.to_dict() for n in mem.plan_nodes]
        metadata["reasoning"] = mem.plan_reasoning
    return AgentEvent(type="plan_progress", content="", metadata=metadata)


def _inject_plan_nudge(mem: TaskMemory, *, force: bool = False) -> None:
    task = _plan_current_task(mem)
    if not task:
        _inject_execution_nudge(mem)
        return
    nudge = (
        f"Focus on the CURRENT plan step only: {task}. "
        "Use tools to complete it, then call complete_plan_step with a brief summary. "
        "Do not skip ahead or call finish_task until ALL plan steps are done."
    )
    if not force and mem.messages:
        last = mem.messages[-1]
        if last.get("role") == "user" and task in str(last.get("content", "")):
            return
    mem.add_user_message(nudge)
    mem.invalidate_llm_view()


def _inject_execution_nudge(mem: TaskMemory) -> None:
    if mem.messages:
        last = mem.messages[-1]
        if last.get("role") == "user" and _EXECUTION_NUDGE in str(last.get("content", "")):
            return
    mem.add_user_message(_EXECUTION_NUDGE)
    mem.invalidate_llm_view()


def _maybe_continue_executing(
    mem: TaskMemory,
    step: int,
    goal: str,
    registry: ToolRegistry,
    llm: LLMClient,
    *,
    content: str,
) -> Iterator[AgentEvent]:
    if not _should_continue_after_text(mem):
        return False
    if _has_pending_execution(mem):
        _inject_plan_nudge(mem)
    else:
        _inject_execution_nudge(mem)
    _refresh_system_prompt(mem, registry, goal=goal)
    mem.resume_step = step + 1
    status = AgentEvent(
        type="status",
        content="Agent stopped early; continuing with remaining work...",
        metadata={"step": step, "auto_continue": True},
    )
    mem.record_event(status)
    yield status
    yield from _yield_checkpoint_helper(mem, step)
    return True


def _yield_checkpoint_helper(mem: TaskMemory, step: int) -> Iterator[AgentEvent]:
    settings = get_settings()
    interval = settings.session_checkpoint_steps
    if interval <= 0 or step % interval != 0:
        return
    event = AgentEvent(type="checkpoint", content="", metadata={"step": step})
    mem.record_event(event)
    yield event


def _latest_user_goal(mem: TaskMemory) -> str:
    for message in reversed(mem.messages):
        if message.get("role") == "user":
            return str(message.get("content", ""))
    return ""


def _is_final_answer(content: str) -> bool:
    return content.strip().startswith(FINAL_ANSWER_PREFIX)


def _extract_final_answer(content: str) -> str:
    text = content.strip()
    if text.startswith(FINAL_ANSWER_PREFIX):
        return text[len(FINAL_ANSWER_PREFIX) :].strip()
    return text


def _has_pending_execution(mem: TaskMemory) -> bool:
    if mem.plan_nodes:
        from agent.reasoning.plan import active_nodes, ready_nodes

        if active_nodes(mem.plan_nodes) or ready_nodes(mem.plan_nodes):
            return True
        return any(n.status not in ("done", "skipped") for n in mem.plan_nodes)
    if mem.subtasks:
        return True
    return False


def _text_answer_body(content: str) -> str:
    text = content.strip()
    if _is_final_answer(text):
        return _extract_final_answer(text)
    return text


def _emit_text_as_final(
    mem: TaskMemory,
    step: int,
    content: str,
    *,
    via: str = "text_reply",
) -> Iterator[AgentEvent]:
    """Promote a plain-text model reply into a user-visible final answer."""
    final = _final_content(mem, _text_answer_body(content))
    event = AgentEvent(
        type="final",
        content=final,
        metadata={"step": step, "via": via},
    )
    mem.record_event(event)
    yield event


def _should_stop_with_goal(mem: TaskMemory, *, complete: bool) -> bool:
    if mem.subagent_depth > 0:
        return True
    goal = mem.session_goal
    if goal is None or goal.state != GoalState.Active:
        return True
    if complete and goal.complete_requested:
        return True
    return False


def _goal_auto_resume(
    mem: TaskMemory,
    registry: ToolRegistry,
    *,
    finish_called: bool,
    step_limit_reached: bool = False,
) -> Iterator[AgentEvent]:
    decision = evaluate_continuation(
        mem,
        had_tool_calls=_had_tool_activity(mem) or bool(mem.last_step_tool_names),
        finish_called=finish_called,
        premature_stop=True,
        step_limit_reached=step_limit_reached,
    )
    goal = mem.session_goal
    if goal is None:
        return False

    if decision == GoalContinuation.UsageLimited:
        from agent.goal.daily_usage import get_daily_usage

        usage = get_daily_usage()
        event = make_goal_event(
            "goal_status",
            (
                f"Daily token limit reached ({usage['tokens_used']:,}/{usage['limit']:,}). "
                "Wait until tomorrow or use /goal resume --override-daily."
            ),
            goal=goal,
        )
        mem.record_event(event)
        yield event
        return False

    if decision == GoalContinuation.BudgetLimited:
        event = make_goal_event(
            "goal_status",
            "Goal budget exhausted. Use /goal resume +500k to continue.",
            goal=goal,
        )
        mem.record_event(event)
        yield event
        return False

    if decision == GoalContinuation.Blocked:
        event = make_goal_event(
            "goal_status",
            f"Goal blocked: {goal.blocker_fingerprint or 'unknown'}",
            goal=goal,
        )
        mem.record_event(event)
        yield event
        return False

    if decision != GoalContinuation.AutoResume:
        return False

    inject_continuation_prompt(mem, goal)
    goal.resume_count += 1
    _refresh_system_prompt(mem, registry, goal=goal.description)
    event = make_goal_event(
        "goal_resume",
        f"Auto-resuming session goal ({goal.resume_count}/{goal.max_auto_resumes})",
        goal=goal,
    )
    mem.record_event(event)
    yield event
    return True


def event_to_sse(event: AgentEvent) -> str:
    payload: dict[str, Any] = {
        "type": event.type,
        "content": event.content,
        "metadata": event.metadata,
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
