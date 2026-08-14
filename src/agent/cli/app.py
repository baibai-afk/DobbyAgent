from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm
from rich.syntax import Syntax
from rich.table import Table

from agent.branding import APP_NAME
from agent.config import (
    all_available_models,
    get_recent_workspaces,
    get_settings,
    reset_settings,
    update_settings,
)
from agent.custom_models import get_custom_models, public_custom_models
from agent.goal.commands import execute_goal_command, format_goal_status
from agent.goal.parser import GoalCommand, parse_budget_token, parse_goal_command
from agent.goal.service import GoalTransitionError
from agent.approval import command_risk_warning, requires_approval
from agent.interaction import apply_answer, apply_approval
from agent.loop import AgentLoop
from agent.mcp.config import load_mcp_config
from agent.mcp.manager import get_mcp_manager
from agent.memory import TaskMemory
from agent.session_store import create_session, delete_session, list_sessions, resolve_session_id, save_session
from agent.cross_memory import memory_path, read_memory, update_memory
from agent.rag.index import index_stats, index_workspace
from agent.templates.packs import apply_template, install_template_pack, list_template_packs
from agent.trace.store import list_runs, load_run, load_run_events, replay_run
from agent.trace.replay_display import render_replay_events, render_run_summary
from agent.prompts.profiles import (
    init_starter_profiles,
    install_prompt_profile,
    list_prompt_profiles,
    load_prompt_profile,
)
from agent.plugins.registry import (
    disable_plugin,
    enable_plugin,
    install_plugin,
    list_plugins,
    search_catalog,
)
from agent.skills.init import init_skill as create_skill_template
from agent.skills.registry import get_skill_registry
from agent.cli.tui import run_agent_tui
from agent.cli.tui.plain import print_event

app = typer.Typer(help=f"{APP_NAME} - task execution AI agent")
config_app = typer.Typer(help="Manage API keys and agent settings")
models_app = typer.Typer(help="Manage custom LLM models")
goal_app = typer.Typer(help="Manage session goals")
skills_app = typer.Typer(help="Manage Agent Skills")
schedule_app = typer.Typer(help="Manage scheduled agent jobs")
push_app = typer.Typer(help="Manage push notification channels")
mcp_app = typer.Typer(help="Manage MCP servers")
browser_app = typer.Typer(help="Playwright browser setup")
coder_app = typer.Typer(help="External coder CLI for spawn_subagent(role=coder)")
sessions_app = typer.Typer(help="Manage saved conversations")
runs_app = typer.Typer(help="Inspect agent run traces")
templates_app = typer.Typer(help="Goal and schedule template packs")
memory_app = typer.Typer(help="Cross-session memory")
kb_app = typer.Typer(help="Knowledge base collections and documents")
audit_app = typer.Typer(help="Unified security audit log")
prompts_app = typer.Typer(help="Prompt profile library")
plugins_app = typer.Typer(help="Local plugin packs")
data_app = typer.Typer(help="Manage local agent data")
dashboard_app = typer.Typer(help="Operations dashboard")
desktop_app = typer.Typer(help="Desktop UI API")
app.add_typer(config_app, name="config")
config_app.add_typer(models_app, name="models")
app.add_typer(goal_app, name="goal")
app.add_typer(skills_app, name="skills")
app.add_typer(schedule_app, name="schedule")
app.add_typer(push_app, name="push")
app.add_typer(mcp_app, name="mcp")
app.add_typer(browser_app, name="browser")
app.add_typer(coder_app, name="coder")
app.add_typer(sessions_app, name="sessions")
app.add_typer(runs_app, name="runs")
app.add_typer(templates_app, name="templates")
app.add_typer(memory_app, name="memory")
app.add_typer(kb_app, name="kb")
app.add_typer(audit_app, name="audit")
app.add_typer(prompts_app, name="prompts")
app.add_typer(plugins_app, name="plugins")
app.add_typer(dashboard_app, name="dashboard")
app.add_typer(desktop_app, name="desktop")
app.add_typer(data_app, name="data")
console = Console()

def _build_agent(
    model: str | None,
    max_steps: int | None,
    *,
    plain: bool = False,
) -> AgentLoop:
    settings = get_settings()

    approval_callback = None
    ask_user_callback = None

    if plain:

        def approval_callback(tool_name: str, arguments: dict[str, Any]) -> bool:
            if not requires_approval(
                tool_name,
                require_approval=settings.require_tool_approval,
                arguments=arguments,
            ):
                return True

            warning = None
            if tool_name == "run_command":
                warning = command_risk_warning(str(arguments.get("command", "")))
            if warning:
                console.print(Panel(warning, title="Warning", border_style="red"))

            console.print(
                Panel(
                    Syntax(
                        json.dumps(arguments, ensure_ascii=False, indent=2),
                        "json",
                        theme="monokai",
                        line_numbers=False,
                    ),
                    title=f"Approve tool: {tool_name}",
                    border_style="yellow",
                )
            )
            return Confirm.ask("Allow this operation?", default=False)

        def ask_user_callback(question: str) -> str:
            console.print(Panel(question, title="Agent asks", border_style="cyan"))
            return console.input("[bold cyan]Your answer>[/bold cyan] ").strip()

    return AgentLoop(
        model=model or settings.default_model,
        max_steps=max_steps,
        approval_callback=approval_callback,
        ask_user_callback=ask_user_callback,
    )


def _run_until_done_plain(agent: AgentLoop, goal: str, memory: TaskMemory) -> None:
    resume = False
    current_goal = goal
    while True:
        for event in agent.run_stream(current_goal, memory=memory, resume=resume):
            print_event(event)

        if memory.pending is None:
            break

        if memory.pending.kind == "approval":
            tool = memory.pending.tool_call["name"]
            args = memory.pending.tool_call.get("arguments", {})
            warning = None
            if tool == "run_command":
                warning = command_risk_warning(str(args.get("command", "")))
            if warning:
                console.print(Panel(warning, title="Warning", border_style="red"))
            approved = Confirm.ask(f"Approve tool '{tool}'?", default=False)
            apply_approval(memory, approved)
        elif memory.pending.kind == "ask_user":
            question = str(memory.pending.tool_call.get("arguments", {}).get("question", ""))
            answer = console.input(f"[cyan]{question}[/cyan] ")
            apply_answer(memory, answer)

        resume = True
        current_goal = ""


