---
name: code-review
description: Review code changes for correctness, risks, and style without drive-by refactors
---

# Code review workflow

Use when the user asks to review a PR, diff, patch, or local changes before merge.

## Steps

1. **Scope** — identify changed files (`git diff`, `search_files`, or user-provided paths). Read each changed region with surrounding context.
2. **Correctness** — logic errors, edge cases, null/empty handling, concurrency, error paths, off-by-one, API contract breaks.
3. **Security** — injection, path traversal, secrets in code, unsafe shell, missing auth on sensitive operations.
4. **Maintainability** — naming, duplication, test coverage for new behavior, breaking public APIs.
5. **Verdict** — group findings as **must fix** vs **optional**; cite file and line when possible.
6. **Finish** — `finish_task` with a short summary; offer to implement must-fix items only if the user wants edits.

## Rules

- Review-only unless the user asks you to apply fixes.
- Do not nitpick formatting that matches existing project style.
- Prefer spawning `spawn_subagent(role=reviewer)` for large diffs while you coordinate.
