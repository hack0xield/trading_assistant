#!/usr/bin/env bash
# Check-only: changes no files and needs no MT5.
# ./check.sh runs the fast tier; ./check.sh --full adds the tests marked slow.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export LC_ALL=C  # the host locale prints decimal commas

FAST_BUDGET=30
FULL_BUDGET=300

tier=fast
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --full ) ]]; then
    echo "usage: ./check.sh [--full]" >&2
    exit 2
fi
if [[ ${1:-} == --full ]]; then
    tier=full
fi
budget=$FAST_BUDGET
if [[ $tier == full ]]; then
    budget=$FULL_BUDGET
fi

DURATIONS=$(mktemp)
trap 'rm -f "$DURATIONS"' EXIT
script_start=$EPOCHREALTIME

elapsed() {
    awk -v a="$1" -v b="$EPOCHREALTIME" 'BEGIN { printf "%.1f", b - a }'
}

# Runs one check; stops the script at the first failure. The output stays in $output.
check() {
    local name=$1 start=$EPOCHREALTIME rc=0
    shift
    output=$(uv run --locked "$@" 2>&1) || rc=$?
    if [[ $name == pytest-slow && $rc -eq 5 ]]; then
        rc=0 # no slow test selected
    fi
    if ((rc != 0)); then
        echo "$output"
        echo "FAIL $name"
        exit 1
    fi
    echo "ok   $name $(elapsed "$start") s"
}

# Appends the test phases of a pytest run to $DURATIONS.
collect_durations() {
    grep -E '^[0-9.]+s +(setup|call|teardown) ' <<<"$output" >>"$DURATIONS" || true
}

check ruff-check ruff check .
check ruff-format ruff format --check .
check lint-imports lint-imports --no-cache
check pytest pytest -q -m "not slow and not mt5" --durations=0
collect_durations
awk '{
    d = $1; sub(/s$/, "", d)
    id = $0; sub(/^[^ ]+ +[^ ]+ +/, "", id)
    if (d + 0 > 0.2) printf "WARN unmarked slow: %s %s %.1f s\n", id, $2, d
}' "$DURATIONS"

# The web UI's checks: biome, tsc, vitest, the schema freshness check (B1-minimal-chart 7.5).
if [[ ! -d web/node_modules ]]; then
    echo "run npm ci in web/"
    echo "FAIL web"
    exit 1
fi
web_start=$EPOCHREALTIME
if output=$(cd web && npm run --silent check 2>&1); then
    echo "ok   web $(elapsed "$web_start") s"
else
    echo "$output"
    echo "FAIL web"
    exit 1
fi

if [[ $tier == full ]]; then
    check pytest-slow pytest -q -m "slow and not mt5" --durations=0
    collect_durations
fi

total=$(elapsed "$script_start")
if awk -v t="$total" -v b="$budget" 'BEGIN { exit !(t > b) }'; then
    echo "WARN budget: $tier took $total s, budget $budget s"
    sort -rn "$DURATIONS" | sed -n 1,10p # not head: it would end the pipe early (SIGPIPE)
fi
echo "check.sh $tier: $total s (budget $budget s)"
