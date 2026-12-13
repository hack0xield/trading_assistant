#!/usr/bin/env bash
# Check-only: changes no tracked files and needs no MT5. The full tier's e2e stage writes only
# git-ignored output: web/dist, web/test-results and web/e2e/screenshots.
# ./check.sh runs the fast tier; ./check.sh --full adds the tests marked slow, then builds the web
# UI and runs the whole browser (e2e) suite once, so a change to a shared part can't break
# another page's e2e test unseen.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export LC_ALL=C  # the host locale prints decimal commas

FAST_BUDGET=50
FULL_BUDGET=500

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
WEB_OUT=$(mktemp)
WEB_STATUS=$(mktemp)
web_pid=
cleanup() {
    if [[ -n $web_pid ]]; then
        kill -- -"$web_pid" 2>/dev/null || true # its process group: npm, tsc, vitest workers
        wait "$web_pid" 2>/dev/null || true
    fi
    rm -f "$DURATIONS" "$WEB_OUT" "$WEB_STATUS"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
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

# The web UI's checks (biome, tsc, vitest, the schema freshness check, B1-minimal-chart 7.5) run in
# the background beside the Python checks, which use one core; they are reported after pytest.
# A failed earlier check stops them unreported. `set -m` gives them their own process group.
if [[ -d web/node_modules ]]; then
    set -m
    (
        start=$EPOCHREALTIME rc=0
        (cd web && npm run --silent check) >"$WEB_OUT" 2>&1 || rc=$?
        echo "$rc $(elapsed "$start")" >"$WEB_STATUS"
    ) &
    web_pid=$!
    set +m
fi

check ruff-check uv run --locked ruff check .
check ruff-format uv run --locked ruff format --check .
check lint-imports uv run --locked lint-imports --no-cache
check pytest uv run --locked pytest -q -m "not slow and not mt5" --durations=0
collect_durations
awk '{
    d = $1; sub(/s$/, "", d)
    id = $0; sub(/^[^ ]+ +[^ ]+ +/, "", id)
    if (d + 0 > 0.2) printf "WARN unmarked slow: %s %s %.1f s\n", id, $2, d
}' "$DURATIONS"

if [[ -z $web_pid ]]; then
    echo "run npm ci in web/"
    echo "FAIL web"
    exit 1
fi
wait "$web_pid" || true
web_pid=
read -r web_rc web_seconds <"$WEB_STATUS"
if ((web_rc != 0)); then
    cat "$WEB_OUT"
    echo "FAIL web"
    exit 1
fi
echo "ok   web $web_seconds s"

if [[ $tier == full ]]; then
    check pytest-slow uv run --locked pytest -q -m "slow and not mt5" --durations=0
    collect_durations
    # One after the other, not beside pytest-slow: its real timeouts and the e2e tests' timing
    # (a 500 ms double click) would share the CPU. The line reporter prints only failures.
    check e2e bash -c 'cd web && npm run --silent build && npm run --silent e2e -- --reporter=line'
fi

total=$(elapsed "$script_start")
if awk -v t="$total" -v b="$budget" 'BEGIN { exit !(t > b) }'; then
    echo "WARN budget: $tier took $total s, budget $budget s"
    sort -rn "$DURATIONS" | sed -n 1,10p # not head: it would end the pipe early (SIGPIPE)
fi
echo "check.sh $tier: $total s (budget $budget s)"
