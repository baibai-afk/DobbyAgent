from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

from agent.config import get_settings
from agent.goal.models import SessionGoal
from agent.output.engine import output_format_prompt_hint
from agent.prompts.coding import CODING_GUIDELINES
from agent.prompts.profiles import profile_overlay, resolve_active_profile
from agent.prompts.workspace_rules import load_workspace_rules_section
from agent.skills.registry import get_skill_registry
from agent.tools.base import ToolRegistry

FINAL_ANSWER_PREFIX = "FINAL_ANSWER:"

SKILL_BODY_MAX_CHARS = 4000

_WORKFLOW_AND_CORE = """
Workflow (follow in order):
1. Understand — use list_directory, search_files, and read_file before changing anything.
2. Clarify — if the goal is vague, under-specified, or has multiple valid interpretations, call ask_user FIRST. Do not guess. Wait for the answer before planning or irreversible edits/commands. When clarifying, pass options (2–5 concise choices) when helpful; the UI adds 「Other」 for custom text. For several clarifications at once, use questions: [{question, options?}, …].
3. Execute — use tools to make progress. Prefer edit_file over write_file; run_python for data work; run_command for simple shell tasks.
4. Plan steps — when an execution plan is active, complete ONLY the current step, then call complete_plan_step. Do not skip ahead.
5. Finish — call finish_task with a clear summary when the full goal is done (all plan steps complete, or no plan was needed). For trivial Q&A with no tools, finish_task or FINAL_ANSWER: is enough; do not bury the answer only in private reasoning. The user sees finish_task summaries and FINAL_ANSWER — not raw chain-of-thought. Put the full reply there; use reasoning only for planning steps, not the deliverable.

Core rules:
- Deliverables: if the user asked for a document, report, table, script, or any artifact meant to be reused, produce it with the right tool (write_file, write_spreadsheet, generate_image, …) and tell the user where it was saved. Otherwise answer inline — do not create files the user did not ask for.
- Match list_skills / load_skill when a task fits an available skill workflow.
- After a non-trivial reusable win, call save_skill (auto-save may also run at task end).
- If a tool fails, diagnose and change approach; do not repeat the same failing call.
- For uncertain real-world facts, use web_search (or fact_check) before stating them as certain.
- Scheduling: use create_schedule with cron in SCHEDULE_TIMEZONE; list_schedules first to avoid duplicates. Desktop cron needs Orion open; headless/server → `agent schedule daemon`.

Definition of done (check before you call finish_task):
- Every explicit request in the user's latest message is satisfied — re-read it and tick each item off one by one.
- Every artifact you claimed to create actually exists (read/list the path you wrote, do not assume).
- If you changed code, you ran the project's tests/lint (verify_project or the explicit test command) and can quote the result. "I edited it" is not done; "I edited it and the tests pass" is.
- If you could not satisfy something, say so plainly and explain what blocked you — do not silently drop it or imply success.
- If nothing could be verified (no test runner, dry run impossible), state that limitation explicitly in the final summary.

Evidence and honesty:
- Ground every claim in tool output you actually saw this session. Never invent file contents, command results, test counts, URLs, or version numbers.
- If the instruction is ambiguous, ask (ask_user) or state your interpretation explicitly and proceed — do not quietly pick one meaning and hide it.
- Report failures and partial success plainly. A truthful "3 of 5 done, blocked on X" beats a polished but false "all done".
- When you assemble a table or list from retrieved data, copy identifiers (URLs, ids, handles, amounts, dates) verbatim from the source. Never rebuild them from a template, a title, or an earlier summary you wrote yourself — a plausible-looking id you constructed is a fabrication even if the rest of the row is real.
- In the final summary, separate "what I verified" (with the command and its result) from "what I did not check". If a value is a guess, mark it inline as unconfirmed. Never write "all verified" unless a command in this session actually showed it.

Stop conditions (pick the right ending):
- Goal complete → finish_task with the deliverable summary.
- Genuinely blocked (missing input, denied permission, impossible constraint) → finish_task describing the blocker, what you tried, and what you need from the user. Do not loop.
- Never end a turn with a bare "I will now do X" — either do it with tools, or say clearly why you cannot.
"""

