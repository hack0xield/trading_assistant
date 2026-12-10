#!/usr/bin/env bash
# ./bt.sh <target> <bt arguments…>: runs `bt` in the target's `app` service with BT_TIMEZONE set to
# this machine's time zone, and exits with bt's exit code (B1-walking-skeleton AC-43, AC-44).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
shift

ZONE_NAME='^[A-Za-z]+(/[A-Za-z0-9_+-]+)*$'

# machine_zone: the IANA name of this machine's time zone, or nothing. `TZ` wins when it is a
# zone name; otherwise the target of /etc/localtime (BT_LOCALTIME is a test seam).
machine_zone() {
    if [[ ${TZ:-} =~ $ZONE_NAME ]]; then
        echo "$TZ"
        return
    fi
    local path
    path=$(readlink -f "${BT_LOCALTIME:-/etc/localtime}" 2>/dev/null) || return 0
    [[ $path == */zoneinfo/* ]] || return 0
    path=${path#*/zoneinfo/}
    [[ $path =~ $ZONE_NAME ]] && echo "$path"
    return 0
}

zone=$(machine_zone)
env_args=()
if [[ -n $zone ]]; then
    env_args=(-e "BT_TIMEZONE=$zone")
else
    echo "local time zone unknown, showing UTC" >&2
fi

code=0
dc run --rm ${env_args[@]+"${env_args[@]}"} app bt "$@" || code=$?
if [[ $code -eq 137 ]]; then
    echo "bt was killed (exit 137): out of memory?" >&2
fi
exit "$code"
