#!/usr/bin/env bash
# Check-only: changes no tracked file and needs no network. The fast tier needs no Docker either.
# ./check.sh runs the fast tier; ./check.sh --full adds the tests marked slow, which run Caddy on
# the local Docker daemon (they are skipped without `docker`).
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
    output=$("$@" 2>&1) || rc=$?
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

check ruff-check uv run --locked ruff check .
check ruff-format uv run --locked ruff format --check .
check pytest uv run --locked pytest -q -m "not slow" --durations=0
collect_durations
awk '{
    d = $1; sub(/s$/, "", d)
    id = $0; sub(/^[^ ]+ +[^ ]+ +/, "", id)
    if (d + 0 > 0.2) printf "WARN unmarked slow: %s %s %.1f s\n", id, $2, d
}' "$DURATIONS"

if [[ $tier == full ]]; then
    check pytest-slow uv run --locked pytest -q -m slow --durations=0
    collect_durations
fi

total=$(elapsed "$script_start")
if awk -v t="$total" -v b="$budget" 'BEGIN { exit !(t > b) }'; then
    echo "WARN budget: $tier took $total s, budget $budget s"
    sort -rn "$DURATIONS" | sed -n 1,10p # not head: it would end the pipe early (SIGPIPE)
fi
echo "check.sh $tier: $total s (budget $budget s)"