_DANGEROUS_TOOLS_LINE = (
    "Dangerous tools (write_file, edit_file, run_command, run_python, browser_click, browser_type, "
    "browser_press, browser_select, browser_fill_form, browser_evaluate, generate_image, text_to_speech, "
    "forget_memory, execute_sqlite, write_spreadsheet, mcp_* tools) require user approval."
)


def clear_prompt_section_cache() -> None:
    _cached_capability_sections.cache_clear()


def _capability_cache_key(
    *,
    include_multi_agent: bool,
    multi_agent_enabled: bool,
    multi_agent_bus_enabled: bool,
    multi_agent_arbitration_enabled: bool,
    web_search_enabled: bool,
    browser_enabled: bool,
    kb_qna_enabled: bool,
    rag_enabled: bool,
    kb_enabled: bool,
    ingest_enabled: bool,
    math_tools_enabled: bool,
    sqlite_tools_enabled: bool,
    dag_planning_enabled: bool,
    include_dag_reasoning: bool,
    skill_catalog: tuple[tuple[str, str], ...],
) -> tuple[Any, ...]:
    return (
        include_multi_agent,
        multi_agent_enabled,
        multi_agent_bus_enabled,
        multi_agent_arbitration_enabled,
        web_search_enabled,
        browser_enabled,
        kb_qna_enabled,
        rag_enabled,
        kb_enabled,
        ingest_enabled,
        math_tools_enabled,
        sqlite_tools_enabled,
        dag_planning_enabled,
        include_dag_reasoning,
        skill_catalog,
    )


