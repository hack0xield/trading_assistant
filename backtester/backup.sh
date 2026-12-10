#!/usr/bin/env bash
# ./backup.sh <target>: takes one backup now, prints the snapshot ID and the repository size, and
# exits with the job's exit code (B1-run-store AC-44, AC-52, D-8).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"
[[ -n $BACKUP_DIR ]] || die "BACKUP_DIR is not set in deploy/targets/$TARGET.env"

code=0
dc run --rm --no-deps backup python -m backtester.entrypoints.backup --once || code=$?
exit "$code"
