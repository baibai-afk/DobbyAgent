from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import time
from typing import Any

from agent.config import get_settings
from agent.multi.handoff import parse_handoff
from agent.prompts.coding import CODER_CLI_GUIDELINES
from agent.prompts.workspace_rules import load_workspace_rules_section
from agent.tools.cancel import is_cancelled

_HANDOFF_SCHEMA_HINT = (
    '{"status":"done|partial|blocked","summary":"...",'
    '"files_changed":[],"commands_run":[],"artifacts":[],"blockers":[],"verify_suggestions":[]}'
)


def resolve_cli_binary() -> str | None:
    settings = get_settings()
    return shutil.which(settings.coder_cli_binary.strip() or "opencode")


def is_coder_cli_available() -> tuple[bool, str]:
    settings = get_settings()
    if not settings.coder_cli_enabled:
        return False, "External coder CLI is disabled (CODER_CLI_ENABLED=false)."
    binary = resolve_cli_binary()
    if not binary:
        name = settings.coder_cli_binary.strip() or "opencode"
        return False, f"Coder CLI binary '{name}' not found in PATH."
    try:
        proc = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            cwd=str(settings.resolve_workspace()),
        )
        version = (proc.stdout or proc.stderr or "").strip().splitlines()[0]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Failed to run coder CLI: {exc}"
    return True, f"{binary} ({version or 'ok'})"


def get_cli_version() -> str | None:
    binary = resolve_cli_binary()
    if not binary:
        return None
    try:
        proc = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        text = (proc.stdout or proc.stderr or "").strip()
        return text.splitlines()[0] if text else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def build_coder_prompt(task: str, context: str | None = None) -> str:
    settings = get_settings()
    workspace = settings.resolve_workspace()
    parts = [f"Task:\n{task.strip()}"]
    if context and context.strip():
        parts.append(f"Background:\n{context.strip()}")
    rules = load_workspace_rules_section(workspace).strip()
    if rules:
        parts.append(rules)
    parts.append(CODER_CLI_GUIDELINES.strip())
    parts.append(
        "When you finish, include a JSON handoff object (plain JSON or fenced) with fields: "
        "status, summary, files_changed, commands_run, artifacts, blockers, verify_suggestions.\n"
        f"Example schema: {_HANDOFF_SCHEMA_HINT}"
    )
    return "\n\n".join(parts)


def _extra_args() -> list[str]:
    settings = get_settings()
    raw = (settings.coder_cli_extra_args or "").strip()
    if not raw:
        return []
    return shlex.split(raw, posix=False)


def _resolve_model(model: str | None) -> str:
    settings = get_settings()
    return (
        (model or "").strip()
        or (settings.coder_cli_model or "").strip()
        or settings.default_model
    )


def build_cli_argv(*, binary: str, model: str, prompt: str, use_run_subcommand: bool) -> list[str]:
    settings = get_settings()
    fmt = (settings.coder_cli_output_format or "json").strip() or "json"
    extra = _extra_args()
    if use_run_subcommand:
        return [binary, *extra, "run", "--model", model, "-f", fmt, "-q", prompt]
    return [binary, *extra, "-p", prompt, "-f", fmt, "-q"]


def parse_cli_output(stdout: str) -> dict[str, Any]:
    text = (stdout or "").strip()
    if not text:
        return parse_handoff("")

    parsed = _try_parse_json_blob(text)
    if isinstance(parsed, dict):
        if "handoff" in parsed and isinstance(parsed["handoff"], dict):
            return parse_handoff(json.dumps(parsed["handoff"], ensure_ascii=False))
        if any(key in parsed for key in ("summary", "status", "files_changed")):
            return parse_handoff(json.dumps(parsed, ensure_ascii=False))
        if "content" in parsed:
            return parse_handoff(str(parsed["content"]))
        if "message" in parsed:
            return parse_handoff(str(parsed["message"]))
        if "output" in parsed:
            return parse_handoff(str(parsed["output"]))

    return parse_handoff(text)


def _try_parse_json_blob(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except json.JSONDecodeError:
            pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return None


def _should_fallback(stderr: str, stdout: str) -> bool:
    combined = f"{stderr}\n{stdout}".lower()
    markers = (
        "unknown command",
        "not found",
        "invalid subcommand",
        "unrecognized",
        "no such command",
    )
    return any(marker in combined for marker in markers)


def run_coder_cli(
    *,
    task: str,
    context: str | None = None,
    model: str | None = None,
    memory: Any = None,
) -> tuple[bool, str, int | None]:
    settings = get_settings()
    ok, detail = is_coder_cli_available()
    if not ok:
        return False, detail, None

    binary = resolve_cli_binary()
    assert binary is not None

    prompt = build_coder_prompt(task, context)
    effective_model = _resolve_model(model)
    workspace = settings.resolve_workspace()
    timeout = max(int(settings.coder_cli_timeout), 1)

    for use_run in (True, False):
        argv = build_cli_argv(
            binary=binary,
            model=effective_model,
            prompt=prompt,
            use_run_subcommand=use_run,
        )
        success, output, exit_code = _run_process(argv, cwd=workspace, timeout=timeout, memory=memory)
        if success or exit_code is None:
            return success, output, exit_code
        if use_run and _should_fallback("", output):
            continue
        if use_run:
            continue
        return success, output, exit_code

    return False, "Coder CLI failed to run.", None


def _run_process(
    argv: list[str],
    *,
    cwd: Any,
    timeout: int,
    memory: Any,
) -> tuple[bool, str, int | None]:
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as exc:
        return False, f"Failed to start coder CLI: {exc}", None

    deadline = time.monotonic() + timeout
    while proc.poll() is None:
        if is_cancelled(memory):
            proc.kill()
            proc.wait(timeout=5)
            return False, "Cancelled", proc.returncode
        if time.monotonic() >= deadline:
            proc.kill()
            proc.wait(timeout=5)
            return False, f"Coder CLI timed out after {timeout}s", proc.returncode
        time.sleep(0.1)

    stdout, stderr = proc.communicate(timeout=1)
    parts: list[str] = []
    if stdout:
        parts.append(stdout.rstrip())
    if stderr:
        parts.append(f"[stderr]\n{stderr.rstrip()}")
    output = "\n".join(parts)
    exit_code = proc.returncode
    return exit_code == 0, output, exit_code
