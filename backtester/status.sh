#!/usr/bin/env bash
# ./status.sh <target>: image tags, state and health of each long-running service, the health
# endpoint's body, start times in the caller's time zone (B1-walking-skeleton AC-45) and disk use.
# Exits 0 only when every long-running service is running and healthy (B0-deploy-skeleton AC-13,
# AC-14).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"

SERVICES=(mt5 api refdata worker live)
[[ -n $BACKUP_DIR ]] && SERVICES+=(backup)
[[ -n $PUBLIC_HOST ]] && SERVICES+=(proxy)
INSPECT='{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.State.StartedAt}} {{.Image}}'
# The runs the `live` service has `running` (B3-live-runner AC-50).
COUNT_PY='from backtester.adapters.storage.live_runs import SqliteLiveRuns as S; from backtester.entrypoints.run_exec import db_path; print(sum(r.status == "running" for r in S(db_path()).active()))'
# Prints the body even on a 503; exits 1 unless the status is 200.
HEALTH_PY='import sys, http.client as h; c = h.HTTPConnection("127.0.0.1", 8000, timeout=12); c.request("GET", "/api/v1/health"); r = c.getresponse(); print(r.read().decode()); sys.exit(r.status != 200)'

d() { run docker --context "$DOCKER_CONTEXT" "$@"; }

# tags <image-id>: the image's tags without the repository and without `current`, comma-separated.
tags() {
    local out tag list=()
    out=$(d image inspect --format '{{join .RepoTags " "}}' "$1") || return 1
    for tag in $out; do
        [[ ${tag##*:} == current ]] || list+=("${tag##*:}")
    done
    local IFS=,
    echo "${list[*]:-none}"
}

declare -A line=() image=() cid_of=()
ok=1
for svc in "${SERVICES[@]}"; do
    cid=$(dc ps -a -q "$svc") || cid=
    cid=${cid%%$'\n'*}
    info=
    [[ -n $cid ]] && { info=$(d inspect --format "$INSPECT" "$cid") || info=; }
    if [[ -z $info ]]; then
        line[$svc]="$svc missing"
        ok=0
        continue
    fi
    cid_of[$svc]=$cid
    read -r state health started img <<<"$info"
    t=$(local_time "$started" 2>/dev/null) && started=$t
    line[$svc]="$svc $state $health started $started"
    image[$svc]=$img
    [[ $state == running && $health == healthy ]] || ok=0
done

app_tag=none mt5_tag=none
[[ -n ${image[api]:-} ]] && { app_tag=$(tags "${image[api]}") || app_tag=unknown; }
[[ -n ${image[mt5]:-} ]] && { mt5_tag=$(tags "${image[mt5]}") || mt5_tag=unknown; }
echo "images: app $app_tag mt5 $mt5_tag"
for svc in "${SERVICES[@]}"; do
    echo "${line[$svc]}"
done

body=
if [[ ${line[api]} == "api running "* ]]; then
    body=$(dc exec -T api python -c "$HEALTH_PY") || true
fi
echo "health: ${body:-unavailable}"

# The number of running live and signal runs (B3-live-runner AC-50).
runs=
if [[ ${line[live]} == "live running "* ]]; then
    runs=$(dc exec -T live python -c "$COUNT_PY") || runs=
fi
[[ $runs =~ ^[0-9]+$ ]] || runs=unavailable
echo "live runs: $runs running"

# The public proxy's mode: the running container's, else the target file's (B6-open-access AC-6).
if [[ -n $PUBLIC_HOST ]]; then
    mode=
    if [[ -n ${cid_of[proxy]:-} ]]; then
        env_lines=$(d inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "${cid_of[proxy]}") || env_lines=
        while IFS= read -r env_line; do
            [[ $env_line == PUBLIC_ACCESS=* ]] && mode=${env_line#PUBLIC_ACCESS=}
        done <<<"$env_lines"
    else
        mode=$PUBLIC_ACCESS
    fi
    [[ $mode == open ]] || mode=read-only
    echo "public: $mode"
fi

volumes=$(d system df -v |
    awk '/^Local Volumes space usage:/ { v = 1; next }
         /space usage:|^Build cache/ { v = 0 }
         v && $1 ~ /^backtester_/ { print "disk: volume " $1 " " $NF }') || volumes=
[[ -n $volumes ]] && echo "$volumes"
root=$(d run --rm --pull never --network none -v /:/host:ro backtester-app:current df -h /host |
    awk 'NR == 2 { print "disk: / size " $2 " used " $3 " (" $5 ") avail " $4 }') || root=
echo "${root:-disk: / unavailable}"
if [[ $root =~ \(([0-9]+)%\) ]] && ((BASH_REMATCH[1] > 85)); then
    echo "WARNING disk / ${BASH_REMATCH[1]} % used"
fi

# The last backup and its age (B1-run-store AC-48, AC-49).
if [[ -n $BACKUP_DIR ]]; then
    status_out=
    if [[ ${line[backup]:-} == "backup running"* ]]; then
        status_out=$(dc exec -T backup python -m backtester.entrypoints.backup --status) || status_out=
    fi
    if [[ $status_out == none ]]; then
        echo "backup: none"
        echo "WARNING backup none taken yet"
    elif [[ $status_out =~ ^last\ ([0-9T:.Z+-]+)\ ([0-9a-f]+)\ ([0-9]+)$ ]]; then
        when=${BASH_REMATCH[1]} snap=${BASH_REMATCH[2]} bytes=${BASH_REMATCH[3]}
        echo "backup: last $(local_time "$when"), snapshot $snap, repository $(LC_ALL=C numfmt --to=iec "$bytes")"
        age=$(($(date +%s) - $(date -d "$when" +%s)))
        if ((age > 26 * 3600)); then
            echo "WARNING backup last snapshot is $((age / 3600)) h old"
        fi
    else
        echo "backup: unreadable"
        echo "WARNING backup status unreadable"
    fi
fi

((ok)) && exit 0
exit 1
