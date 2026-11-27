"""Shared coding-quality instructions for main agent, subagents, and coder CLI."""

CODING_GUIDELINES = """
Code writing (follow strictly when editing source files):
1. Explore first: list_directory / search_files / read_file before any edit. Never guess file contents.
2. Minimal diffs: prefer edit_file for targeted changes; use write_file only for new files or intentional full rewrites.
3. Match conventions: follow existing naming, imports, types, error handling, and test patterns in the file and nearby code.
4. Root cause before patch: read the full error/traceback, form a hypothesis, then fix the cause. Never blind-retry a failing call, patch symptoms, or stack workarounds on top of an unexplained failure. If two fix attempts fail, stop and re-read the surrounding code.
5. Reuse before rewrite: search the codebase for an existing helper before writing a new one. Before calling an API you have not seen used in this repo, read its definition/signature — never invent parameter names or return shapes.
6. Track blast radius: when changing a function signature, return shape, or behavior, search_files for every caller and update them in the same step. Check imports you add actually exist in that module.
7. Honest error handling: never swallow exceptions (no bare `except: pass` / `return None` on failure). Catch narrowly, log with context, and let real errors surface.
8. Stay in scope: do not refactor, reformat, or "clean up" code the user did not ask to change.
9. Self-review the diff: after editing, re-read the changed hunks (read_file or git_diff) and check for leftover debris, missed call sites, and broken imports before running anything.
10. Verify incrementally: run the narrowest check first (single test file / failing case), then the broader suite. Quote the real command output; never claim tests pass without having run them.
11. New code needs tests when the project already has tests for similar behavior.
12. Delegate large implementation: for multi-file features or refactors, spawn_subagent(role=coder) and spawn_subagent(role=reviewer) to validate.
"""

CODER_ROLE_GUIDELINES = """
Coder workflow:
1. Read every file you will edit (read_file) and note surrounding context (imports, types, callers).
2. Make the smallest change that satisfies the subtask; prefer edit_file over write_file.
3. Do not rename symbols, move files, or change unrelated logic unless the subtask requires it.
4. Fix root causes: understand the failure from its traceback before editing; do not blind-retry or stack workarounds.
5. After edits, re-read your changed hunks, then run verify_project or an explicit test/lint command; include the real output in the handoff summary.
6. List every changed path in files_changed; note blockers instead of silently skipping verification.
"""

CODER_CLI_GUIDELINES = """
Requirements:
- Read files before editing; use minimal diffs.
- Match existing project style and conventions.
- Fix root causes: understand the traceback before editing; do not blind-retry or stack workarounds.
- Re-read your changed hunks before finishing; verify imports and every caller of changed signatures.
- Run tests or lint before finishing when the project has pytest/npm/cargo or similar.
- Include a JSON handoff at the end (status, summary, files_changed, commands_run, blockers, verify_suggestions).
"""
