"""Guard against function-local imports that shadow a name used earlier.

Python decides a name's scope from the whole function body, so a single
``from x import y`` inside a branch makes ``y`` local for the *entire* function.
Any use of ``y`` on a path that skips that import then raises
``UnboundLocalError`` at runtime instead of doing the obvious thing.

That is exactly how two silent bugs shipped in this codebase:

* ``loop._run_stream_body`` referenced the i18n helper ``agent_msg`` when a
  subagent's model returned an empty completion — but the local import of
  ``agent_msg`` only ran on the non-subagent path. The subagent therefore died
  with ``UnboundLocalError`` and returned an empty result, which surfaced as
  "sub-agents keep returning nothing".
* ``planner.run_dag_planning`` used module-level ``PlanNode`` before a redundant
  local import of the same name, so *every* DAG-planning cache hit crashed.

The scan is intentionally precision-first: it only reports uses of names that a
local import makes function-local, it understands branches/try/lambda/
comprehension scopes and blocks that never fall through, and it stays silent on
code that is unreachable after a terminating block.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.import_shadow_scan import check_file

AGENT_ROOT = Path(__file__).resolve().parent.parent / "src" / "agent"


class TestNoLocalImportShadowing(unittest.TestCase):
    def test_agent_sources_have_no_use_before_local_import(self) -> None:
        problems: list[str] = []
        for path in sorted(AGENT_ROOT.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            problems.extend(check_file(path))

        self.assertEqual(
            problems,
            [],
            "local imports shadow a name that is used earlier on some path; "
            "hoist the import to module level or move the use after it:\n"
            + "\n".join(problems),
        )

    def test_scan_detects_a_planted_use_before_local_import(self) -> None:
        """The checker must actually catch the pattern it exists to prevent."""
        import tempfile

        source = (
            "def f(flag):\n"
            "    if flag:\n"
            "        return helper(1)\n"
            "    from pkg import helper\n"
            "    return helper(2)\n"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "sample.py"
            path.write_text(source, encoding="utf-8")
            found = check_file(path)
        self.assertTrue(found, "planted use-before-import was not detected")

    def test_scan_accepts_a_plain_local_import(self) -> None:
        import tempfile

        source = (
            "def f(flag):\n"
            "    from pkg import helper\n"
            "    if flag:\n"
            "        return helper(1)\n"
            "    return helper(2)\n"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "sample.py"
            path.write_text(source, encoding="utf-8")
            self.assertEqual(check_file(path), [])


if __name__ == "__main__":
    unittest.main()
