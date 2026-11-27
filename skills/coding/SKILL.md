---
name: coding
description: Implement or fix code with read-first edits, minimal diffs, and verification
---

# Coding workflow

Use this skill when the user asks to implement features, fix bugs, refactor code, or modify project files.

## Steps

1. **Understand** — `search_files` / `list_directory` to locate relevant files; `read_file` each file you will change and nearby callers/tests.
2. **Plan briefly** — note the smallest set of edits; avoid drive-by refactors.
3. **Edit** — prefer `edit_file` with enough context in `old_string` to be unique; use `write_file` only for new files.
4. **Verify** — run `verify_project` or the project's test command; if tests fail, fix before reporting done.
5. **Summarize** — in `finish_task`, list changed paths and verification outcome.

## Rules

- Match existing style (imports, naming, patterns).
- Do not change unrelated files or behavior.
- For multi-file work, consider `spawn_subagent(role=coder)` then `spawn_subagent(role=reviewer)`.