def _handle_goal_input(text: str, memory: TaskMemory) -> bool:
    if not text.strip().lower().startswith("/goal"):
        return False
    try:
        cmd = parse_goal_command(text)
        if cmd is None:
            return False
        if cmd.action == "start" and not memory.session_id:
            memory.session_id = create_session(cmd.description[:40])
        message = execute_goal_command(memory, cmd)
        console.print(f"[cyan]{message}[/cyan]")
        if memory.session_id:
            save_session(memory)
    except (GoalTransitionError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
    return True


def _apply_session_customization(
    memory: TaskMemory,
    *,
    prompt_profile: str | None = None,
    output_format: str | None = None,
) -> None:
    if prompt_profile is not None:
        memory.prompt_profile = None if prompt_profile == "default" else prompt_profile.strip() or None
    if output_format is not None:
        normalized = output_format.strip().lower()
        memory.output_format = None if normalized in {"", "markdown"} else normalized


def _maybe_set_workspace(workspace: str | None) -> None:
    if not workspace:
        return
    try:
        update_settings({"workspace_root": workspace})
        reset_settings()
    except ValueError as exc:
        console.print(f"[red]Invalid workspace:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command()
def run(
    goal: str = typer.Argument(..., help="Task goal in natural language"),
    model: str | None = typer.Option(None, "--model", "-m", help="LLM model name"),
    max_steps: int | None = typer.Option(None, "--max-steps", help="Maximum agent steps"),
    workspace: str | None = typer.Option(None, "--workspace", help="Workspace root path"),
    plain: bool = typer.Option(False, "--plain", help="Use legacy panel output instead of TUI"),
    exit_on_done: bool = typer.Option(
        True,
        "--exit-on-done/--no-exit-on-done",
        help="Exit TUI when the task completes",
    ),
    prompt_profile: str | None = typer.Option(None, "--prompt-profile", help="Session prompt profile"),
    output_format: str | None = typer.Option(None, "--output-format", help="Session output format"),
) -> None:
    """Run a single task and print the result."""
    _maybe_set_workspace(workspace)
    agent = _build_agent(model, max_steps, plain=plain)
    memory = TaskMemory()
    _apply_session_customization(memory, prompt_profile=prompt_profile, output_format=output_format)

    if plain:
        console.print(Panel(goal, title="Goal", border_style="blue"))
        _run_until_done_plain(agent, goal, memory)
        final = memory.get_final_answer()
        if final:
            console.print()
            console.print(Panel(Markdown(final), title="Final Answer", border_style="green"))
        elif memory.events and memory.events[-1].type == "step_limit":
            console.print("[yellow]Stopped: step limit reached.[/yellow]")
        return

    run_agent_tui(
        agent,
        goal=goal,
        memory=memory,
        interactive=False,
        exit_on_done=exit_on_done,
        models=all_available_models(),
    )


@app.command()
def chat(
    model: str | None = typer.Option(None, "--model", "-m", help="LLM model name"),
    max_steps: int | None = typer.Option(None, "--max-steps", help="Maximum agent steps per turn"),
    workspace: str | None = typer.Option(None, "--workspace", help="Workspace root path"),
    plain: bool = typer.Option(False, "--plain", help="Use legacy panel output instead of TUI"),
    prompt_profile: str | None = typer.Option(None, "--prompt-profile", help="Session prompt profile"),
    output_format: str | None = typer.Option(None, "--output-format", help="Session output format"),
) -> None:
    """Interactive multi-turn chat with the agent."""
    _maybe_set_workspace(workspace)
    agent = _build_agent(model, max_steps, plain=plain)
    memory = TaskMemory()
    _apply_session_customization(memory, prompt_profile=prompt_profile, output_format=output_format)

    if plain:
        console.print(f"[bold]{APP_NAME}[/bold] - type 'exit' or 'quit' to leave.\n")
        while True:
            try:
                goal = console.input("[bold cyan]You>[/bold cyan] ").strip()
            except (EOFError, KeyboardInterrupt):
                console.print("\nBye.")
                break

            if not goal:
                continue
            if goal.lower() in {"exit", "quit"}:
                console.print("Bye.")
                break
            if _handle_goal_input(goal, memory):
                continue

            _run_until_done_plain(agent, goal, memory)

            final = memory.get_final_answer()
            if final:
                console.print()
                console.print(Panel(Markdown(final), title="Final Answer", border_style="green"))
            console.print()
        return

    run_agent_tui(
        agent,
        memory=memory,
        interactive=True,
        exit_on_done=False,
        models=all_available_models(),
    )


@skills_app.command("list")
def skills_list() -> None:
    """List discovered skills."""
    registry = get_skill_registry(reload=True)
    skills = registry.list()
    if not skills:
        console.print("[dim]No skills found. Run: agent skills init <name>[/dim]")
        return
    for skill in skills:
        console.print(f"[bold]{skill.name}[/bold] ({skill.source}): {skill.description}")


@skills_app.command("show")
def skills_show(name: str = typer.Argument(..., help="Skill name")) -> None:
    """Show skill details and file path."""
    registry = get_skill_registry(reload=True)
    skill = registry.get(name)
    if skill is None:
        console.print(f"[red]Skill not found:[/red] {name}")
        raise typer.Exit(1)
    console.print(f"[bold]{skill.name}[/bold] ({skill.source})")
    console.print(f"Description: {skill.description}")
    console.print(f"Path: {skill.path}")


@skills_app.command("init")
def skills_init(
    name: str = typer.Argument(..., help="Skill directory name (e.g. deploy-app)"),
    description: str = typer.Option(
        "Describe when the agent should use this skill",
        "--description",
        "-d",
        help="Short description for skill matching",
    ),
) -> None:
    """Create a new skill template under .agent/skills/."""
    path, error = create_skill_template(name, description)
    if error:
        console.print(f"[red]{error}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]Created[/green] {path}")
    console.print("[dim]Edit SKILL.md, then run: agent skills list[/dim]")


@push_app.command("list")
def push_list() -> None:
    """List push channels."""
    from agent.push.store import load_channels, mask_channel_config

    channels = load_channels()
    if not channels:
        console.print("[dim]No push channels. Run: agent push add ...[/dim]")
        return
    for channel in channels:
        status = "enabled" if channel.enabled else "disabled"
        console.print(f"[bold]{channel.id}[/bold] ({channel.type}) {channel.name} [{status}]")


@push_app.command("show")
def push_show(channel_id: str = typer.Argument(..., help="Channel id")) -> None:
    """Show push channel details (secrets masked)."""
    from agent.push.store import get_channel, mask_channel_config

    channel = get_channel(channel_id)
    if channel is None:
        console.print(f"[red]Channel not found:[/red] {channel_id}")
        raise typer.Exit(1)
    console.print(f"[bold]{channel.id}[/bold] type={channel.type} name={channel.name}")
    for key, value in mask_channel_config(channel).items():
        console.print(f"  {key}: {value}")


@push_app.command("add")
def push_add(
    channel_type: str = typer.Argument(..., help="webhook | email | dingtalk | feishu | wecom"),
    channel_id: str = typer.Argument(..., help="Channel id (e.g. ops-webhook)"),
    name: str = typer.Option("", "--name", "-n", help="Display name"),
    url: str | None = typer.Option(None, "--url", help="Webhook URL (webhook type)"),
    webhook: str | None = typer.Option(None, "--webhook", help="Bot webhook URL"),
    secret: str | None = typer.Option(None, "--secret", help="Signing secret (dingtalk)"),
    host: str | None = typer.Option(None, "--host", help="SMTP host (email)"),
    port: int | None = typer.Option(None, "--port", help="SMTP port"),
    user: str | None = typer.Option(None, "--user", help="SMTP user"),
    password: str | None = typer.Option(None, "--password", help="SMTP password"),
    mail_from: str | None = typer.Option(None, "--from", help="From address"),
    to: str | None = typer.Option(None, "--to", help="Comma-separated recipients"),
) -> None:
    """Add or update a push channel."""
    from agent.push.models import PUSH_CHANNEL_TYPES, PushChannel
    from agent.push.store import upsert_channel

    channel_type = channel_type.strip().lower()
    if channel_type not in PUSH_CHANNEL_TYPES:
        console.print(f"[red]Invalid type. Use: {', '.join(sorted(PUSH_CHANNEL_TYPES))}[/red]")
        raise typer.Exit(1)

    config: dict[str, Any] = {}
    if channel_type == "webhook":
        if not url:
            console.print("[red]--url is required for webhook[/red]")
            raise typer.Exit(1)
        config["url"] = url
    elif channel_type == "email":
        if not host or not to:
            console.print("[red]--host and --to are required for email[/red]")
            raise typer.Exit(1)
        config = {
            "host": host,
            "port": port or 587,
            "user": user or "",
            "password": password or "",
            "from": mail_from or user or "",
            "to": [part.strip() for part in to.split(",") if part.strip()],
            "use_tls": True,
        }
    else:
        if not webhook:
            console.print(f"[red]--webhook is required for {channel_type}[/red]")
            raise typer.Exit(1)
        config["webhook"] = webhook
        if secret:
            config["secret"] = secret

    channel = PushChannel(
        id=channel_id,
        type=channel_type,
        name=name or channel_id,
        config=config,
    )
    upsert_channel(channel)
    console.print(f"[green]Saved channel[/green] {channel_id}")


@push_app.command("remove")
def push_remove(channel_id: str = typer.Argument(..., help="Channel id")) -> None:
    """Remove a push channel."""
    from agent.push.store import delete_channel

    if delete_channel(channel_id):
        console.print(f"[green]Removed[/green] {channel_id}")
    else:
        console.print(f"[red]Not found:[/red] {channel_id}")
        raise typer.Exit(1)


@push_app.command("test")
def push_test(
    channel_id: str = typer.Argument(..., help="Channel id"),
    message: str = typer.Option(f"Hello from {APP_NAME}", "--message", "-m"),
) -> None:
    """Send a test message to a push channel."""
    from agent.push.dispatcher import send_test

    result = send_test(channel_id, message)
    if result.success:
        console.print(f"[green]OK[/green] {result.message}")
    else:
        console.print(f"[red]Failed:[/red] {result.message}")
        raise typer.Exit(1)


@schedule_app.command("list")
def schedule_list() -> None:
    """List scheduled jobs."""
    from agent.schedule.store import load_jobs

    jobs = load_jobs()
    if not jobs:
        console.print("[dim]No scheduled jobs. Run: agent schedule add ...[/dim]")
        return
    table = Table(title="Scheduled Jobs")
    table.add_column("ID", style="cyan")
    table.add_column("Name")
    table.add_column("Cron")
    table.add_column("Enabled")
    table.add_column("Last")
    for job in jobs:
        last = job.last_status or "-"
        table.add_row(job.id, job.name, job.cron, "yes" if job.enabled else "no", last)
    console.print(table)


@schedule_app.command("add")
def schedule_add(
    name: str | None = typer.Argument(None, help="Job name"),
    cron: str | None = typer.Option(None, "--cron", "-c", help="Cron expression or preset"),
    prompt: str | None = typer.Option(None, "--prompt", "-p", help="Agent task prompt"),
    template: str | None = typer.Option(
        None,
        "--template",
        "-t",
        help="daily_report | morning_brief | nightly_backup | weekly_audit",
    ),
    push: str | None = typer.Option(None, "--push", help="Comma-separated channel ids"),
    model: str | None = typer.Option(None, "--model", "-m"),
    max_steps: int | None = typer.Option(None, "--max-steps"),
) -> None:
    """Add a scheduled job."""
    from agent.schedule.parser import cron_for_template, resolve_cron
    from agent.schedule.store import create_job_id, upsert_job
    from agent.schedule.templates import default_job_name, resolve_prompt
    from agent.schedule.models import ScheduledJob

    try:
        resolved_prompt = resolve_prompt(template, prompt)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    if cron:
        cron_expr = resolve_cron(cron)
    elif template:
        cron_expr = cron_for_template(template)
    else:
        console.print("[red]Provide --cron or --template[/red]")
        raise typer.Exit(1)

    push_ids = [part.strip() for part in (push or "").split(",") if part.strip()]
    job = ScheduledJob(
        id=create_job_id(),
        name=default_job_name(template, name),
        cron=cron_expr,
        prompt=resolved_prompt,
        model=model,
        max_steps=max_steps,
        push_channel_ids=push_ids,
        template=template,
    )
    upsert_job(job)
    console.print(f"[green]Created job[/green] {job.id} ({job.name}) cron={job.cron}")


@schedule_app.command("enable")
def schedule_enable(job_id: str = typer.Argument(..., help="Job id")) -> None:
    from agent.schedule.store import get_job, upsert_job

    job = get_job(job_id)
    if job is None:
        console.print(f"[red]Not found:[/red] {job_id}")
        raise typer.Exit(1)
    job.enabled = True
    upsert_job(job)
    console.print(f"[green]Enabled[/green] {job_id}")


@schedule_app.command("disable")
def schedule_disable(job_id: str = typer.Argument(..., help="Job id")) -> None:
    from agent.schedule.store import get_job, upsert_job

    job = get_job(job_id)
    if job is None:
        console.print(f"[red]Not found:[/red] {job_id}")
        raise typer.Exit(1)
    job.enabled = False
    upsert_job(job)
    console.print(f"[yellow]Disabled[/yellow] {job_id}")


@schedule_app.command("remove")
def schedule_remove(job_id: str = typer.Argument(..., help="Job id")) -> None:
    from agent.schedule.store import delete_job

    if delete_job(job_id):
        console.print(f"[green]Removed[/green] {job_id}")
    else:
        console.print(f"[red]Not found:[/red] {job_id}")
        raise typer.Exit(1)


@schedule_app.command("run-once")
def schedule_run_once(job_id: str = typer.Argument(..., help="Job id")) -> None:
    """Run a scheduled job immediately."""
    from agent.schedule.service import run_once

    try:
        run_once(job_id)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]Job completed:[/green] {job_id}")


@schedule_app.command("daemon")
def schedule_daemon() -> None:
    """Run the schedule daemon (blocking)."""
    import logging

    from agent.schedule.service import ScheduleService

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    service = ScheduleService()
    console.print("[bold]Schedule daemon running.[/bold] Ctrl+C to stop.")
    try:
        service.start_daemon(blocking=True)
    except KeyboardInterrupt:
        console.print("\n[dim]Shutting down...[/dim]")
        service.shutdown()


@goal_app.command("start")
def goal_start(
    description: str = typer.Argument(..., help="Goal description"),
    budget: str = typer.Option("128k", "--budget", "-b", help="Token budget e.g. 128k, 500k, 2M"),
) -> None:
    """Start a session goal with token budget."""
    memory = TaskMemory(session_id=create_session(description[:40]))
    try:
        token_budget = parse_budget_token(budget)
        message = execute_goal_command(
            memory,
            GoalCommand(action="start", description=description, extra_budget=token_budget),
        )
    except (GoalTransitionError, ValueError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    save_session(memory)
    console.print(f"[green]{message}[/green]")


@goal_app.command("status")
def goal_status() -> None:
    """Show goal status for the most recent session."""
    from agent.session_store import list_sessions, load_session

    sessions = list_sessions()
    if not sessions:
        console.print("[dim]No sessions found.[/dim]")
        return
    loaded = load_session(sessions[0]["id"])
    if loaded is None:
        console.print("[dim]No session loaded.[/dim]")
        return
    console.print(format_goal_status(loaded.session_goal))


@config_app.command("show")
def config_show() -> None:
    """Show current settings and masked API keys."""
    public = get_settings().to_public_dict()
    table = Table(title="Agent Configuration")
    table.add_column("Setting", style="cyan")
    table.add_column("Value")
    table.add_row("default_model", public["default_model"])
    table.add_row("workspace_root", public["workspace_root"])
    recents = public.get("recent_workspaces") or []
    if recents:
        table.add_row("recent_workspaces", ", ".join(str(r) for r in recents[:5]))
    table.add_row("max_steps", str(public["max_steps"]))
    for provider, info in public["api_keys"].items():
        configured = "yes" if info["configured"] else "no"
        masked = info["masked"] or "-"
        table.add_row(f"{provider}_api_key", f"configured={configured}  {masked}")
    custom = public_custom_models()
    if custom:
        table.add_row("custom_models", str(len(custom)))
        for entry in custom:
            label = entry.get("label") or entry["model"]
            base = entry.get("api_base") or "-"
            key = "yes" if entry.get("api_key_configured") else "no"
            table.add_row(f"  {label}", f"{entry['model']}  base={base}  key={key}")
    elif get_custom_models():
        table.add_row("custom_models", str(len(get_custom_models())))
    console.print(table)
    console.print(f"[dim]Settings file: {get_settings().resolve_workspace() / '.agent' / 'settings.json'}[/dim]")


@config_app.command("set")
def config_set(
    openai_api_key: str | None = typer.Option(None, "--openai-api-key", help="OpenAI API key"),
    anthropic_api_key: str | None = typer.Option(None, "--anthropic-api-key", help="Anthropic API key"),
    deepseek_api_key: str | None = typer.Option(None, "--deepseek-api-key", help="DeepSeek API key"),
    default_model: str | None = typer.Option(None, "--default-model", help="Default LLM model"),
    workspace: str | None = typer.Option(None, "--workspace", help="Workspace root path"),
    max_steps: int | None = typer.Option(None, "--max-steps", help="Maximum agent steps"),
) -> None:
    """Update settings and save to .agent/settings.json."""
    updates: dict[str, Any] = {}
    if openai_api_key is not None:
        updates["openai_api_key"] = openai_api_key
    if anthropic_api_key is not None:
        updates["anthropic_api_key"] = anthropic_api_key
    if deepseek_api_key is not None:
        updates["deepseek_api_key"] = deepseek_api_key
    if default_model is not None:
        updates["default_model"] = default_model
    if workspace is not None:
        updates["workspace_root"] = workspace
    if max_steps is not None:
        updates["max_steps"] = max_steps

    if not updates:
        console.print("[yellow]No options provided. Example:[/yellow]")
        console.print("  agent config set --openai-api-key sk-... --default-model gpt-4o-mini")
        raise typer.Exit(1)

    try:
        update_settings(updates)
    except (ValueError, OSError) as exc:
        console.print(f"[red]Failed to save settings:[/red] {exc}")
        raise typer.Exit(1) from exc

    console.print("[green]Settings saved.[/green]")
    config_show()


@config_app.command("workspace")
def config_workspace_cmd(
    path: str | None = typer.Argument(None, help="Workspace directory to use"),
    list_only: bool = typer.Option(False, "--list", help="List recent workspaces only"),
) -> None:
    """Show, list, or switch the agent workspace root."""
    if list_only:
        for item in get_recent_workspaces():
            console.print(item)
        return

    if path is None:
        settings = get_settings()
        console.print(f"Current workspace: {settings.resolve_workspace()}")
        recents = get_recent_workspaces()
        if recents:
            console.print("\nRecent workspaces:")
            for item in recents:
                console.print(f"  {item}")
        return

    try:
        update_settings({"workspace_root": path})
        reset_settings()
    except ValueError as exc:
        console.print(f"[red]Invalid workspace:[/red] {exc}")
        raise typer.Exit(1) from exc

    console.print(f"[green]Workspace updated:[/green] {get_settings().resolve_workspace()}")


@config_app.command("clear")
def config_clear(
    openai: bool = typer.Option(False, "--openai", help="Clear OpenAI API key"),
    anthropic: bool = typer.Option(False, "--anthropic", help="Clear Anthropic API key"),
    deepseek: bool = typer.Option(False, "--deepseek", help="Clear DeepSeek API key"),
) -> None:
    """Clear stored API keys."""
    if not any((openai, anthropic, deepseek)):
        console.print("[yellow]Specify at least one: --openai, --anthropic, --deepseek[/yellow]")
        raise typer.Exit(1)

    updates: dict[str, Any] = {}
    if openai:
        updates["clear_openai_api_key"] = True
    if anthropic:
        updates["clear_anthropic_api_key"] = True
    if deepseek:
        updates["clear_deepseek_api_key"] = True

    update_settings(updates)
    console.print("[green]API key(s) cleared.[/green]")
    config_show()


@models_app.command("list")
def config_models_list() -> None:
    """List preset and custom models."""
    table = Table(title="Available Models")
    table.add_column("Model ID", style="cyan")
    table.add_column("Kind")
    custom_ids = {entry["model"] for entry in get_custom_models()}
    for model_id in all_available_models():
        kind = "custom" if model_id in custom_ids else "preset"
        table.add_row(model_id, kind)
    console.print(table)


@models_app.command("add")
def config_models_add(
    model_id: str = typer.Argument(..., help="LiteLLM model id, e.g. ollama/llama3.2"),
    label: str = typer.Option("", "--label", "-l", help="Display label"),
    api_base: str = typer.Option("", "--api-base", help="API base URL for gateways"),
    api_key: str = typer.Option("", "--api-key", help="Per-model API key"),
) -> None:
    """Add or update a custom model in .agent/settings.json."""
    entry: dict[str, str] = {"model": model_id.strip(), "label": label.strip(), "api_base": api_base.strip()}
    if api_key.strip():
        entry["api_key"] = api_key.strip()
    try:
        update_settings({"add_custom_model_entry": entry})
    except (ValueError, OSError) as exc:
        console.print(f"[red]Failed to save model:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Saved custom model:[/green] {model_id}")


@models_app.command("remove")
def config_models_remove(
    model_id: str = typer.Argument(..., help="Model id to remove from custom list"),
) -> None:
    """Remove a custom model."""
    try:
        update_settings({"remove_custom_model": model_id.strip()})
    except (ValueError, OSError) as exc:
        console.print(f"[red]Failed to remove model:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Removed custom model:[/green] {model_id}")


@mcp_app.command("list")
def mcp_list() -> None:
    """List configured MCP servers and tools."""
    config = load_mcp_config()
    manager = get_mcp_manager()
    for server_id, raw in config.servers.items():
        enabled = raw.get("enabled", True)
        console.print(
            f"[bold]{server_id}[/bold] enabled={enabled} transport={raw.get('transport', 'stdio')}"
        )
    for status in manager.server_statuses():
        style = "green" if status.status == "ok" else "yellow"
        console.print(
            f"  [{style}]{status.server_id}: {status.status} tools={status.tool_count}[/{style}]"
        )
        if status.error:
            console.print(f"    [red]{status.error}[/red]")
    tools = manager.list_all_tools()
    if tools:
        console.print("\n[bold]Tools:[/bold]")
        for tool in tools:
            console.print(f"  - {tool.agent_name}: {tool.description[:80]}")


@browser_app.command("install")
def browser_install() -> None:
    """Download Chromium for Playwright (requires pip install -e \".[web]\")."""
    try:
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        console.print("[red]Playwright install failed.[/red] Run: pip install -e \".[web]\"")
        raise typer.Exit(1) from exc
    console.print("[green]Chromium installed for Playwright.[/green]")


@browser_app.command("status")
def browser_status() -> None:
    """Show browser feature configuration and Playwright availability."""
    from agent.browser.session import _playwright_available

    settings = get_settings()
    table = Table(title="Browser Status")
    table.add_column("Setting", style="cyan")
    table.add_column("Value")
    table.add_row("browser_enabled", str(settings.browser_enabled))
    table.add_row("browser_headless", str(settings.browser_headless))
    table.add_row("browser_timeout_ms", str(settings.browser_timeout_ms))
    table.add_row("web_search_enabled", str(settings.web_search_enabled))
    table.add_row("playwright_installed", str(_playwright_available()))
    console.print(table)


@coder_app.command("check")
def coder_check() -> None:
    """Show external coder CLI availability and sync status."""
    from agent.coder_cli.auth_sync import _auth_file_path
    from agent.coder_cli.runner import get_cli_version, is_coder_cli_available, resolve_cli_binary

    settings = get_settings()
    table = Table(title="Coder CLI")
    table.add_column("Setting", style="cyan")
    table.add_column("Value")
    table.add_row("coder_cli_enabled", str(settings.coder_cli_enabled))
    table.add_row("coder_cli_binary", settings.coder_cli_binary)
    table.add_row("resolved_path", resolve_cli_binary() or "(not found)")
    table.add_row("cli_version", get_cli_version() or "-")
    table.add_row("coder_cli_model", settings.coder_cli_model or f"(default: {settings.default_model})")
    table.add_row("coder_cli_timeout", str(settings.coder_cli_timeout))
    table.add_row("auth_file", str(_auth_file_path()))
    available, detail = is_coder_cli_available()
    table.add_row("ready", "[green]yes[/green]" if available else f"[red]no[/red] ({detail})")
    console.print(table)
    console.print(
        "[dim]API keys from Orion settings are synced to the coder CLI auth store on config load.[/dim]"
    )


@mcp_app.command("test")
def mcp_test(server_id: str = typer.Argument(..., help="MCP server id")) -> None:
    """Test connection to an MCP server."""
    manager = get_mcp_manager()
    try:
        result = manager.test_server(server_id)
    except Exception as exc:
        console.print(f"[red]Failed:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]OK[/green] server={result['server_id']}")
    for tool in result.get("tools", []):
        console.print(f"  - {tool['name']}: {tool['description']}")


@sessions_app.command("list")
def sessions_list() -> None:
    """List saved conversations (id, title, updated time)."""
    sessions = list_sessions()
    if not sessions:
        console.print("[dim]No saved conversations.[/dim]")
        return
    table = Table(title="Conversations")
    table.add_column("ID", style="cyan")
    table.add_column("Title")
    table.add_column("Updated")
    for session in sessions:
        sid = str(session["id"])
        title = str(session.get("title") or "Untitled")
        updated = float(session.get("updated_at", 0))
        table.add_row(sid[:8], title, f"{updated:.0f}")
    console.print(table)


@sessions_app.command("delete")
def sessions_delete(
    session_id: str = typer.Argument(..., help="Session id or unique prefix"),
    yes: bool = typer.Option(False, "-y", "--yes", help="Skip confirmation"),
) -> None:
    """Delete a saved conversation."""
    try:
        resolved = resolve_session_id(session_id)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    sessions = {str(s["id"]): s for s in list_sessions()}
    title = str(sessions.get(resolved, {}).get("title") or "Untitled")
    if not yes and not Confirm.ask(f'Delete "{title}" ({resolved[:8]})?', default=False):
        raise typer.Exit(0)

    delete_session(resolved)
    console.print(f"[green]Deleted[/green] {resolved}")


@audit_app.command("list")
def audit_list(
    limit: int = typer.Option(20, "--limit", "-n"),
    event: str | None = typer.Option(None, "--event", "-e", help="Filter by event type"),
) -> None:
    """List unified audit events from .agent/audit/events.jsonl."""
    from agent.security.audit import read_audit_events

    events = read_audit_events(limit=limit, event_type=event)
    if not events:
        console.print("[dim]No audit events. Set AUDIT_ENABLED=true[/dim]")
        return
    table = Table(title="Audit Events")
    table.add_column("Time")
    table.add_column("Event")
    table.add_column("Tool")
    table.add_column("Role")
    table.add_column("Success")
    for item in events:
        ts = item.get("timestamp", 0)
        table.add_row(
            str(int(ts)),
            str(item.get("event", "")),
            str(item.get("tool") or ""),
            str(item.get("operator_role", "")),
            str(item.get("success", "")),
        )
    console.print(table)


@audit_app.command("tail")
def audit_tail(limit: int = typer.Option(10, "--limit", "-n")) -> None:
    """Show recent audit events as JSON lines."""
    import json

    from agent.security.audit import read_audit_events

    events = read_audit_events(limit=limit)
    if not events:
        console.print("[dim]No audit events. Set AUDIT_ENABLED=true[/dim]")
        return
    for item in events:
        console.print(json.dumps(item, ensure_ascii=False))


@runs_app.command("list")
def runs_list(limit: int = typer.Option(20, "--limit", "-n")) -> None:
    """List recorded agent runs."""
    runs = list_runs(limit=limit)
    if not runs:
        console.print("[dim]No runs recorded. Enable TRACE_ENABLED=true[/dim]")
        return
    table = Table(title="Agent Runs")
    table.add_column("Run ID", style="cyan")
    table.add_column("Status")
    table.add_column("Goal")
    for run in runs:
        table.add_row(
            str(run.get("run_id", "")),
            str(run.get("status", "")),
            str(run.get("goal", ""))[:60],
        )
    console.print(table)


@runs_app.command("show")
def runs_show(run_id: str = typer.Argument(..., help="Run id or prefix")) -> None:
    """Show run metadata and events."""
    meta = load_run(run_id)
    if meta is None:
        console.print(f"[red]Run not found:[/red] {run_id}")
        raise typer.Exit(1)
    events = load_run_events(str(meta["run_id"]))
    console.print_json(json.dumps({"meta": meta, "events": events}, ensure_ascii=False, indent=2))


@runs_app.command("replay")
def runs_replay(
    run_id: str = typer.Argument(..., help="Run id or prefix"),
    step: int | None = typer.Option(None, "--step", help="Show events up to step N"),
    format: str = typer.Option("text", "--format", help="Output format: text or json"),
) -> None:
    """Replay run events to the console."""
    meta = load_run(run_id)
    if meta is None:
        console.print(f"[red]Run not found:[/red] {run_id}")
        raise typer.Exit(1)
    events = replay_run(str(meta["run_id"]), step=step)
    if format == "text":
        render_run_summary(meta, console=console)
    render_replay_events(events, console=console, fmt=format)


@prompts_app.command("list")
def prompts_list_cmd() -> None:
    """List installed prompt profiles."""
    profiles = list_prompt_profiles()
    if not profiles:
        console.print("[dim]No profiles. Run: agent prompts init[/dim]")
        return
    for profile in profiles:
        tags = ", ".join(profile.get("tags") or [])
        suffix = f" [{tags}]" if tags else ""
        console.print(f"- {profile['name']}: {profile.get('description', '')}{suffix}")


@prompts_app.command("show")
def prompts_show(name: str = typer.Argument(..., help="Profile name")) -> None:
    """Show a prompt profile."""
    profile = load_prompt_profile(name)
    if profile is None:
        console.print(f"[red]Profile not found:[/red] {name}")
        raise typer.Exit(1)
    from agent.prompts.profiles import profile_overlay

    console.print(Panel(profile_overlay(profile), title=f"Profile: {profile.name}", border_style="cyan"))


@prompts_app.command("init")
def prompts_init(
    overwrite: bool = typer.Option(False, "--overwrite", help="Overwrite existing starter profiles"),
) -> None:
    """Create analyst, writer, and ops starter profiles under .agent/prompts/."""
    created = init_starter_profiles(overwrite=overwrite)
    if created:
        console.print(f"[green]Created profiles:[/green] {', '.join(created)}")
    else:
        console.print("[dim]Starter profiles already exist (use --overwrite).[/dim]")


@prompts_app.command("install")
def prompts_install(source: Path = typer.Argument(..., help="Directory containing profile.json")) -> None:
    """Install a prompt profile into .agent/prompts/."""
    try:
        name = install_prompt_profile(source)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]Installed[/green] prompt profile: {name}")


@prompts_app.command("watch")
def prompts_watch_cmd() -> None:
    """Watch .agent/prompts/ for profile edits and log reload events."""
    from agent.prompts.watcher import run_watcher

    def on_change(name: str) -> None:
        console.print(f"[cyan]Profile changed:[/cyan] {name}")

    console.print("[dim]Watching prompt profiles (Ctrl+C to stop)...[/dim]")
    try:
        run_watcher(on_change)
    except KeyboardInterrupt:
        console.print("[dim]Stopped.[/dim]")


@plugins_app.command("list")
def plugins_list_cmd() -> None:
    """List installed plugin packs."""
    plugins = list_plugins()
    if not plugins:
        console.print("[dim]No plugins installed.[/dim]")
        return
    for plugin in plugins:
        flag = "[green]enabled[/green]" if plugin.get("enabled") else "disabled"
        console.print(f"- {plugin['name']} ({flag}): {plugin.get('description', '')}")


@plugins_app.command("search")
def plugins_search_cmd(
    refresh: bool = typer.Option(False, "--refresh", help="Bypass catalog cache"),
) -> None:
    """Search remote plugin catalog (PLUGINS_CATALOG_URL)."""
    items = search_catalog(force=refresh)
    if not items:
        console.print("[dim]No catalog entries (set PLUGINS_CATALOG_URL).[/dim]")
        return
    for item in items:
        sha = item.get("sha256", "")
        suffix = f" sha256={sha[:12]}…" if sha else ""
        console.print(f"- {item.get('name')}: {item.get('description', '')} → {item.get('url', '')}{suffix}")


@plugins_app.command("install")
def plugins_install_cmd(
    source: str = typer.Argument(..., help="Local directory, zip, or catalog name/URL"),
) -> None:
    """Install a plugin pack into .agent/plugins/."""
    settings = get_settings()
    target = source
    catalog_sha: str | None = None
    if not source.startswith(("http://", "https://", "/", ".")) and "\\" not in source and not source.endswith(".zip"):
        for item in search_catalog():
            if item.get("name") == source and item.get("url"):
                target = str(item["url"])
                catalog_sha = item.get("sha256")
                break
    try:
        name = install_plugin(target, expected_sha256=catalog_sha)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]Installed[/green] plugin: {name}")
    if settings.plugins_enabled:
        from agent.plugins.registry import apply_enabled_plugins
        from agent.registry_factory import invalidate_registry_cache

        apply_enabled_plugins()
        invalidate_registry_cache()