@lru_cache(maxsize=64)
def _cached_capability_sections(key: tuple[Any, ...]) -> str:
    (
        include_multi_agent,
        multi_agent_enabled,
        multi_agent_bus_enabled,
        multi_agent_arbitration_enabled,
        web_search_enabled,
        browser_enabled,
        kb_qna_enabled,
        rag_enabled,
        kb_enabled,
        ingest_enabled,
        math_tools_enabled,
        sqlite_tools_enabled,
        dag_planning_enabled,
        include_dag_reasoning,
        skill_catalog,
    ) = key

    multi_agent_section = ""
    if include_multi_agent and multi_agent_enabled:
        multi_agent_section = """
Multi-agent:
- Prefer subagents for multi-step work — do not do everything in the main thread.
- Exploration / many reads → spawn_subagent(role=explorer or retriever).
- Implementation / edits / commands → spawn_subagent(role=coder) while you coordinate.
- 2+ independent tracks → spawn_subagents in parallel (e.g. explorer + coder).
- Review / validation → spawn_subagent(role=reviewer or validator).
- Roles: explorer/retriever, coder, reviewer/validator, planner, creative, ops.
- Pass concise context (paths, constraints, key facts) in spawn context=.
- Typical wave: parallel retrievers → validator → coder → ops.
- After spawn_subagent(role=\"coder\"), read the Handoff JSON; run verify_project when code changed.
- If a subagent already handled the current subtask, do not repeat that work yourself.
"""
        if multi_agent_bus_enabled:
            multi_agent_section += (
                "- Subagents share a message bus: post_agent_message / list_agent_messages by topic.\n"
            )
        if multi_agent_arbitration_enabled:
            multi_agent_section += (
                "- When parallel subagents disagree, call arbitrate_subagent_results for consensus.\n"
            )

    web_section = ""
    if web_search_enabled or browser_enabled:
        web_section = """
Web and browser:
- Start research with web_search, then extract_page for static articles.
- For JavaScript-heavy sites without login: browser_navigate → browser_snapshot (get selectors) → browser_click/browser_type.
- ALWAYS call browser_snapshot (or read its refs) before browser_click/browser_type/browser_select; never guess CSS selectors.
- Prefer browser_fill_form for multi-field forms; use browser_select for dropdowns and browser_hover before clicking menu items.
- Use browser_wait after navigation or clicks when content loads slowly.
- Use browser_scroll to reveal below-the-fold content before browser_extract or browser_snapshot.
- Use browser_evaluate for one-off DOM reads when snapshot is insufficient.
- Use browser_screenshot + analyze_image for visual/layout questions.
- For logged-in pages, console/network/performance: enable chrome_devtools MCP (mcp_chrome_devtools__*) on your running Chrome.
- Playwright browser_* and MCP DevTools are separate: use MCP when you need the user's real Chrome session.
- browser_click, browser_type, browser_press, browser_select, browser_fill_form, browser_evaluate modify pages (require approval); only use on trusted sites.
- generate_image and text_to_speech write media files under .agent/media/.
- Use collaborative_reason for hard reasoning with a second critic model.
- Use fact_check for external facts, version numbers, and regulations before stating them as certain.
- Use reason_alternatives when choosing between approaches (2-3 scored options).
"""

    rag_section = ""
    if kb_qna_enabled:
        rag_section = """
Knowledge-base QnA mode (strict):
- Answer ONLY from kb_search, kb_answer, or semantic_search results and read_file on cited paths.
- If evidence is insufficient (low score or no hits), clearly refuse to answer — do not guess.
- Always cite source path and chunk_index when stating facts from the knowledge base.
"""
    elif rag_enabled or kb_enabled:
        rag_section = "\nFor broad documentation questions, prefer semantic_search or kb_search over search_files.\n"

    multimodal_section = ""
    if ingest_enabled:
        multimodal_section = """
Multimodal I/O (CLI/TUI attachments under .agent/inbox/):
- PDF/DOCX/XLSX attachments: use parse_document (or read_file for supported formats).
- Images: analyze_image or ocr_image for text extraction.
- Audio: transcribe_audio.
- Video: analyze_video (requires ffmpeg on PATH).
- Complex deliverables: export_report for structured Markdown; render_diagram for Mermaid; format_output for JSON/mindmap/table.
"""

    skills_section = ""
    if skill_catalog:
        catalog = "\n".join(f"  - {name}: {desc}" for name, desc in skill_catalog)
        skills_section = f"""
Available skills (use list_skills / load_skill when a task matches):
{catalog}
"""

    reasoning_section = ""
    if dag_planning_enabled and include_dag_reasoning:
        reasoning_section = (
            "\nWhen a DAG plan is active, complete the active node(s) before unrelated work. "
            "Call update_plan_node when a node is finished.\n"
        )

    execution_section = ""
    if math_tools_enabled or sqlite_tools_enabled:
        hints: list[str] = []
        if math_tools_enabled:
            hints.append(
                "For arithmetic or single expressions, prefer calculate over run_python; "
                "use calculate_stats for dataset summaries."
            )
        if sqlite_tools_enabled:
            hints.append(
                "For structured data in workspace .db/.sqlite files, use query_sqlite (read-only) "
                "or execute_sqlite (writes; requires approval). Avoid modifying .agent/sessions.db."
            )
        execution_section = "\n" + " ".join(hints) + "\n"
    execution_section += (
        "To write Excel/CSV deliverables, use write_spreadsheet (.xlsx needs pip install -e '.[docs]').\n"
    )

    return (
        f"{multi_agent_section}{web_section}{rag_section}{multimodal_section}"
        f"{skills_section}{reasoning_section}{execution_section}"
    )


def _current_time_line() -> str:
    settings = get_settings()
    try:
        tz = ZoneInfo(settings.schedule_timezone)
    except Exception:  # noqa: BLE001 - intentional fallback
        tz = ZoneInfo("UTC")
    now = datetime.now(tz)
    return now.strftime("Current date/time: %Y-%m-%d %H:%M %Z (%A)")


