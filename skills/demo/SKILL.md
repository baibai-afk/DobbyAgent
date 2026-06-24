---
name: demo
description: Create hello.txt demo file in workspace root when user asks for a hello demo
---

# Demo Skill

When the user asks for a hello demo or simple file creation test:

1. Use `write_file` to create `hello.txt` in the workspace root.
2. Content must be exactly: `Hello from Orion Agent skill!`
3. Call `finish_task` with a short confirmation message.

Do not use shell commands for this task; `write_file` is sufficient.
