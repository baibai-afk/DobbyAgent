from __future__ import annotations

from typing import Any

from rich.text import Text

from agent.branding import APP_NAME
from agent.memory import AgentEvent

MODEL_CONTEXT_LIMITS: dict[str, int] = {
    "gpt-4o-mini": 128_000,
    "gpt-4o": 128_000,
    "claude-3-5-sonnet-20241022": 200_000,
    "deepseek/deepseek-chat": 64_000,
}


def context_pct(total_tokens: int, model: str) -> int | None:
    limit = MODEL_CONTEXT_LIMITS.get(model)
    if not limit or total_tokens <= 0:
        return None
    return min(100, int(total_tokens * 100 / limit))


def format_header_stats(
    total_tokens: int,
    cost: float,
    model: str,
    *,
    prompt_profile: str | None = None,
) -> str:
    pct = context_pct(total_tokens, model)
    parts = [f"{total_tokens:,}"]
    if pct is not None:
        parts.append(f"{pct}%")
    parts.append(f"(${cost:.2f})")
    parts.append(prompt_profile or "default")
    return "  ".join(parts)


def format_goal_bar(goal) -> str:
    if goal is None:
        return "[dim][Goal: —][/dim]"
    filled = min(10, max(0, goal.budget_pct // 10))
    bar = "█" * filled + "░" * (10 - filled)
    desc = goal.description[:36] + ("…" if len(goal.description) > 36 else "")
    return (
        f"[accent][Goal: {goal.state.value}][/] {desc}  "
        f"{bar} {goal.tokens_used:,}/{goal.token_budget:,} ({goal.budget_pct}%)"
    )


def render_user_message(goal: str) -> Text:
    text = Text()
    text.append(goal, style="on #1a1a1a white")
    return text


def _arg_summary(tool: str, args: dict[str, Any]) -> str:
    if tool in {"read_file", "write_file", "edit_file", "list_directory"}:
        return str(args.get("path", ""))
    if tool == "search_files":
        pattern = args.get("pattern", "")
        query = args.get("query")
        if query:
            return f'"{pattern}" query="{query}"'
        return f'"{pattern}"'
    if tool == "run_command":
        return str(args.get("command", ""))[:120]
    if tool == "run_python":
        if args.get("path"):
            return str(args["path"])
        code = str(args.get("code", ""))
        return code[:80].replace("\n", " ")
    if tool == "load_skill":
        return str(args.get("name", ""))
    if tool == "save_skill":
        return str(args.get("name", ""))
    if tool == "web_search":
        return str(args.get("query", ""))[:80]
    if tool == "browser_navigate":
        return str(args.get("url", ""))[:120]
    if tool == "analyze_image":
        return str(args.get("path", ""))
    if tool.startswith("mcp_"):
        return ", ".join(f"{k}={v!r}" for k, v in list(args.items())[:3])
    if not args:
        return ""
    return ", ".join(f"{k}={v!r}" for k, v in list(args.items())[:2])


def _render_tool_call(tool: str, args: dict[str, Any]) -> Text:
    text = Text()
    summary = _arg_summary(tool, args)
    if tool == "read_file":
        text.append("→ Read ", style="dim")
        text.append(summary, style="dim italic")
    elif tool == "list_directory":
        text.append("→ List ", style="dim")
        text.append(summary or ".", style="dim italic")
    elif tool == "search_files":
        text.append("* Glob ", style="white")
        text.append(summary, style="dim")
    elif tool == "run_command":
        text.append("* Shell ", style="white")
        text.append(summary, style="dim")
    elif tool == "web_search":
        text.append("→ Search ", style="dim")
        text.append(summary, style="dim italic")
    elif tool == "browser_navigate":
        text.append("→ Browse ", style="dim")
        text.append(summary, style="dim italic")
    elif tool in {"write_file", "edit_file"}:
        text.append(f"* {tool} ", style="white")
        text.append(summary, style="dim")
    else:
        text.append(f"* {tool}", style="white")
        if summary:
            text.append(" ")
            text.append(summary, style="dim")
    return text


def _first_line(content: str, max_len: int = 100) -> str:
    line = content.strip().splitlines()[0] if content.strip() else ""
    if len(line) > max_len:
        return line[: max_len - 3] + "..."
    return line


def render_event(event: AgentEvent, *, model: str = "") -> Text | None:
    text = Text()

    if event.type == "thought":
        text.append(event.content)
        return text

    if event.type == "thought_delta":
        return None

    if event.type == "plan":
        lines = [line.strip() for line in event.content.splitlines() if line.strip()]
        for i, line in enumerate(lines):
            if i:
                text.append("\n")
            text.append("* ", style="dim")
            text.append(line, style="white")
        return text

    if event.type == "status":
        text.append(f"~ {event.content}", style="dim")
        return text

    if event.type == "observe":
        text.append(f"~ Observe: {event.content}", style="dim")
        return text

    if event.type == "reflect":
        action = event.metadata.get("action", "")
        suffix = f" [{action}]" if action else ""
        text.append(f"~ Reflect{suffix}: {_first_line(event.content)}", style="dim")
        return text

    if event.type == "replan":
        mode = event.metadata.get("mode", "")
        suffix = f" ({mode})" if mode else ""
        text.append(f"~ Replan{suffix}: {event.content}", style="#5b9cf5")
        return text

    if event.type == "tool_call":
        tool = event.content
        args = event.metadata.get("arguments", {})
        if not isinstance(args, dict):
            args = {}
        return _render_tool_call(tool, args)

    if event.type == "tool_result":
        success = event.metadata.get("success", True)
        label = "ok" if success else "failed"
        tool_name = event.metadata.get("tool", "")
        text.append(f"({label}) ", style="dim")
        if tool_name in {"browser_screenshot", "analyze_image", "generate_image", "text_to_speech"}:
            text.append(event.content.strip(), style="dim")
        else:
            text.append(_first_line(event.content), style="dim")
        return text

    if event.type in {"approval_required", "user_question"}:
        content = event.content
        if event.type == "approval_required":
            content = f"Approval required: {content}"
            warning = event.metadata.get("warning")
            if warning:
                content = f"{content}\n{warning}"
        text.append(f"~ {content}", style="yellow")
        return text

    if event.type == "final":
        text.append(event.content)
        text.append("\n")
        text.append(f"■ {APP_NAME} · ", style="#5b9cf5")
        text.append(model or "agent", style="#5b9cf5 bold")
        return text

    if event.type == "error":
        text.append("Error: ", style="red")
        text.append(event.content.strip(), style="red")
        text.append("\n")
        text.append("(See error panel below — select text or click Copy)", style="dim")
        return text

    if event.type == "step_limit":
        text.append(event.content, style="yellow")
        return text

    if event.type == "interrupted":
        text.append(f"~ {event.content}", style="yellow")
        return text

    if event.type == "usage":
        return None

    if event.type in {"goal_status", "goal_resume"}:
        text.append(f"~ {event.content}", style="#5b9cf5")
        return text

    if event.type == "skill_created":
        path = event.metadata.get("path", "")
        text.append(f"~ {event.content}", style="#5b9cf5")
        if path:
            text.append(f" → {path}", style="dim")
        return text

    if event.type == "subagent_start":
        role = event.metadata.get("role", "agent")
        text.append(f"[{role}] ", style="#5b9cf5 bold")
        text.append(event.content, style="dim")
        return text

    if event.type == "subagent_step":
        role = event.metadata.get("role", "agent")
        sub_type = event.metadata.get("sub_type", "")
        text.append(f"[{role}] ", style="#5b9cf5")
        if sub_type == "tool_call":
            args = event.metadata.get("arguments", {})
            if not isinstance(args, dict):
                args = {}
            return _render_tool_call(event.content, args)
        text.append(_first_line(event.content), style="dim")
        return text

    if event.type == "subagent_done":
        role = event.metadata.get("role", "agent")
        success = event.metadata.get("success", True)
        label = "done" if success else "failed"
        text.append(f"[{role}] ({label}) ", style="#5b9cf5")
        text.append(_first_line(event.content), style="dim")
        return text

    return None
