#!/usr/bin/env bash
# Install the git hooks (fast checks on commit, full checks on push).
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v uv >/dev/null 2>&1 && [ -f uv.lock ]; then
  uv run --frozen pre-commit install --hook-type pre-commit --hook-type pre-push
else
  pre-commit install --hook-type pre-commit --hook-type pre-push
fi

echo "Hooks installed: commits run fast linters, pushes run mypy and the full test suite."
