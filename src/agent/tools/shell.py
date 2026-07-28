from __future__ import annotations

import re
import subprocess
import threading
import time
from typing import Any

from agent.config import get_settings
from agent.sandbox.docker_executor import is_docker_available, run_in_container
from agent.tools.base import Tool, ToolResult
from agent.tools.cancel import is_cancelled

DANGEROUS_PATTERNS = [
    re.compile(r"rm\s+(-\w*\s+)*-rf\s+[/\\]", re.IGNORECASE),
    re.compile(r"mkfs\.", re.IGNORECASE),
    re.compile(r"dd\s+if=", re.IGNORECASE),
    re.compile(r">\s*/dev/sd", re.IGNORECASE),
    re.compile(r"format\s+[a-z]:", re.IGNORECASE),
    re.compile(r"del\s+/[fq]", re.IGNORECASE),
    re.compile(r"rmdir\s+/s", re.IGNORECASE),
]


def _is_dangerous(command: str) -> bool:
    return any(pattern.search(command) for pattern in DANGEROUS_PATTERNS)


def _validate_command(command: str) -> ToolResult | None:
    if _is_dangerous(command):
        return ToolResult(success=False, output="Command blocked for safety reasons.")
    return None


def _emit_output(memory: Any, text: str) -> None:
    if not text or memory is None:
        return
    emit = getattr(memory, "emit_tool_output", None)
    if callable(emit):
        emit(text, tool="run_command")


class RunCommandTool(Tool):
    name = "run_command"
    description = (
        "Run a shell command inside the workspace directory. "
        "Uses Docker sandbox when available. "
        "Whitelisted read-only commands run without extra confirmation; "
        "other commands require user approval with a warning."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to execute"},
            },
            "required": ["command"],
        }

    def run(self, command: str, *, memory: Any = None, timeout: int | None = None, **_: Any) -> ToolResult:
        blocked = _validate_command(command)
        if blocked:
            return blocked

        if is_cancelled(memory):
            return ToolResult(success=False, output="Cancelled")

        settings = get_settings()
        effective_timeout = timeout if timeout and timeout > 0 else settings.shell_timeout
        if settings.docker_enabled and is_docker_available():
            return run_in_container(command, timeout=effective_timeout, readonly=False)

        workspace = settings.resolve_workspace()
        try:
            proc = subprocess.Popen(
                command,
                shell=True,
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            stdout_parts: list[str] = []
            stderr_parts: list[str] = []

            def _read_stream(stream: Any, parts: list[str], *, stderr: bool = False) -> None:
                try:
                    while True:
                        chunk = stream.readline()
                        if chunk == "":
                            break
                        parts.append(chunk)
                        if stderr:
                            _emit_output(memory, f"[stderr] {chunk}")
                        else:
                            _emit_output(memory, chunk)
                except Exception:
                    pass

            out_thread = threading.Thread(
                target=_read_stream, args=(proc.stdout, stdout_parts), daemon=True
            )
            err_thread = threading.Thread(
                target=_read_stream,
                args=(proc.stderr, stderr_parts),
                kwargs={"stderr": True},
                daemon=True,
            )
            out_thread.start()
            err_thread.start()

            deadline = time.monotonic() + effective_timeout
            while proc.poll() is None:
                if is_cancelled(memory):
                    proc.kill()
                    proc.wait(timeout=5)
                    out_thread.join(timeout=1)
                    err_thread.join(timeout=1)
                    return ToolResult(success=False, output="Cancelled")
                if time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait(timeout=5)
                    out_thread.join(timeout=1)
                    err_thread.join(timeout=1)
                    return ToolResult(
                        success=False,
                        output=f"Command timed out after {effective_timeout}s",
                    )
                time.sleep(0.05)

            out_thread.join(timeout=2)
            err_thread.join(timeout=2)
            stdout = "".join(stdout_parts).rstrip()
            stderr = "".join(stderr_parts).rstrip()
            output_parts: list[str] = []
            if stdout:
                output_parts.append(stdout)
            if stderr:
                output_parts.append(f"[stderr]\n{stderr}")
            output_parts.append(f"[exit_code] {proc.returncode}")
            success = proc.returncode == 0
            return ToolResult(success=success, output="\n".join(output_parts))
        except OSError as exc:
            return ToolResult(success=False, output=f"Failed to run command: {exc}")
