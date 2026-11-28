#!/usr/bin/env bash
# One-time setup: Python venv + backend deps + frontend deps.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3}
$PY -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10+ required (3.11 or 3.12 recommended)"'

echo "==> Backend"
$PY -m venv backend/.venv
source backend/.venv/bin/activate
pip install --upgrade pip
pip install -r backend/requirements.txt
[ -f backend/.env ] || cp backend/.env.example backend/.env

echo "==> Frontend"
(cd frontend && npm install)
[ -f frontend/.env.local ] || cp frontend/.env.example frontend/.env.local

cat <<MSG

Setup complete. Next:
  1. ./scripts/pull_models.sh        # Ollama models (phi3 + moondream)
  2. python scripts/download_models.py   # optional: pre-download CLIP (~600 MB)
  3. ./scripts/run_backend.sh        # terminal 1
  4. ./scripts/run_frontend.sh       # terminal 2  -> http://localhost:3000
MSG
