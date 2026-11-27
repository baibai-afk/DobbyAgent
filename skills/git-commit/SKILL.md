---
name: git-commit
description: Create focused git commits with safe staging, clear messages, and no secrets
---

# Git commit workflow

Use when the user asks to commit, stage changes, or prepare a commit message.

## Steps

1. **Inspect** — `run_command`: `git status` and `git diff` (staged + unstaged). Read recent messages: `git log -5 --oneline`.
2. **Safety** — never commit `.env`, credentials, tokens, or large build artifacts unless explicitly requested. Warn if secrets appear in the diff.
3. **Stage selectively** — `git add` only files that belong to this logical change; do not bundle unrelated work.
4. **Message** — 1–2 sentences focused on *why*; match the repo's existing style (imperative, concise).
5. **Commit** — create the commit; if a hook modifies files, fix and make a **new** commit (do not amend unless the user asked and the last commit was not pushed).
6. **Confirm** — `git status` after commit; summarize hash and message in `finish_task`.

## Rules

- Do not run `git push` unless the user explicitly asks.
- Do not use destructive git commands (`reset --hard`, force push) without explicit user request.
- Do not update git config.
