---
name: explore
description: Explore and explain a codebase — architecture, entry points, and where to change things
---

# Explore codebase workflow

Use when the user asks how something works, where code lives, or for an architecture overview.

## Steps

1. **Clarify goal** — what feature, bug, or question? If vague, `ask_user` for the specific area (e.g. auth, API, UI).
2. **Map** — `list_directory` from repo root; read README, `pyproject.toml`, `package.json`, or main entry files.
3. **Trace** — `search_files` for keywords (routes, handlers, components); `read_file` key modules only — do not dump entire trees.
4. **Explain** — structure answer as: entry point → main flow → extension points → relevant file paths.
5. **Finish** — `finish_task` or concise answer; suggest next step (e.g. load `coding` skill to implement).

## Rules

- Read before claiming; cite paths you actually opened.
- For large repos, use `spawn_subagent(role=explorer)` and synthesize its findings.
- Do not edit files unless the user asked for changes.
