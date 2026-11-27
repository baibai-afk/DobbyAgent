---
name: write-tests
description: Add meaningful tests that cover real behavior, not trivial assertions
---

# Write tests workflow

Use when the user asks to add tests, improve coverage, or fix a failing test suite.

## Steps

1. **Discover** — find existing test layout (`tests/`, `*.test.ts`, `pytest`, etc.) via `list_directory` and `search_files`. Read 1–2 similar tests as templates.
2. **Target behavior** — test observable outcomes (API responses, file output, state changes), not implementation details.
3. **Implement** — add the smallest test(s) that would fail without the fix/feature; use project conventions (fixtures, mocks, temp dirs).
4. **Run** — execute the new or affected tests with `run_command`; fix failures before claiming done.
5. **Finish** — `finish_task` listing test files added/changed and command used to verify.

## Rules

- Do not add tests that only assert constants or mirror the implementation line-for-line.
- Prefer one focused test per behavior over one giant test file.
- If the project has no test runner, document how to run checks manually.
