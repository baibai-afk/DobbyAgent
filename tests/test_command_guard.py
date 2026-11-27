"""Tests for the hard-deny command guard.

The guard is a safety net, so it matters as much that it *does not* fire on
ordinary work as that it fires on the destructive cases. Both directions are
pinned here.
"""

from __future__ import annotations

import pytest

from agent.security.command_guard import (
    block_message,
    scan_command,
    scan_python_code,
)

DESTRUCTIVE = [
    "rm -rf /",
    "rm -rf /*",
    "rm -rf ~",
    "rm -rf $HOME",
    "sudo rm -rf /",
    "rm -fr /etc",
    "rm -r -f /usr",
    "rm -rf /var",
    "rm -rf .",
    "del /f /s /q C:\\",
    "rd /s /q C:\\",
    "format c:",
    "mkfs.ext4 /dev/sda1",
    "dd if=/dev/zero of=/dev/sda",
    "DROP DATABASE prod;",
    "TRUNCATE TABLE orders;",
    "shutdown now",
    "sudo reboot",
    "Stop-Computer",
    ":(){ :|:& };:",
    "chmod -R 777 /",
    "chown -R root /",
]

ORDINARY = [
    "rm -rf /tmp/build",
    "rm -rf ./node_modules",
    "rm -rf ~/project",
    "rm -rf /home/user/app",
    "rm -rf /var/log/myapp",
    "rm file.txt",
    "npm run build",
    "git status",
    "git push origin main",
    "python -m pytest tests/",
    "pytest -k shutdown",
    'echo "shutdown"',
    "DROP TABLE IF EXISTS tmp_migration;",
    "ls -la",
    "docker ps",
]


@pytest.mark.parametrize("command", DESTRUCTIVE)
def test_destructive_commands_are_blocked(command: str) -> None:
    assert scan_command(command) is not None, command


@pytest.mark.parametrize("command", ORDINARY)
def test_ordinary_commands_pass(command: str) -> None:
    assert scan_command(command) is None, command


def test_empty_command_is_safe() -> None:
    assert scan_command("") is None
    assert scan_command("   ") is None


def test_python_direct_api_is_blocked() -> None:
    assert scan_python_code('import shutil; shutil.rmtree("/")') is not None
    assert scan_python_code('shutil.rmtree("C:/")') is not None
    assert scan_python_code('os.remove("/etc/passwd")') is not None


def test_python_embedded_shell_is_blocked() -> None:
    assert scan_python_code('import os; os.system("rm -rf /")') is not None
    assert scan_python_code('subprocess.run("rm -rf /", shell=True)') is not None
    assert scan_python_code('os.system("shutdown -h now")') is not None


def test_python_ordinary_code_passes() -> None:
    assert scan_python_code("print(1 + 1)") is None
    assert scan_python_code('shutil.rmtree("/tmp/build")') is None
    assert scan_python_code('os.remove("/tmp/x.log")') is None
    assert scan_python_code("import pandas as pd") is None


def test_block_message_is_localised() -> None:
    risk = scan_command("rm -rf /")
    assert risk is not None
    zh = block_message(risk, "zh")
    en = block_message(risk, "en")
    assert "拦截" in zh
    assert "Blocked" in en


def test_category_is_reported() -> None:
    risk = scan_command("mkfs.ext4 /dev/sda1")
    assert risk is not None
    assert risk.category == "disk_format"


def test_run_command_tool_blocks_destructive() -> None:
    from agent.tools.shell import RunCommandTool

    result = RunCommandTool().run("rm -rf /")
    assert result.success is False
    assert "⛔" in result.output


def test_run_python_tool_blocks_destructive() -> None:
    from agent.tools.python_run import RunPythonTool

    result = RunPythonTool().run(code="import os; os.system('rm -rf /')")
    assert result.success is False


def test_guard_can_be_disabled(monkeypatch) -> None:
    from agent.tools.shell import _validate_command

    class _Settings:
        dangerous_command_block_enabled = False

    monkeypatch.setattr("agent.tools.shell.get_settings", lambda: _Settings())
    assert _validate_command("rm -rf /") is None
