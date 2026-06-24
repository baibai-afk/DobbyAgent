from __future__ import annotations

import subprocess
from typing import Any

from agent.config import get_settings
from agent.sandbox.docker_executor import is_docker_available, run_in_container
from agent.tools.base import Tool, ToolResult
from agent.tools.file import _resolve_safe_path

MAX_OUTPUT_CHARS = 50_000


class RunPythonTool(Tool):
    name = "run_python"
    description = (
        "Run Python code inline or execute a .py file in the workspace. "
        "Uses Docker sandbox when available."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Inline Python code"},
                "path": {
                    "type": "string",
                    "description": "Path to a .py file in the workspace",
                },
            },
            "required": [],
        }

    def run(self, code: str | None = None, path: str | None = None, **_: Any) -> ToolResult:
        if not code and not path:
            return ToolResult(success=False, output="Provide either code or path.")
        if code and path:
            return ToolResult(success=False, output="Provide only one of code or path.")

        settings = get_settings()

        if path:
            try:
                target = _resolve_safe_path(path)
                if not target.exists():
                    return ToolResult(success=False, output=f"File not found: {path}")
                rel = target.name
                shell_cmd = f"python {rel}"
            except PermissionError as exc:
                return ToolResult(success=False, output=str(exc))
        else:
            escaped = (code or "").replace("'", "'\"'\"'")
            shell_cmd = f"python -c '{escaped}'"

        if settings.docker_enabled and is_docker_available():
            return run_in_container(shell_cmd, timeout=settings.shell_timeout, readonly=False)

        return _run_local_python(code, path, settings.shell_timeout)


def _run_local_python(code: str | None, path: str | None, timeout: int) -> ToolResult:
    settings = get_settings()
    workspace = settings.resolve_workspace()
    try:
        if path:
            target = _resolve_safe_path(path)
            cmd = ["python", str(target)]
        else:
            cmd = ["python", "-c", code or ""]
        result = subprocess.run(
            cmd,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (result.stdout or "") + (result.stderr or "")
        if len(output) > MAX_OUTPUT_CHARS:
            output = output[:MAX_OUTPUT_CHARS] + "\n...[truncated]"
        output += f"\n[exit_code] {result.returncode}"
        return ToolResult(success=result.returncode == 0, output=output.strip())
    except subprocess.TimeoutExpired:
        return ToolResult(success=False, output=f"Python timed out after {timeout}s")
    except OSError as exc:
        return ToolResult(success=False, output=f"Failed to run Python: {exc}")
