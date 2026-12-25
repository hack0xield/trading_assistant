#!/usr/bin/env bash
# ./backup.sh <target>: takes one backup now and prints the snapshot ID and the repository size
# (A0-skeleton AC-37); exits 1 when it fails (AC-38).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"
[[ -n $BACKUP_DIR ]] || die "BACKUP_DIR is not set in deploy/targets/$TARGET.env"

dc run --rm --no-deps backup python -m assistant.entrypoints.backup --once || exit 1
