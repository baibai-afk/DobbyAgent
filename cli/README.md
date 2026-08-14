# Orion Agent CLI

Terminal interface and setup scripts for Orion Agent.

## Windows

| Script | Purpose |
|--------|---------|
| [`setup.bat`](setup.bat) | One-click environment setup (venv, deps, `.env`) |
| [`chat.bat`](chat.bat) | Launch interactive TUI (`agent chat`) |
| [`install-daemon.bat`](install-daemon.bat) | Install schedule daemon as Windows service (NSSM) |

Run from repository root context — each script `cd`s to the repo root automatically.

## Linux / macOS

```bash
bash cli/setup.sh
agent chat
```

## Python entry point

After `pip install -e .`:

```bash
agent --help
agent run "your task"
agent chat
```

Implementation: [`src/agent/cli/`](../src/agent/cli/) (`app.py` + `tui/`).
