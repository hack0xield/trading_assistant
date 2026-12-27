#!/usr/bin/env bash
# ./asst.sh <target> <asst arguments…>: runs `asst` in the target's running `assistant` service,
# against its store, and exits with asst's exit code (A0-skeleton AC-30, AC-32). The arguments are
# passed on as they are, never through a shell. ASST_TIMEZONE carries this machine's time zone,
# in which `asst` shows times (A0-account-source AC-12); ASST_TARGET carries the target, which
# `asst eval` names in its report (A1-evals AC-22).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
shift

running=$(dc ps -q --status running assistant) || die "cannot reach Docker on $TARGET"
[[ -n $running ]] || die "the assistant service is not running on $TARGET"

ZONE_NAME='^[A-Za-z]+(/[A-Za-z0-9_+-]+)*$'

# machine_zone: the IANA name of this machine's time zone, or nothing. `TZ` wins when it is a
# zone name, with or without a leading `:`; otherwise the target of /etc/localtime
# (ASST_LOCALTIME is a test seam).
machine_zone() {
    local zone=${TZ:-}
    zone=${zone#:}
    if [[ $zone =~ $ZONE_NAME ]]; then
        echo "$zone"
        return
    fi
    local path
    path=$(readlink -f "${ASST_LOCALTIME:-/etc/localtime}" 2>/dev/null) || return 0
    [[ $path == */zoneinfo/* ]] || return 0
    path=${path#*/zoneinfo/}
    [[ $path =~ $ZONE_NAME ]] && echo "$path"
    return 0
}

zone=$(machine_zone)

# Without a terminal on both ends `exec` must not ask for one.
tty=()
[[ -t 0 && -t 1 ]] || tty=(-T)
code=0
dc exec ${tty[@]+"${tty[@]}"} -e "ASST_TIMEZONE=$zone" -e "ASST_TARGET=$TARGET" assistant asst "$@" || code=$?
exit "$code"
