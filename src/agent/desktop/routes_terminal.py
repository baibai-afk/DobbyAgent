from __future__ import annotations

import subprocess
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from agent.config import get_settings
from agent.tools.shell import _validate_command

router = APIRouter(prefix="/api/terminal", tags=["terminal"])


class TerminalRunRequest(BaseModel):
    command: str = Field(min_length=1, max_length=8000)


class TerminalRunResponse(BaseModel):
    success: bool
    output: str
    exit_code: int


@router.post("/run", response_model=TerminalRunResponse)
def run_terminal_command(body: TerminalRunRequest) -> TerminalRunResponse:
    command = body.command.strip()
    if not command:
        raise HTTPException(status_code=400, detail="command is required")

    settings = get_settings()
    blocked = _validate_command(command)
    if blocked:
        raise HTTPException(status_code=400, detail=blocked.output)

    workspace = settings.resolve_workspace()
    timeout = max(5, int(settings.shell_timeout or 120))
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=408, detail=f"Command timed out after {timeout}s") from None
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    output = (result.stdout or "") + (result.stderr or "")
    if len(output) > 50_000:
        output = output[:50_000] + "\n...[truncated]"
    if result.returncode != 0:
        output = (output.rstrip() + f"\n[exit_code] {result.returncode}").strip()

    return TerminalRunResponse(
        success=result.returncode == 0,
        output=output.strip(),
        exit_code=int(result.returncode),
    )
