#!/usr/bin/env bash
# ./restore.sh <target> <snapshot|latest> <dir>: restores a snapshot into an empty folder on the
# target's host and checks it (B1-run-store AC-45, AC-46, D-8).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 3 ]] || die "usage: $(basename "$0") <target> <snapshot|latest> <dir>"
snapshot=$2
dir=$3
[[ -n $BACKUP_DIR ]] || die "BACKUP_DIR is not set in deploy/targets/$TARGET.env"
[[ $snapshot =~ ^[A-Za-z0-9]+$ ]] || die "snapshot must be an ID or latest"
[[ $dir =~ ^/[^[:space:][:cntrl:]:,]*$ ]] ||
    die "dir must be an absolute path without space, colon, comma or control character"
[[ $dir == / ]] || dir=${dir%/}
case "$dir/" in */./* | */../* | *//*) die "dir must not contain . or .. or an empty part" ;; esac

refuse() {
    echo "restore needs an empty folder outside the volumes" >&2
    exit 2
}

# Nothing below creates anything: the host is read through a read-only mount (AC-46).
root=$(run docker --context "$DOCKER_CONTEXT" info --format '{{.DockerRootDir}}') || root=
[[ $root == /* ]] || die "cannot read the Docker root folder of $TARGET"
root=${root%/}
[[ $dir == "$root" || $dir == "$root"/* ]] && refuse

# Exit 3: the folder exists and is not empty (or is not a folder). Root, so a 0700 parent
# can't hide a full folder; an unlistable one fails the check rather than passing it.
check='d=/host$1; if [ -e "$d" ]; then [ -d "$d" ] || exit 3; c=$(ls -A "$d") || exit 4; [ -z "$c" ] || exit 3; fi'
code=0
run docker --context "$DOCKER_CONTEXT" run --rm --pull never --network none --user 0 -v /:/host:ro \
    --entrypoint sh backtester-app:current -c "$check" sh "$dir" || code=$?
((code == 3)) && refuse
((code == 0)) || die "cannot check $dir on $TARGET"

code=0
dc run --rm --no-deps --user 0 -v "$dir:/restore" backup \
    python -m backtester.entrypoints.backup --restore "$snapshot" /restore || code=$?
exit "$code"