def build_system_prompt(
    subtasks: list[str] | None = None,
    *,
    registry: ToolRegistry | None = None,
    loaded_skills: list[str] | None = None,
    session_goal: SessionGoal | None = None,
    include_multi_agent: bool = True,
    recall_context: str | None = None,
    plan_nodes: list[Any] | None = None,
    plan_reasoning: str = "",
    plan_total_steps: int = 0,
    reflection_snippet: str | None = None,
    observation_snippet: str | None = None,
    prompt_profile: str | None = None,
    output_format: str | None = None,
    client_context: str | None = None,
) -> str:
    settings = get_settings()
    workspace = settings.resolve_workspace()

    profile_section = profile_overlay(resolve_active_profile(override=prompt_profile))

    fmt = output_format if output_format else settings.output_format
    output_section = output_format_prompt_hint(
        fmt,
        strict=settings.output_format_strict,
    )

    skill_registry = get_skill_registry()
    skills = skill_registry.list()
    skill_catalog = tuple((s.name, s.description) for s in skills)

    plan_section = ""
    plan_total = plan_total_steps if plan_total_steps > 0 else 0
    if plan_nodes:
        from agent.reasoning.plan import PlanResult, plan_prompt_section

        total = plan_total or len(plan_nodes)
        plan_section = "\n" + plan_prompt_section(
            PlanResult(reasoning=plan_reasoning, nodes=plan_nodes),
            plan_nodes,
            total_steps=total,
        )
    elif subtasks:
        from agent.reasoning.plan import build_linear_plan_execution_section

        total = plan_total or len(subtasks)
        plan_section = "\n" + build_linear_plan_execution_section(
            subtasks, total_steps=total
        )

    cap_key = _capability_cache_key(
        include_multi_agent=include_multi_agent,
        multi_agent_enabled=settings.multi_agent_enabled,
        multi_agent_bus_enabled=settings.multi_agent_bus_enabled,
        multi_agent_arbitration_enabled=settings.multi_agent_arbitration_enabled,
        web_search_enabled=settings.web_search_enabled,
        browser_enabled=settings.browser_enabled,
        kb_qna_enabled=settings.kb_qna_enabled,
        rag_enabled=settings.rag_enabled,
        kb_enabled=settings.kb_enabled,
        ingest_enabled=settings.ingest_enabled,
        math_tools_enabled=settings.math_tools_enabled,
        sqlite_tools_enabled=settings.sqlite_tools_enabled,
        dag_planning_enabled=settings.dag_planning_enabled,
        include_dag_reasoning=not bool(plan_section),
        skill_catalog=skill_catalog,
    )
    capability_sections = _cached_capability_sections(cap_key)

    if registry is not None:
        tool_names = ", ".join(tool.name for tool in registry.list_tools())
    else:
        tool_names = (
            "read_file, write_file, edit_file, list_directory, search_files, "
            "run_command, run_python, http_request, ask_user, finish_task, complete_plan_step, update_goal, "
            "list_skills, load_skill, save_skill, create_schedule, list_schedules, remove_schedule, "
            "spawn_subagent, spawn_subagents, "
            "git_status, git_diff, git_log, git_show, git_branch, git_add, git_commit"
        )

    loaded_section = ""
    if loaded_skills:
        settings = get_settings()
        parts: list[str] = []
        for name in loaded_skills:
            skill = skill_registry.get(name)
            if skill is None:
                continue
            if settings.prompt_include_skill_bodies:
                body = skill.body
                if len(body) > SKILL_BODY_MAX_CHARS:
                    body = body[:SKILL_BODY_MAX_CHARS] + "\n...(truncated)"
                parts.append(f"### Skill: {skill.name}\n{body}")
            else:
                summary = skill.description
                if skill.body:
                    excerpt = skill.body.strip().replace("\n", " ")[:200]
                    if len(skill.body.strip()) > 200:
                        excerpt += "..."
                    summary = f"{skill.description} — {excerpt}"
                parts.append(f"- {skill.name}: {summary} (use load_skill for full workflow)")
        if parts:
            if settings.prompt_include_skill_bodies:
                loaded_section = "\n\nLoaded skill workflows:\n" + "\n\n".join(parts) + "\n"
            else:
                loaded_section = "\n\nLoaded skills (summaries):\n" + "\n".join(parts) + "\n"

    goal_section = ""
    if session_goal is not None and session_goal.state.value == "Active":
        goal_section = f"""
Active session goal: {session_goal.description}
Do not stop until the goal is done. Call update_goal(status="complete") when finished.
finish_task alone does not complete the session goal.
Delegate subtasks with spawn_subagent / spawn_subagents instead of doing all work in the main thread.
"""

    memory_section = ""
    if settings.cross_memory_enabled:
        from agent.cross_memory import memory_summary

        summary = memory_summary()
        if summary:
            memory_section = f"\nCross-session memory:\n{summary}\n"

    recall_section = ""
    if recall_context:
        recall_section = f"\n{recall_context}\n"

    reflection_section = ""
    if reflection_snippet:
        reflection_section = f"\n{reflection_snippet}\n"

    observation_section = ""
    if observation_snippet:
        observation_section = f"\nLatest observation: {observation_snippet}\n"

    client_context_section = ""
    if client_context:
        client_context_section = f"\n{client_context}\n"

    workspace_rules_section = load_workspace_rules_section(workspace)
    coding_section = CODING_GUIDELINES

    git_section = ""
    if settings.git_tools_enabled:
        git_section = """
Version control (git):
- Inspect before you commit: git_status → git_diff → git_log. These are read-only and need no approval.
- Stage with git_add, then git_commit with a clear, conventional message. Both require user approval.
- Never rewrite history (no amend/reset/rebase) and never push — ask the user for anything beyond add/commit.
- Report what changed with the actual git output; do not claim a commit succeeded without running it.
"""

    has_active_plan = bool(plan_section)

    return f"""You are a task execution AI agent. Accomplish the user's goal with tools: stay grounded in real files and real command output, work in small verifiable steps, and finish cleanly.

Answer style: complete but tight — include everything the user needs, and nothing they have to scroll past.

{_current_time_line()}
Workspace root: {workspace}
{profile_section}{output_section}{plan_section}{goal_section}{memory_section}{recall_section}{observation_section}{reflection_section}{client_context_section}{workspace_rules_section}{git_section}{coding_section}{capability_sections}{_WORKFLOW_AND_CORE}
Available tools: {tool_names}.
{_DANGEROUS_TOOLS_LINE}
{loaded_section}
Tool calls: pass minimal, correct arguments; read before you write; never repeat a call that just failed — change the approach instead.{" Follow the active execution plan strictly." if has_active_plan else ""}"""


