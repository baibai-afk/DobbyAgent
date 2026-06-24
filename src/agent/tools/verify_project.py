from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.tools.base import Tool, ToolResult
from agent.tools.shell import RunCommandTool


def detect_verify_command(workspace: Path) -> str | None:
    if (workspace / "pyproject.toml").is_file() or (workspace / "pytest.ini").is_file():
        return "python -m pytest"
    if (workspace / "package.json").is_file():
        return "npm test --if-present"
    if (workspace / "Cargo.toml").is_file():
        return "cargo test"
    return None


class VerifyProjectTool(Tool):
    name = "verify_project"
    description = (
        "Run project tests or verification command in the workspace. "
        "Auto-detects pytest/npm/cargo when command is omitted."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Optional shell command; auto-detected when omitted",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Optional timeout override in seconds",
                },
            },
        }

    def run(
        self,
        command: str = "",
        timeout: int | None = None,
        *,
        memory: Any = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        workspace = settings.resolve_workspace()
        cmd = command.strip() or detect_verify_command(workspace)
        if not cmd:
            return ToolResult(
                success=False,
                output="Could not detect a verify command. Pass command explicitly.",
            )

        shell = RunCommandTool()
        result = shell.run(command=cmd, memory=memory, timeout=timeout)

        payload = _build_payload(cmd, result)
        return ToolResult(
            success=payload["passed"],
            output=json.dumps(payload, ensure_ascii=False, indent=2),
        )


def _build_payload(command: str, result: ToolResult) -> dict[str, Any]:
    exit_code = _extract_exit_code(result.output)
    passed = result.success and exit_code in (None, 0)
    preview = result.output
    if len(preview) > 2000:
        preview = preview[:1980] + "\n...(truncated)"
    failures: list[str] = []
    if not passed:
        for line in result.output.splitlines():
            lower = line.lower()
            if "failed" in lower or "error" in lower or line.strip().startswith("E "):
                failures.append(line.strip())
            if len(failures) >= 8:
                break
    return {
        "passed": passed,
        "command": command,
        "exit_code": exit_code,
        "failures": failures,
        "output_preview": preview,
    }


def _extract_exit_code(output: str) -> int | None:
    for line in reversed(output.splitlines()):
        if line.startswith("[exit_code]"):
            try:
                return int(line.split()[-1])
            except ValueError:
                return None
    return None
