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
