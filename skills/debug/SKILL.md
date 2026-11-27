---
name: debug
description: Investigate and fix bugs with reproduction, root-cause analysis, and verified fixes
---

# Debug workflow

Use when the user reports a bug, regression, failing test, crash, or unexpected behavior.

## Steps

1. **Reproduce** — gather exact error message, stack trace, steps, and environment. Run the failing command or test yourself (`run_command` / `run_python`).
2. **Localize** — `search_files` and `read_file` around the failure; trace call path from symptom to source. Do not guess.
3. **Hypothesize** — form one concrete root-cause theory; if uncertain, add a minimal log or assertion to confirm before large edits.
4. **Fix minimally** — smallest change that fixes the root cause; avoid unrelated refactors.
5. **Verify** — re-run the failing case plus nearby tests; use `verify_project` when the project has a standard check.
6. **Report** — `finish_task` with cause, fix, and what you ran to confirm.

## Rules

- Fix the cause, not only the symptom.
- If multiple bugs exist, fix the blocking one first and note the rest.
- For flaky or environmental issues, state what you could and could not reproduce.
