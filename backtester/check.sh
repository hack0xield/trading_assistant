#!/usr/bin/env bash
# Check-only: changes no files and needs no MT5.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

check() {
    local name=$1 output
    shift
    if output=$(uv run --locked "$@" 2>&1); then
        echo "ok   $name"
    else
        echo "$output"
        echo "FAIL $name"
        exit 1
    fi
}

check ruff-check ruff check .
check ruff-format ruff format --check .
check lint-imports lint-imports --no-cache
check pytest pytest -q

# The web UI's checks: biome, tsc, vitest, the schema freshness check (B1-minimal-chart 7.5).
if [[ ! -d web/node_modules ]]; then
    echo "run npm ci in web/"
    echo "FAIL web"
    exit 1
fi
if output=$(cd web && npm run --silent check 2>&1); then
    echo "ok   web"
else
    echo "$output"
    echo "FAIL web"
    exit 1
fi
