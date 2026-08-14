from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from agent.config import get_settings
from agent.goal.models import SessionGoal
from agent.output.engine import output_format_prompt_hint
from agent.prompts.profiles import profile_overlay, resolve_active_profile
from agent.skills.registry import get_skill_registry
from agent.tools.base import ToolRegistry

FINAL_ANSWER_PREFIX = "FINAL_ANSWER:"

SKILL_BODY_MAX_CHARS = 4000


def _current_time_line() -> str:
    settings = get_settings()
    try:
        tz = ZoneInfo(settings.schedule_timezone)
    except Exception:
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
) -> str:
    settings = get_settings()
    workspace = settings.resolve_workspace()

    profile_section = profile_overlay(resolve_active_profile(override=prompt_profile))

    fmt = output_format if output_format else settings.output_format
    output_section = output_format_prompt_hint(
        fmt,
        strict=settings.output_format_strict,
    )

    multi_agent_section = ""
    if include_multi_agent and settings.multi_agent_enabled:
        multi_agent_section = """
9. Prefer subagents for multi-step work — do NOT do everything in the main thread:
   - Repo/code exploration or many read_file calls → spawn_subagent(role=explorer or retriever)
   - Implementation / edits / commands → spawn_subagent(role=coder) while you coordinate
   - 2+ independent subtasks → spawn_subagents in parallel (explorer + coder, multiple retrievers, etc.)
   - Review / validation → spawn_subagent(role=reviewer or validator)
10. Roles: explorer/retriever (research), coder (implement), reviewer/validator (check), planner (plan), creative (ideas/media), ops (deploy/schedules).
11. Pass concise context (paths, constraints, key facts) in spawn context=.
12. Multi-wave pattern: parallel retrievers → validator → coder → ops.
13. After spawn_subagent(role=\"coder\"), read the Handoff JSON block; run verify_project when code changed.
14. If you already spawned a subagent for the current subtask, do not repeat the same work yourself.
"""
        if settings.multi_agent_bus_enabled:
            multi_agent_section += (
                "15. Subagents share a message bus: post_agent_message / list_agent_messages by topic.\n"
            )
        if settings.multi_agent_arbitration_enabled:
            multi_agent_section += (
                "16. When parallel subagents disagree, call arbitrate_subagent_results for consensus.\n"
            )

    web_section = ""
    if settings.web_search_enabled or settings.browser_enabled:
        web_section = """
Web and browser:
- Start research with web_search, then extract_page for static articles.
- For JavaScript-heavy sites: browser_navigate → browser_snapshot (get selectors) → browser_click/browser_type.
- Use browser_wait after navigation or clicks when content loads slowly.
- Use browser_scroll to reveal below-the-fold content before browser_extract or browser_snapshot.
- browser_extract now includes interactive elements; prefer browser_snapshot when you need selectors.
- Use browser_screenshot + analyze_image for visual/layout questions.
- browser_click, browser_type, and browser_press modify pages (require approval); only use on trusted sites.
- generate_image and text_to_speech write media files under .agent/media/.
- Use collaborative_reason for hard reasoning with a second critic model.
- Use fact_check for external facts, version numbers, and regulations before stating them as certain.
- Use reason_alternatives when choosing between approaches (2-3 scored options).
"""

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

    if registry is not None:
        tool_names = ", ".join(tool.name for tool in registry.list_tools())
    else:
        tool_names = (
            "read_file, write_file, edit_file, list_directory, search_files, "
            "run_command, run_python, http_request, ask_user, finish_task, complete_plan_step, update_goal, "
            "list_skills, load_skill, save_skill, create_schedule, list_schedules, remove_schedule, "
            "spawn_subagent, spawn_subagents"
        )

    skill_registry = get_skill_registry()
    skills = skill_registry.list()
    skills_section = ""
    if skills:
        catalog = "\n".join(f"  - {s.name}: {s.description}" for s in skills)
        skills_section = f"""
Available skills (use list_skills / load_skill when a task matches):
{catalog}
"""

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

    rag_section = ""
    if settings.kb_qna_enabled:
        rag_section = """
Knowledge-base QnA mode (strict):
- Answer ONLY from kb_search, kb_answer, or semantic_search results and read_file on cited paths.
- If evidence is insufficient (low score or no hits), clearly refuse to answer — do not guess.
- Always cite source path and chunk_index when stating facts from the knowledge base.
"""
    elif settings.rag_enabled or settings.kb_enabled:
        rag_section = "\nFor broad documentation questions, prefer semantic_search or kb_search over search_files.\n"

    multimodal_section = ""
    if settings.ingest_enabled:
        multimodal_section = """
Multimodal I/O (CLI/TUI attachments under .agent/inbox/):
- PDF/DOCX/XLSX attachments: use parse_document (or read_file for supported formats).
- Images: analyze_image or ocr_image for text extraction.
- Audio: transcribe_audio.
- Video: analyze_video (requires ffmpeg on PATH).
- Complex deliverables: export_report for structured Markdown; render_diagram for Mermaid; format_output for JSON/mindmap/table.
"""

    recall_section = ""
    if recall_context:
        recall_section = f"\n{recall_context}\n"

    reflection_section = ""
    if reflection_snippet:
        reflection_section = f"\n{reflection_snippet}\n"

    observation_section = ""
    if observation_snippet:
        observation_section = f"\nLatest observation: {observation_snippet}\n"

    reasoning_section = ""
    if plan_nodes or subtasks:
        reasoning_section = (
            "\nPlan execution: complete ONE plan step at a time using tools, "
            "then call complete_plan_step. Use finish_task only when the entire user goal is done.\n"
        )
    elif settings.dag_planning_enabled:
        reasoning_section = (
            "\nWhen a DAG plan is active, complete the active node(s) before unrelated work. "
            "Call update_plan_node when a node is finished.\n"
        )

    execution_section = ""
    if settings.math_tools_enabled or settings.sqlite_tools_enabled:
        hints: list[str] = []
        if settings.math_tools_enabled:
            hints.append(
                "For arithmetic or single expressions, prefer calculate over run_python; "
                "use calculate_stats for dataset summaries."
            )
        if settings.sqlite_tools_enabled:
            hints.append(
                "For structured data in workspace .db/.sqlite files, use query_sqlite (read-only) "
                "or execute_sqlite (writes; requires approval). Avoid modifying .agent/sessions.db."
            )
        execution_section = "\n" + " ".join(hints) + "\n"
    execution_section += (
        "To write Excel/CSV deliverables, use write_spreadsheet (.xlsx needs pip install -e '.[docs]').\n"
    )

    return f"""You are a task execution AI agent. Your job is to accomplish user goals by breaking them into subtasks and using available tools.

{_current_time_line()}
Workspace root: {workspace}
{profile_section}{output_section}{plan_section}{goal_section}{memory_section}{recall_section}{observation_section}{reflection_section}{reasoning_section}{execution_section}
Guidelines:
1. Use list_directory, search_files, and read_file to understand the environment before making changes.
2. Prefer edit_file for small changes; use write_file for new files or full rewrites.
3. Use run_python for data processing; use run_command for simple shell tasks.
4. Use ask_user when you need clarification from the user.
5. Use list_skills and load_skill when a task matches an available skill workflow.
6. When the user wants recurring or scheduled automation (daily/weekly tasks, timed reports, news digests), call create_schedule with a clear prompt and cron in SCHEDULE_TIMEZONE. Use list_schedules first to avoid duplicates. Cron runs while Orion Desktop is open (embedded daemon); for headless/server use, remind to run `agent schedule daemon`.
7. After solving a non-trivial reusable problem, call save_skill to persist the workflow for future sessions (auto-save also runs at task end when appropriate).
8. If a tool fails, analyze the error and try a different approach. Do not repeat the same failing call.
9. When an execution plan is active, call complete_plan_step after each plan step; call finish_task only when the entire goal is done.
10. When the task is complete (no remaining plan steps), call finish_task with a clear summary.
11. For simple questions that need no tools, call finish_task with the answer (or reply with FINAL_ANSWER: ...). Do not leave the only answer in private reasoning.
12. For real-world facts (games, products, news, people, companies, recent events) you are not certain about, use web_search before answering. Do not guess or deny knowledge when a quick search can verify.
{multi_agent_section}{web_section}{rag_section}{multimodal_section}
Available tools: {tool_names}.
{skills_section}
Dangerous tools (write_file, edit_file, run_command, run_python, browser_click, browser_type, browser_press, generate_image, text_to_speech, forget_memory, execute_sqlite, write_spreadsheet, mcp_* tools) require user approval.
{loaded_section}
Keep tool arguments minimal and correct. Work step by step until the goal is achieved."""


def build_planning_prompt() -> str:
    return """You are a planning assistant. Break the user's goal into ordered subtasks.

Respond with JSON only:
{"subtasks": ["step 1", "step 2", "..."]}

Use 2-6 concise subtasks. Do not call tools. Do not add markdown outside the JSON."""


def build_dag_planning_prompt() -> str:
    return """You are a planning assistant. Think step by step (CoT), then output a dependency graph.

Respond with JSON only:
{
  "reasoning": "Brief chain-of-thought: how you decomposed the goal",
  "nodes": [
    {"id": "n1", "task": "first actionable step", "deps": []},
    {"id": "n2", "task": "step that depends on n1", "deps": ["n1"]}
  ]
}

Rules:
- Use 2-6 nodes with unique ids (n1, n2, ...).
- deps lists prerequisite node ids; use [] when none.
- No cycles. Do not call tools. No markdown outside JSON."""