@plugins_app.command("enable")
def plugins_enable_cmd(name: str = typer.Argument(..., help="Plugin name")) -> None:
    """Enable an installed plugin."""
    try:
        enable_plugin(name)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    from agent.plugins.registry import apply_enabled_plugins
    from agent.registry_factory import invalidate_registry_cache

    apply_enabled_plugins()
    invalidate_registry_cache()
    console.print(f"[green]Enabled[/green] plugin: {name}")


@plugins_app.command("disable")
def plugins_disable_cmd(name: str = typer.Argument(..., help="Plugin name")) -> None:
    """Disable a plugin."""
    disable_plugin(name)
    from agent.plugins.registry import apply_enabled_plugins
    from agent.registry_factory import invalidate_registry_cache

    apply_enabled_plugins()
    invalidate_registry_cache()
    console.print(f"[dim]Disabled[/dim] plugin: {name}")


@plugins_app.command("show")
def plugins_show_cmd(name: str = typer.Argument(..., help="Plugin name")) -> None:
    """Show plugin manifest."""
    for plugin in list_plugins():
        if plugin.get("name") == name:
            console.print_json(json.dumps(plugin, ensure_ascii=False, indent=2))
            return
    console.print(f"[red]Plugin not found:[/red] {name}")
    raise typer.Exit(1)


