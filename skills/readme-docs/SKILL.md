---
name: readme-docs
description: Write or update README and user-facing docs — accurate, scannable, no fluff
---

# README and docs workflow

Use when the user asks to document a project, update README, or add usage/setup instructions.

## Steps

1. **Audience** — who reads this (developers, end users, operators)? Match depth to that audience.
2. **Inventory** — read existing README and config (`.env.example`, scripts) so docs match reality.
3. **Structure** — typical sections: what it is, prerequisites, install/setup, configure, run, test, build/deploy, troubleshooting.
4. **Write** — `edit_file` or `write_file` on the doc paths the user named; use concrete commands copied from the repo (not invented flags).
5. **Verify** — spot-check that commands and paths exist; note anything you could not verify.
6. **Finish** — `finish_task` with files updated and what was added.

## Rules

- Do not create new markdown files the user did not ask for.
- Keep prose clear; use lists and code blocks for commands.
- Do not document secrets; reference `.env.example` for variable names only.
