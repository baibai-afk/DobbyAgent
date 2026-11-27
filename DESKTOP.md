# Orion Agent Desktop

WorkBuddy-style desktop UI for Orion Agent (Electron + React + Python FastAPI).

## Prerequisites

- Python 3.11+ with project venv: `pip install -e ".[desktop]"`
- Node.js 18+

## Development

From repository root:

```bash
pip install -e ".[desktop]"
npm install
npm install --prefix frontend
npm run dev
```

Or on Windows, double-click **`start.bat`** in the repository root (auto-installs deps if missing).

This starts:

1. Python API on `http://127.0.0.1:8770` (`agent desktop serve`)
2. Vite dev server on `http://localhost:8780` (override with `VITE_DEV_PORT`)
3. Electron window

API only (debug):

```bash
agent desktop serve
agent desktop url
```

## Production build

### Windows installer

Requirements: **Python 3.11+**, **Node.js 18+**, internet (first-time npm/pip download).

Double-click **`pack.bat`** in the repository root, or:

```bash
npm install
npm install --prefix frontend
pack.bat
```

Output in **`release/`**:

| File | Description |
|------|-------------|
| `Orion Agent-Setup-0.1.0.exe` | NSIS installer (choose install dir, Start Menu + desktop shortcuts) |

The installer bundles a private Python runtime (`python-env` in resources). No separate Python install required for end users.

### Dev / manual build

```bash
npm run build
powershell -File scripts/build-python-env.ps1
npm run dist:win
```

Unpacked app only (for debugging layout):

```bash
npm run pack
```

Legacy note: running `electron .` after `npm run build` still uses repo `.venv` if present.

## Sidebar features

| Nav | Route | API |
|-----|-------|-----|
| 对话 | `/` | `POST /api/chat/stream` |
| 技能 | `/skills` | `/api/skills` |
| 记忆 | `/memory` | `/api/memory` |
| 知识库 | `/kb` | `/api/kb` |
| 调度 | `/schedule` | `/api/schedules` |
| 插件 | `/plugins` | `/api/plugins` |
| 设置 | `/settings` | `/api/settings` |

## Chat modes

- **Auto / Goal** in the input bar applies to the **current message only**; after send, mode resets to Auto.
- **Goal (Desktop)** is **turn-scoped**: one Goal per message/run within a session; cleared when the stream completes (unlike TUI/CLI session-level `/goal`).
- **Custom models**: manage in Settings (`custom_models`); pick from the list or enter a model ID inline in chat.

## Environment

```env
DESKTOP_ENABLED=true
DESKTOP_API_HOST=127.0.0.1
DESKTOP_API_PORT=8770
```

## CLI (terminal)

Terminal chat and setup scripts live under [`cli/`](cli/):

- `cli/setup.bat` — Windows environment setup
- `cli/chat.bat` — launch TUI chat
- `cli/install-daemon.bat` — schedule daemon as Windows service
