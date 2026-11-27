"""Bash heredoc rewriting for run_command on Windows (cmd.exe)."""

from __future__ import annotations

from agent.tools.heredoc import cleanup, plan_heredoc_rewrite


def test_quoted_heredoc_to_redirect() -> None:
    plan = plan_heredoc_rewrite("python - <<'PY'\nprint(1)\nprint(2)\nPY")
    assert plan is not None
    assert plan.command.startswith('python - < "')
    body = open(plan.temp_files[0], encoding="utf-8").read()
    assert body == "print(1)\nprint(2)\n"
    cleanup(plan)


def test_unquoted_and_dash_variants() -> None:
    plan = plan_heredoc_rewrite("cat > out.txt <<EOF\nhello\nEOF")
    assert plan is not None
    assert '< "' in plan.command and ">>" not in plan.command
    assert open(plan.temp_files[0], encoding="utf-8").read() == "hello\n"

    plan2 = plan_heredoc_rewrite("python - <<-X\n\tcode()\n\tX")
    assert plan2 is not None
    assert open(plan2.temp_files[0], encoding="utf-8").read() == "code()\n"
    cleanup(plan)
    cleanup(plan2)


def test_here_string() -> None:
    plan = plan_heredoc_rewrite('tr a-z A-Z <<< "hello world"')
    assert plan is not None
    assert "< " in plan.command and "<<<" not in plan.command
    assert open(plan.temp_files[0], encoding="utf-8").read() == "hello world\n"
    cleanup(plan)


def test_unterminated_heredoc_not_rewritten() -> None:
    # Parsing cannot claim the body; leave it to fail in the shell.
    assert plan_heredoc_rewrite("python - <<'PY'\nprint(1)") is None


def test_no_heredoc_is_noop() -> None:
    assert plan_heredoc_rewrite("python -m pytest tests -q") is None
    assert plan_heredoc_rewrite("echo a < b") is None


def test_multiple_heredocs() -> None:
    command = "paste <<A <<B\none\nA\ntwo\nB"
    plan = plan_heredoc_rewrite(command)
    assert plan is not None
    assert len(plan.temp_files) == 2
    assert open(plan.temp_files[0], encoding="utf-8").read() == "one\n"
    assert open(plan.temp_files[1], encoding="utf-8").read() == "two\n"
    cleanup(plan)


def test_diagnosis_rule_matches_cmd_error() -> None:
    from agent.tools.diagnostics import diagnose_tool_failure

    diagnosis = diagnose_tool_failure(
        "run_command", {}, "[stderr]\n此时不应有 <<。\n[exit_code] 1"
    )
    assert diagnosis is not None and diagnosis.code == "heredoc_unsupported"
    diagnosis2 = diagnose_tool_failure("run_command", {}, "<< was unexpected at this time.")
    assert diagnosis2 is not None and diagnosis2.code == "heredoc_unsupported"
