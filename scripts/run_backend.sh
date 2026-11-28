#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../backend"
[ -d .venv ] && source .venv/bin/activate
# Keep only one Ollama model in RAM at a time (important on 8 GB machines).
export OLLAMA_MAX_LOADED_MODELS=${OLLAMA_MAX_LOADED_MODELS:-1}
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 "$@"
