#!/usr/bin/env bash
# Pull the local models SatQuery uses. Phi-3 is the reasoning model; moondream is a small
# vision-language model (~1.7 GB) used only for image captions and unloaded right after use.
set -euo pipefail
LLM=${SATQUERY_LLM_MODEL:-phi3}
VISION=${SATQUERY_VISION_MODEL:-moondream}
command -v ollama >/dev/null || { echo "Ollama is not installed: https://ollama.com/download"; exit 1; }
ollama pull "$LLM"
ollama pull "$VISION"
ollama list
