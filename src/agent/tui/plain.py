from __future__ import annotations

import json

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax

from agent.memory import AgentEvent

console = Console()


def print_event(event: AgentEvent) -> None:
    if event.type == "status":
        console.print(f"[dim]{event.content}[/dim]")
    elif event.type == "plan":
        console.print(Panel(event.content, title="Plan", border_style="blue"))
    elif event.type == "approval_required":
        warning = event.metadata.get("warning")
        if warning:
            console.print(Panel(warning, title="Warning", border_style="red"))
        console.print(Panel(event.content, title="Approval required", border_style="yellow"))
    elif event.type == "user_question":
        console.print(Panel(event.content, title="Question", border_style="cyan"))
    elif event.type == "thought":
        console.print(Panel(event.content, title="Thought", border_style="dim"))
    elif event.type == "tool_call":
        args = json.dumps(event.metadata.get("arguments", {}), ensure_ascii=False, indent=2)
        console.print(
            Panel(
                Syntax(args, "json", theme="monokai", line_numbers=False),
                title=f"Tool Call: {event.content}",
                border_style="yellow",
            )
        )
    elif event.type == "tool_result":
        tool = event.metadata.get("tool", "tool")
        style = "green" if event.metadata.get("success") else "red"
        console.print(Panel(event.content, title=f"Tool Result: {tool}", border_style=style))
    elif event.type == "final":
        console.print(Panel(Markdown(event.content), title="Final Answer", border_style="green"))
    elif event.type == "error":
        console.print(f"[red]Error:[/red] {event.content}")
    elif event.type == "step_limit":
        console.print(f"[yellow]{event.content}[/yellow]")
    elif event.type == "skill_created":
        path = event.metadata.get("path", "")
        suffix = f" → {path}" if path else ""
        console.print(f"[cyan]{event.content}{suffix}[/cyan]")
    elif event.type == "subagent_start":
        role = event.metadata.get("role", "agent")
        console.print(f"[cyan][{role}][/cyan] {event.content}")
    elif event.type == "subagent_done":
        role = event.metadata.get("role", "agent")
        console.print(f"[cyan][{role}][/cyan] {event.content}")
    elif event.type == "usage":
        meta = event.metadata
        console.print(
            f"[dim]tokens: {meta.get('total_tokens', 0)} "
            f"cost: ${meta.get('cost', 0):.4f}[/dim]"
        )
