#!/usr/bin/env bash
# Run all project checks. Used locally (pre-push hook / manual) and in CI.
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v uv >/dev/null 2>&1 && [ -f uv.lock ]; then
  RUN=(uv run --frozen)
else
  RUN=()
fi

"${RUN[@]}" ruff check custom_components tests scripts
"${RUN[@]}" ruff format --check custom_components tests scripts
"${RUN[@]}" mypy
"${RUN[@]}" codespell
"${RUN[@]}" pytest -q
