#!/usr/bin/env bash
# ./logs.sh <target> [service] [--since <duration>]: the last 200 log lines of one service or of
# all, then follows new lines (B0-deploy-skeleton AC-15).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

usage="usage: $(basename "$0") <target> [service] [--since <duration>]"
load_target "${1:-}"
shift

since=() services=()
while (($#)); do
    case $1 in
    --since)
        [[ -n ${2:-} ]] || die "$usage"
        since=(--since "$2")
        shift 2
        ;;
    -*) die "$usage" ;;
    *)
        services+=("$1")
        shift
        ;;
    esac
done

dc logs -f --tail 200 "${since[@]}" "${services[@]}"
