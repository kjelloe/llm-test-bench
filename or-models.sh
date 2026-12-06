#!/usr/bin/env bash
# OpenRouter catalog for --backend openrouter (no key needed):
#   ./or-models.sh [filter...]        models whose id contains a filter (e.g. moonshotai z-ai deepseek): context, $/M, reasoning, seed
#   ./or-models.sh --endpoints <id>   the hosts serving a model: provider, tag, quantization, tier, price, seed (choose --or-provider here)
set -euo pipefail
cd "$(dirname "$0")"
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" -m lib.openrouter_catalog "$@"
