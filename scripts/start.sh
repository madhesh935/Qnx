#!/usr/bin/env bash
# Start the desktop app (Electron starts and stops the Python backend itself).
#   scripts/start.sh            -> desktop app
#   scripts/start.sh backend    -> backend only on :8765 (browser dev: cd frontend && npm run dev)
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "${1:-}" = "backend" ]; then
  cd backend && exec .venv/bin/python -m app.main
fi
cd frontend
[ -d node_modules ] || npm install
npm run build
npm run build:electron
# Inside containers / as root Electron needs --no-sandbox: POCKETLINK_NO_SANDBOX=1 scripts/start.sh
exec npx electron .
