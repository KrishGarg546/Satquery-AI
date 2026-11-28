#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../frontend"
if [ "${1:-}" = "prod" ]; then npm run build && exec npm run start; else exec npm run dev; fi
