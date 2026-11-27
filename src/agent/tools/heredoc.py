"""Bash heredoc / here-string support for ``run_command`` on Windows.

The model loves ``python - <<'EOF' ... EOF`` — it works in bash, but
``subprocess(shell=True)`` on Windows runs cmd.exe, which answers with
``此时不应有 <<`` ("<< was unexpected at this time"). The whole step then fails
for a purely syntactic reason.

This module rewrites heredocs into equivalent temp-file input redirects:

    python - <<'PY'
    print(1)
    PY

becomes::

    python - < "C:\\...\\tmpXYZ.heredoc"

Only used when ``os.name == "nt"``; on POSIX bash handles heredocs natively.
Parsing is deliberately conservative: anything unexpected returns ``None`` and
the original command runs (and fails) as-is, where the failure diagnosis
explains the limitation.
"""

from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass, field

# <<EOF  <<'EOF'  <<-'EOF'  — a word delimiter, not the here-string "<<<".
_HEREDOC_RE = re.compile(r"<<(-?)(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
# <<<"word" / <<<'word' / <<<word
_HERE_STRING_RE = re.compile(r'<<<\s*(?:"([^"]*)"|\'([^\']*)\'|(\S+))')


@dataclass
class RewritePlan:
    """A rewritten command plus the temp files the caller must clean up."""

    command: str
    temp_files: list[str] = field(default_factory=list)


def has_heredoc(command: str) -> bool:
    return "<<" in command


def plan_heredoc_rewrite(command: str) -> RewritePlan | None:
    """Rewrite heredocs / here-strings into ``< tmpfile`` redirects.

    Returns ``None`` when there is nothing (or nothing safely parseable) to
    rewrite. Never raises.
    """
    try:
        if "<<" not in command:
            return None
        lines = command.splitlines()
        if not lines:
            return None
        head = lines[0]
        rest = lines[1:]

        plan = RewritePlan(command="")
        rewritten = head
        consumed = 0  # how many of ``rest`` are heredoc bodies already claimed

        for match in _HEREDOC_RE.finditer(head):
            dash, _quote, delimiter = match.group(1), match.group(2), match.group(3)
            body: list[str] = []
            while consumed < len(rest):
                line = rest[consumed]
                consumed += 1
                probe = line.lstrip("\t") if dash else line
                if probe.strip() == delimiter:
                    break
                # POSIX `<<-`: leading tabs are stripped from every body line.
                body.append(probe if dash else line)
            else:
                return None  # unterminated heredoc: let the shell report it
            plan.temp_files.append(_write_body(body))
            rewritten = (
                rewritten[: match.start()]
                + f'< "{plan.temp_files[-1]}"'
                + rewritten[match.end():]
            )

        # Here-strings: `cat <<< "hello"` — write the word to a file, redirect.
        def _replace_here_string(m: re.Match[str]) -> str:
            word = next(g for g in m.groups() if g is not None)
            plan.temp_files.append(_write_body([word]))
            return f'< "{plan.temp_files[-1]}"'

        rewritten = _HERE_STRING_RE.sub(_replace_here_string, rewritten)

        if consumed < len(rest):
            # Trailing lines no heredoc claimed — malformed; do not guess.
            return None

        if not plan.temp_files:
            return None
        plan.command = rewritten
        return plan
    except Exception:  # noqa: BLE001 - rewriting is best-effort only
        return None


def _write_body(lines: list[str]) -> str:
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".heredoc", delete=False, encoding="utf-8", newline="\n"
    )
    try:
        handle.write("\n".join(lines) + "\n")
    finally:
        handle.close()
    return handle.name


def cleanup(plan: RewritePlan | None) -> None:
    """Remove the temp files a rewrite created (best effort)."""
    if not plan:
        return
    import os

    for name in plan.temp_files:
        try:
            os.unlink(name)
        except OSError:
            pass