@dashboard_app.command("serve")
def dashboard_serve_cmd() -> None:
    """Start the operations dashboard (requires [dashboard] extra)."""
    from agent.dashboard.api import serve

    try:
        serve()
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc


@dashboard_app.command("url")
def dashboard_url_cmd() -> None:
    """Print dashboard URL (requires DASHBOARD_ENABLED and DASHBOARD_API_KEY)."""
    settings = get_settings()
    if not settings.dashboard_enabled:
        console.print("[yellow]DASHBOARD_ENABLED is false[/yellow]")
    url = f"http://{settings.dashboard_api_host}:{settings.dashboard_api_port}/"
    console.print(f"Dashboard: [link={url}]{url}[/link]")
    if settings.dashboard_api_key:
        console.print("[dim]Use DASHBOARD_API_KEY as Bearer token in the UI.[/dim]")


@desktop_app.command("serve")
def desktop_serve_cmd() -> None:
    """Start the desktop API (requires [desktop] extra)."""
    from agent.desktop.serve import serve

    settings = get_settings()
    if not settings.desktop_enabled:
        console.print("[yellow]DESKTOP_ENABLED is false[/yellow]")
    try:
        serve()
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc


@desktop_app.command("url")
def desktop_url_cmd() -> None:
    """Print desktop API URL."""
    settings = get_settings()
    url = f"http://{settings.desktop_api_host}:{settings.desktop_api_port}/"
    console.print(f"Desktop API: [link={url}]{url}[/link]")


