#!/usr/bin/env bash
# One-time setup (Linux/macOS): Python venv + backend deps + frontend deps.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
"$PY" -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip >/dev/null
backend/.venv/bin/pip install -r backend/requirements.txt
(cd frontend && npm install)
echo "Setup complete. Start with: scripts/start.sh"
