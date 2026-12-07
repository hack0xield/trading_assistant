#!/usr/bin/env bash
# ./stop.sh <target>: stops every container of the project, `compose run` ones included, and
# removes no container or volume (B0-deploy-skeleton AC-16, deploy-ops 5.2).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"

dc stop
# `compose stop` leaves one-off `compose run` containers running.
out=$(run docker --context "$DOCKER_CONTEXT" ps -q --filter label=com.docker.compose.project=backtester)
if [[ -n $out ]]; then
    mapfile -t ids <<<"$out"
    run docker --context "$DOCKER_CONTEXT" stop "${ids[@]}"
fi