@templates_app.command("list")
def templates_list_cmd() -> None:
    """List installed and built-in template packs."""
    for pack in list_template_packs():
        label = " (builtin)" if pack.get("builtin") else ""
        console.print(f"- {pack.get('name')}: {pack.get('description', '')}{label}")


@templates_app.command("install")
def templates_install(source: Path = typer.Argument(..., help="Local template pack directory")) -> None:
    """Install a template pack into .agent/templates/packs/."""
    try:
        name = install_template_pack(source)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]Installed[/green] template pack: {name}")


@templates_app.command("apply")
def templates_apply(
    name: str = typer.Argument(..., help="Template pack name"),
    goal: bool = typer.Option(False, "--goal", help="Print goal text"),
    schedule: bool = typer.Option(False, "--schedule", help="Create schedule from template"),
) -> None:
    """Apply a template pack."""
    mode = "both" if goal and schedule else ("goal" if goal else "schedule")
    if not goal and not schedule:
        mode = "goal"
    try:
        payload = apply_template(name, mode=mode)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc

    if "goal" in payload:
        console.print(Panel(payload["goal"], title="Goal template", border_style="cyan"))
    if "schedule" in payload and schedule:
        from agent.schedule.models import ScheduledJob
        from agent.schedule.parser import cron_for_template, resolve_cron
        from agent.schedule.store import create_job_id, upsert_job
        from agent.schedule.templates import default_job_name, resolve_prompt

        data = payload["schedule"]
        template_name = data.get("template")
        resolved_prompt = resolve_prompt(template_name, data.get("prompt"))
        cron_raw = data.get("cron")
        if cron_raw:
            cron_expr = resolve_cron(str(cron_raw))
        elif template_name:
            cron_expr = cron_for_template(template_name)
        else:
            cron_expr = "0 9 * * *"
        job = ScheduledJob(
            id=create_job_id(),
            name=data.get("name") or default_job_name(template_name, name),
            cron=cron_expr,
            prompt=resolved_prompt,
            template=template_name,
        )
        upsert_job(job)
        console.print(f"[green]Created schedule[/green] {job.id}")