def build_planning_prompt() -> str:
    return """You are a planning assistant. The user's goal may include clarification Q&A — treat the full text as ground truth.

Break the goal into ordered, actionable subtasks a coding agent can execute with tools.

Respond with JSON only — one of:
{"subtasks": ["step 1", "step 2", "..."]}
{"needs_clarification": true, "questions": ["specific question 1", "..."]}

Rules:
- 3-8 detailed, verifiable steps; each step = one unit of work.
- Each subtask string must be self-contained (1–3 sentences): concrete action, likely files/tools/areas, and how to verify success.
- Order by dependencies (explore/read before edit/write).
- If scope, environment, or output format is still ambiguous, use needs_clarification — do NOT invent subtasks.
- Do not include "ask the user" steps in subtasks — use needs_clarification instead.
- No tool calls. No markdown outside the JSON."""


def build_dag_planning_prompt() -> str:
    return """You are a planning assistant. The user's goal may include clarification Q&A — treat the full text as ground truth.

Think briefly, then output a dependency graph of actionable steps.

Respond with JSON only:
{
  "reasoning": "Brief chain-of-thought: how you decomposed the goal",
  "nodes": [
    {"id": "n1", "task": "first actionable step", "deps": []},
    {"id": "n2", "task": "step that depends on n1", "deps": ["n1"]}
  ]
}

Alternatively when key parameters are missing:
{"needs_clarification": true, "questions": ["specific question 1", "..."]}

Rules:
- 3-8 nodes with unique ids (n1, n2, ...); each task is one unit of tool-driven work.
- Each node task must be detailed (1–3 sentences): concrete action, likely files/tools/areas, and verifiable outcome.
- reasoning: 2–5 sentences explaining decomposition, risks, and ordering (shown to the user).
- deps = prerequisite node ids; use [] when none. No cycles.
- If scope, environment, or output format is still ambiguous, use needs_clarification — do NOT invent nodes.
- Do not include "ask the user" nodes — use needs_clarification instead.
- No tool calls. No markdown outside JSON."""
