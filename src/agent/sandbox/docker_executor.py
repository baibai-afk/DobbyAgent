from __future__ import annotations

import subprocess
from pathlib import Path

from agent.config import get_settings
from agent.tools.base import ToolResult

_docker_available: bool | None = None


def is_docker_available() -> bool:
    global _docker_available
    if _docker_available is not None:
        return _docker_available
    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        _docker_available = result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        _docker_available = False
    return _docker_available


def reset_docker_cache() -> None:
    global _docker_available
    _docker_available = None


def run_in_container(
    shell_command: str,
    *,
    timeout: int | None = None,
    readonly: bool = False,
) -> ToolResult:
    settings = get_settings()
    if not settings.docker_enabled or not is_docker_available():
        return ToolResult(success=False, output="Docker is not available.")

    workspace = settings.resolve_workspace()
    mount_mode = "ro" if readonly else "rw"
    timeout = timeout or settings.shell_timeout
    network = settings.docker_network

    docker_cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{workspace}:/workspace:{mount_mode}",
        "-w",
        "/workspace",
        "--memory",
        "512m",
        "--network",
        network,
        settings.docker_image,
        "sh",
        "-c",
        shell_command,
    ]

    try:
        result = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        parts: list[str] = []
        if result.stdout:
            parts.append(result.stdout.rstrip())
        if result.stderr:
            parts.append(f"[stderr]\n{result.stderr.rstrip()}")
        parts.append(f"[exit_code] {result.returncode}")
        parts.append("[sandbox] docker")
        return ToolResult(success=result.returncode == 0, output="\n".join(parts))
    except subprocess.TimeoutExpired:
        return ToolResult(success=False, output=f"Docker command timed out after {timeout}s")
    except OSError as exc:
        return ToolResult(success=False, output=f"Docker execution failed: {exc}")