@memory_app.command("show")
def memory_show(section: str | None = typer.Option(None, "--section", "-s")) -> None:
    """Show cross-session memory from .agent/MEMORY.md."""
    text = read_memory(section=section)
    if not text:
        console.print(f"[dim]No memory at {memory_path()}[/dim]")
        return
    console.print(Markdown(text))


@memory_app.command("edit")
def memory_edit(
    content: str = typer.Argument(..., help="Text to append or set"),
    section: str | None = typer.Option(None, "--section", "-s"),
    replace: bool = typer.Option(False, "--replace", help="Replace section instead of append"),
) -> None:
    """Update cross-session memory."""
    update_memory(content, section=section, append=not replace)
    console.print(f"[green]Updated[/green] {memory_path()}")


@memory_app.command("index")
def memory_index_cmd() -> None:
    """Index .agent/MEMORY.md into the memory collection."""
    from agent.kb.store import index_memory_file

    try:
        rel = index_memory_file()
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(f"[green]Indexed[/green] {rel} → collection memory")


@memory_app.command("export")
def memory_export(
    out: Path = typer.Option(..., "--out", "-o", help="Output .agentmem.zip path"),
    include_runs: bool = typer.Option(False, "--include-runs", help="Include .agent/runs/"),
) -> None:
    """Export vector store, sessions, and memory metadata for migration."""
    from agent.memory_system.export import export_memory_pack

    result = export_memory_pack(out, include_runs=include_runs)
    console.print(f"[green]Exported[/green] {result['files']} files → {result['path']}")


