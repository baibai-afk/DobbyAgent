#!/usr/bin/env bash
# Orion Agent — non-interactive setup for Linux/macOS and CI
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

EXTRAS="${SETUP_EXTRAS:-web,dashboard}"
PYTHON="${PYTHON:-python3}"

echo "========================================"
echo "  Orion Agent - Environment Setup"
echo "  Project: $ROOT"
echo "  Extras: [$EXTRAS]"
echo "========================================"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "[ERROR] Python not found: $PYTHON"
  exit 1
fi

"$PYTHON" -c "import sys; assert sys.version_info[:2] >= (3, 11)"

echo "[1/4] Virtual environment (.venv)..."
if [[ ! -x ".venv/bin/python" ]]; then
  "$PYTHON" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "[2/4] Installing dependencies..."
python -m pip install -U pip wheel setuptools
python -m pip install -e ".[$EXTRAS]"

echo "[3/4] Configuration (.env)..."
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "      Created .env from .env.example"
fi
WORKSPACE="$ROOT"
if grep -q '^WORKSPACE_ROOT=' .env; then
  sed -i.bak "s|^WORKSPACE_ROOT=.*|WORKSPACE_ROOT=$WORKSPACE|" .env && rm -f .env.bak
else
  echo "WORKSPACE_ROOT=$WORKSPACE" >> .env
fi
export CI="${CI:-true}"
python "$ROOT/scripts/configure_env.py" --non-interactive

echo "[4/4] Workspace directories..."
mkdir -p .agent/skills .agent/schedules

echo "Setup complete."
