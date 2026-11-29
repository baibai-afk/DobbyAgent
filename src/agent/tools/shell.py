from __future__ import annotations
import logging


import subprocess
import threading
import time
from typing import Any

from agent.config import get_settings
from agent.sandbox.docker_executor import is_docker_available, run_in_container
from agent.tools.base import Tool, ToolResult
from agent.tools.cancel import is_cancelled

logger = logging.getLogger(__name__)

def _is_dangerous(command: str) -> bool:
    """True when the command matches the hard-deny rule set."""
    from agent.security.command_guard import scan_command

    return scan_command(command) is not None


def _validate_command(command: str, *, locale: str = "en") -> ToolResult | None:
    """Hard deny before approval. Returns a blocking result, or ``None`` to proceed."""
    settings = get_settings()
    if not settings.dangerous_command_block_enabled:
        return None
    from agent.security.command_guard import block_message, scan_command

    risk = scan_command(command)
    if risk is None:
        return None
    return ToolResult(success=False, output=block_message(risk, locale))


def _kill_and_wait(proc: Any, out_thread: Any, err_thread: Any) -> None:
    """Kill the process and reap threads; a hung wait must not mask the result."""
    try:
        proc.kill()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001 - best effort: the process may already be gone
        logger.debug("kill/wait failed", exc_info=True)
    out_thread.join(timeout=1)
    err_thread.join(timeout=1)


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
        from agent.i18n.messages import locale_from_mem

        blocked = _validate_command(command, locale=locale_from_mem(memory))
        if blocked:
            return blocked

        if is_cancelled(memory):
            return ToolResult(success=False, output="Cancelled")

        settings = get_settings()
        effective_timeout = timeout if timeout and timeout > 0 else settings.shell_timeout
        if settings.docker_enabled and is_docker_available():
            return run_in_container(command, timeout=effective_timeout, readonly=False)

        workspace = settings.resolve_workspace()
        # cmd.exe cannot run bash heredocs ("此时不应有 <<"); rewrite them into
        # temp-file redirects before failing the whole step over syntax.
        rewrite_plan = None
        import os

        if os.name == "nt" and "<<" in command:
            from agent.tools.heredoc import cleanup, plan_heredoc_rewrite

            rewrite_plan = plan_heredoc_rewrite(command)
            if rewrite_plan is not None:
                command = rewrite_plan.command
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
                    logger.debug("_read_stream suppressed exception", exc_info=True)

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
                    _kill_and_wait(proc, out_thread, err_thread)
                    return ToolResult(success=False, output="Cancelled")
                if time.monotonic() >= deadline:
                    _kill_and_wait(proc, out_thread, err_thread)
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
        finally:
            if rewrite_plan is not None:
                from agent.tools.heredoc import cleanup

                cleanup(rewrite_plan)