@memory_app.command("import")
def memory_import_cmd(
    pack: Path = typer.Argument(..., help="Path to .agentmem.zip"),
    merge: bool = typer.Option(True, "--merge/--replace", help="Merge or replace existing data"),
    include_runs: bool = typer.Option(False, "--include-runs"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation for --replace"),
) -> None:
    """Import a memory pack exported from another Agent instance."""
    from agent.memory_system.export import import_memory_pack

    if not merge and not yes:
        if not Confirm.ask("Replace will overwrite L1/L2 memory data. Continue?"):
            raise typer.Exit(1)
    result = import_memory_pack(pack, merge=merge, include_runs=include_runs)
    console.print(
        f"[green]Imported[/green] {result['imported_files']} files "
        f"(vector: {result['vector']})"
    )


@memory_app.command("verify")
def memory_verify(pack: Path = typer.Argument(..., help="Path to .agentmem.zip")) -> None:
    """Verify checksums in a memory export pack."""
    from agent.memory_system.export import verify_memory_pack

    result = verify_memory_pack(pack)
    if result["valid"]:
        console.print(f"[green]Valid pack[/green] ({result['file_count']} files)")
    else:
        console.print("[red]Invalid pack[/red]")
        for err in result["errors"]:
            console.print(f"  - {err}")
        raise typer.Exit(1)


@memory_app.command("proposals")
def memory_proposals(
    status: str | None = typer.Option(None, "--status", "-s", help="draft|accepted|rejected"),
    limit: int = typer.Option(20, "--limit", "-n"),
) -> None:
    """List idle inference proposals."""
    from agent.memory_system.proposals import list_proposals

    rows = list_proposals(status=status, limit=limit)
    if not rows:
        console.print("[dim]No proposals.[/dim]")
        return
    table = Table(title="Memory Proposals")
    table.add_column("ID")
    table.add_column("Title")
    table.add_column("Status")
    table.add_column("Confidence", justify="right")
    for row in rows:
        table.add_row(row["id"], row["title"], row["status"], f"{row['confidence']:.2f}")
    console.print(table)


@memory_app.command("cluster")
def memory_cluster(limit: int = typer.Option(50, "--limit", "-n")) -> None:
    """Run memory clustering job on unclustered L2 records."""
    from agent.memory_system.cluster import run_clustering_job

    result = run_clustering_job(limit=limit)
    console.print(f"[green]Clustered[/green] {result['clustered']} records")


@memory_app.command("decay")
def memory_decay(stale_days: int = typer.Option(90, "--stale-days")) -> None:
    """Run decay maintenance on low-value old memories."""
    from agent.memory_system.meta import run_decay_maintenance

    result = run_decay_maintenance(stale_days=stale_days)
    console.print(f"[green]Decayed[/green] {result['decayed']} records")


@kb_app.command("collections")
def kb_collections() -> None:
    """List knowledge base collections."""
    from agent.rag.index import list_collections

    rows = list_collections()
    if not rows:
        console.print("[dim]No collections indexed yet.[/dim]")
        return
    table = Table(title="KB Collections")
    table.add_column("Collection")
    table.add_column("Documents", justify="right")
    table.add_column("Stale", justify="right")
    for row in rows:
        table.add_row(row["collection"], str(row["doc_count"]), str(row["stale_count"]))
    console.print(table)


@kb_app.command("upload")
def kb_upload(
    files: list[Path] = typer.Argument(..., help="Files to upload"),
    collection: str = typer.Option("default", "--collection", "-c", help="Target collection"),
) -> None:
    """Upload files to .agent/kb/<collection>/ and index them."""
    from agent.kb.store import upload_to_collection

    settings = get_settings()
    if not settings.kb_enabled:
        console.print("[yellow]KB_ENABLED is false; uploading anyway.[/yellow]")
    for path in files:
        try:
            rel = upload_to_collection(path, collection=collection)
            console.print(f"[green]Uploaded[/green] {rel}")
        except (FileNotFoundError, ValueError, OSError) as exc:
            console.print(f"[red]{path}:[/red] {exc}")


@kb_app.command("list")
def kb_list(
    collection: str | None = typer.Option(None, "--collection", "-c"),
) -> None:
    """List indexed documents (stale entries marked)."""
    from agent.rag.index import list_documents

    docs = list_documents(collection=collection)
    if not docs:
        console.print("[dim]No documents.[/dim]")
        return
    table = Table(title="KB Documents")
    table.add_column("Path")
    table.add_column("Collection")
    table.add_column("Status")
    for doc in docs:
        status = "[stale]" if doc.get("stale") else "ok"
        table.add_row(doc["path"], doc["collection"], status)
    console.print(table)


@kb_app.command("remove")
def kb_remove(path: str = typer.Argument(..., help="Workspace-relative document path")) -> None:
    """Remove a document from disk and the index."""
    from agent.kb.store import remove_kb_document

    try:
        removed = remove_kb_document(path)
    except PermissionError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    if removed:
        console.print(f"[green]Removed[/green] {path}")
    else:
        console.print(f"[yellow]Removed from index[/yellow] {path}")


@kb_app.command("sync")
def kb_sync(
    collection: list[str] = typer.Option(None, "--collection", "-c", help="Limit to collection(s)"),
) -> None:
    """Incremental index sync for workspace and .agent/kb/."""
    from agent.rag.index import sync_index

    stats = sync_index(collections=collection or None)
    console.print(
        f"[green]Sync[/green] added={stats['added']} updated={stats['updated']} "
        f"skipped={stats['skipped']} stale={stats['stale']}"
    )


@kb_app.command("serve")
def kb_serve() -> None:
    """Start local REST API for knowledge base operations."""
    from agent.kb.api import serve

    try:
        serve()
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc


@kb_app.command("watch")
def kb_watch() -> None:
    """Watch .agent/kb/ for changes and auto-index (requires [kb] extra)."""
    from agent.kb.watcher import run_watcher

    settings = get_settings()
    if not settings.kb_watch_enabled:
        console.print("[yellow]KB_WATCH_ENABLED is false; starting anyway.[/yellow]")
    console.print("[dim]Press Ctrl+C to stop.[/dim]")
    try:
        run_watcher()
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    except KeyboardInterrupt:
        console.print("\n[dim]Watcher stopped.[/dim]")


@kb_app.command("ask")
def kb_ask(
    question: str = typer.Argument(..., help="Question to answer from KB"),
    collection: str | None = typer.Option(None, "--collection", "-c"),
    model: str | None = typer.Option(None, "--model", "-m"),
    synthesize: bool = typer.Option(False, "--synthesize", help="Run LLM to summarize evidence"),
) -> None:
    """One-shot QnA: retrieve evidence via kb_answer (use --synthesize for LLM summary)."""
    from agent.tools.kb_tools import KbAnswerTool

    tool = KbAnswerTool()
    result = tool.run(question=question, collection=collection)
    if not result.success:
        console.print(f"[red]{result.output}[/red]")
        raise typer.Exit(1)
    if "证据不足" in result.output and not synthesize:
        console.print(result.output)
        return
    if not synthesize:
        console.print(result.output)
        return
    memory = TaskMemory()
    loop = AgentLoop(model=model)
    prompt = (
        f"Answer this question using ONLY the evidence below. Cite path and chunk_index.\n\n"
        f"Question: {question}\n\nEvidence:\n{result.output}"
    )
    loop.run(prompt, memory=memory)
    for event in reversed(memory.events):
        if event.type == "final":
            console.print(event.content)
            return
    console.print(result.output)


@app.command("ingest")
def ingest_cmd(
    paths: list[str] = typer.Argument(..., help="Files to copy into .agent/inbox/"),
    session: str | None = typer.Option(None, "--session", help="Session id (default: shared)"),
    index: bool = typer.Option(False, "--index", help="Index into RAG after ingest"),
    collection: str | None = typer.Option(None, "--collection", "-c", help="KB collection when indexing"),
) -> None:
    """Copy files into the workspace inbox for later attachment or parsing."""
    from agent.ingest.inbox import copy_to_inbox
    from agent.rag.index import index_file

    settings = get_settings()
    if not settings.ingest_enabled:
        console.print("[red]Ingest disabled. Set INGEST_ENABLED=true[/red]")
        raise typer.Exit(1)
    session_id = session or "shared"
    for raw in paths:
        try:
            attachment = copy_to_inbox(Path(raw), session_id=session_id)
        except (FileNotFoundError, ValueError, OSError) as exc:
            console.print(f"[red]{raw}:[/red] {exc}")
            continue
        console.print(f"[green]{attachment.kind}[/green] → {attachment.path}")
        if index and (settings.rag_enabled or settings.kb_enabled):
            stats = index_file(attachment.path, collection=collection)
            console.print(f"  [dim]indexed {stats['chunks']} chunks[/dim]")


@app.command("attach")
def attach_cmd(
    paths: list[str] = typer.Argument(..., help="Files to attach"),
    session: str = typer.Option(..., "--session", help="Session id to bind attachments"),
) -> None:
    """Attach files to a saved session (copies into inbox and updates session metadata)."""
    from agent.ingest.attach import attach_files, format_attachments_summary
    from agent.session_store import load_session, save_session

    settings = get_settings()
    if not settings.ingest_enabled:
        console.print("[red]Ingest disabled. Set INGEST_ENABLED=true[/red]")
        raise typer.Exit(1)
    memory = load_session(session)
    if memory is None:
        console.print(f"[red]Session not found:[/red] {session}")
        raise typer.Exit(1)
    try:
        attach_files(memory, paths)
    except (FileNotFoundError, ValueError, OSError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    save_session(memory, force=True)
    summary = format_attachments_summary(memory)
    console.print(f"[green]Attached {len(paths)} file(s)[/green]")
    if summary:
        console.print(summary)


@app.command("index")
def index_workspace_cmd(
    full: bool = typer.Option(False, "--full", help="Full rebuild (wipe index)"),
    incremental: bool = typer.Option(
        False,
        "--incremental",
        help="Incremental sync only (default when KB_INCREMENTAL_ENABLED=true)",
    ),
) -> None:
    """Build semantic search index for the workspace."""
    settings = get_settings()
    if incremental or (settings.kb_incremental_enabled and not full):
        from agent.rag.index import sync_index

        stats = sync_index()
        console.print(
            f"[green]Synced[/green] added={stats['added']} updated={stats['updated']} "
            f"skipped={stats['skipped']} stale={stats['stale']}"
        )
        return
    stats = index_workspace(full=full)
    extra = ""
    if "added" in stats:
        extra = f" (added={stats['added']}, updated={stats['updated']})"
    console.print(
        f"[green]Indexed[/green] {stats['files']} files, {stats['chunks']} chunks{extra} "
        f"({index_stats()['chunks']} total)"
    )


@data_app.command("reset")
def data_reset_cmd(
    yes: bool = typer.Option(
        False,
        "--yes",
        help="Confirm deletion of local runtime data under .agent/",
    ),
) -> None:
    """Clear local agent runtime data (sessions, runs, skills, schedules, etc.)."""
    from agent.data_reset import reset_agent_data

    if not yes:
        console.print(
            "[yellow]This removes runs, goals, sessions, user skills, schedules, and logs.[/yellow]\n"
            "Settings (API keys) in .agent/settings.json are kept.\n"
            "Re-run with [bold]--yes[/bold] to confirm."
        )
        raise typer.Exit(1)
    try:
        stats = reset_agent_data(yes=True)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1) from exc
    console.print(
        f"[green]{APP_NAME} data reset complete.[/green] "
        f"Removed {stats['removed_files']} file(s), {stats['removed_dirs']} dir(s)."
    )


if __name__ == "__main__":
    app()
