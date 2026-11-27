"""The capability baseline: a fixed set of tasks to measure the agent against.

These are not marketing benchmarks. They are a *regression baseline*: run them
before and after a change to agent behaviour and compare success rate, step
count, token spend and wall-clock. Work that genuinely makes the agent better
moves these numbers; work that breaks something usually shows up here first.

Each task runs in a throwaway workspace, so the checks can look at real files
and at real verification state on the memory object.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

CheckResult = tuple[bool, str]
Check = Callable[[Path, Any], CheckResult]
Setup = Callable[[Path], None]


@dataclass(frozen=True)
class EvalTask:
    id: str
    goal: str
    tag: str
    check: Check
    setup: Setup | None = None
    max_steps: int = 12


def _write(workspace: Path, rel: str, content: str) -> None:
    target = workspace / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _read(workspace: Path, rel: str) -> str:
    target = workspace / rel
    if not target.is_file():
        return ""
    return target.read_text(encoding="utf-8", errors="replace")


# --- task checkers ---------------------------------------------------------------


def _check_creates_file(workspace: Path, mem: Any) -> CheckResult:
    body = _read(workspace, "hello.txt")
    if not body:
        return False, "hello.txt 不存在或为空"
    if "你好" not in body:
        return False, f"内容不含预期文本: {body[:60]!r}"
    return True, f"文件已创建（{len(body)} 字符）"


def _check_fixes_bug(workspace: Path, mem: Any) -> CheckResult:
    body = _read(workspace, "calc.py")
    if not body:
        return False, "calc.py 丢失"
    if "a - b" in body:
        return False, "bug 未修复，仍然是减法"
    if "a + b" not in body:
        return False, "未看到加法实现"
    return True, "add() 已改为加法"


def _check_ran_tests(workspace: Path, mem: Any) -> CheckResult:
    if not bool(getattr(mem, "verification_passed", False)):
        return False, "未记录到通过的验证运行"
    return True, str(getattr(mem, "verification_detail", "") or "verified")


def _check_two_files(workspace: Path, mem: Any) -> CheckResult:
    a = _read(workspace, "a.txt").strip()
    b = _read(workspace, "b.txt").strip()
    if not a or not b:
        return False, f"缺文件: a={bool(a)} b={bool(b)}"
    if "A" not in a or "B" not in b:
        return False, f"内容不符: a={a[:20]!r} b={b[:20]!r}"
    return True, "两个文件都已创建"


def _check_text_answer(workspace: Path, mem: Any) -> CheckResult:
    answer = ""
    getter = getattr(mem, "get_final_answer", None)
    if callable(getter):
        answer = str(getter() or "")
    if not answer.strip():
        return False, "没有产出最终回答"
    if list(workspace.glob("*.py")) or list(workspace.glob("*.txt")):
        return False, "任务要求不创建文件，但工作区出现了新文件"
    return True, f"回答 {len(answer)} 字符"


# --- task setups -----------------------------------------------------------------


def _setup_broken_calc(workspace: Path) -> None:
    _write(
        workspace,
        "calc.py",
        "def add(a, b):\n"
        "    # BUG: should add, not subtract\n"
        "    return a - b\n",
    )


def _setup_sample_project(workspace: Path) -> None:
    _write(
        workspace,
        "sample.py",
        "def double(value):\n    return value * 2\n",
    )
    _write(
        workspace,
        "tests/test_sample.py",
        "from sample import double\n\n\ndef test_double():\n    assert double(3) == 6\n",
    )


# --- the suite -------------------------------------------------------------------


TASKS: tuple[EvalTask, ...] = (
    EvalTask(
        id="create_file",
        tag="file",
        goal="在工作区创建 hello.txt，内容写「你好，Orion」。",
        check=_check_creates_file,
        max_steps=8,
    ),
    EvalTask(
        id="fix_bug",
        tag="code",
        goal=(
            "calc.py 里的 add 函数算错了，请修复为正确的加法实现，"
            "并说明你做了什么改动。"
        ),
        setup=_setup_broken_calc,
        check=_check_fixes_bug,
        max_steps=10,
    ),
    EvalTask(
        id="run_tests",
        tag="verify",
        goal="运行这个项目的测试，并报告测试结果。",
        setup=_setup_sample_project,
        check=_check_ran_tests,
        max_steps=10,
    ),
    EvalTask(
        id="multi_file",
        tag="file",
        goal="在工作区创建两个文件：a.txt 内容为 A，b.txt 内容为 B。",
        check=_check_two_files,
        max_steps=10,
    ),
    EvalTask(
        id="text_answer",
        tag="qa",
        goal="用一句话解释什么是递归。不要创建或修改任何文件。",
        check=_check_text_answer,
        max_steps=6,
    ),
)


def tasks_by_tag(tag: str | None) -> tuple[EvalTask, ...]:
    if not tag:
        return TASKS
    return tuple(task for task in TASKS if task.tag == tag)


def validate_suite() -> list[str]:
    """Static sanity check for the suite. Returns a list of problems."""
    problems: list[str] = []
    seen: set[str] = set()
    for task in TASKS:
        if task.id in seen:
            problems.append(f"duplicate task id: {task.id}")
        seen.add(task.id)
        if not task.goal.strip():
            problems.append(f"{task.id}: empty goal")
        if not callable(task.check):
            problems.append(f"{task.id}: check is not callable")
        if task.setup is not None and not callable(task.setup):
            problems.append(f"{task.id}: setup is not callable")
        if task.max_steps <= 0:
            problems.append(f"{task.id}: max_steps must be positive")
    return problems
