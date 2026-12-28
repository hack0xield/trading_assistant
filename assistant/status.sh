#!/usr/bin/env bash
# ./status.sh <target>: the image tag, state and health of each long-running service, the health
# endpoint's body, the last calendar fetch and account poll, start times in the caller's time zone,
# disk use and the last backup (A0-skeleton AC-23, AC-42, AC-43; A0-calendar AC-20; A2-accounts
# AC-27). Exits 0 only when every long-running service is running and healthy (AC-24).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"

SERVICES=(assistant)
[[ -n $BACKUP_DIR ]] && SERVICES+=(backup)
INSPECT='{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.State.StartedAt}} {{.Image}}'
# Prints the body even on a 503; exits 1 unless the status is 200.
HEALTH_PY='import sys, http.client as h; c = h.HTTPConnection("127.0.0.1", 8000, timeout=12); c.request("GET", "/api/health"); r = c.getresponse(); print(r.read().decode()); sys.exit(r.status != 200)'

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

declare -A line=() image=()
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
    read -r state health started img <<<"$info"
    t=$(local_time "$started" 2>/dev/null) && started=$t
    line[$svc]="$svc $state $health started $started"
    image[$svc]=$img
    [[ $state == running && $health == healthy ]] || ok=0
done

app_tag=none
[[ -n ${image[assistant]:-} ]] && { app_tag=$(tags "${image[assistant]}") || app_tag=unknown; }
echo "images: app $app_tag"
for svc in "${SERVICES[@]}"; do
    echo "${line[$svc]}"
done

body=
if [[ ${line[assistant]} == "assistant running "* ]]; then
    body=$(dc exec -T assistant python -c "$HEALTH_PY") || true
fi
echo "health: ${body:-unavailable}"

# The last calendar fetch, from the health body; it never changes the exit code (AC-21).
if [[ $body =~ \"calendar_fetched\":\"([0-9T:.Z+-]+)\" ]]; then
    when=${BASH_REMATCH[1]}
    echo "calendar: last fetch $(local_time "$when")"
    age=$(($(date +%s) - $(date -d "$when" +%s)))
    if ((age > 26 * 3600)); then
        echo "WARNING calendar last fetch is $((age / 3600)) h old"
    fi
elif [[ $body == *'"calendar_fetched":null'* ]]; then
    echo "calendar: none"
    echo "WARNING calendar no fetch yet"
else
    echo "calendar: unknown"
    echo "WARNING calendar last fetch unknown"
fi

# The last account poll, from the health body; it never changes the exit code (A2-accounts AC-37).
if [[ $body =~ \"accounts_polled\":(null|\"([0-9T:.Z+-]+)\") ]]; then
    when=${BASH_REMATCH[2]}
    if [[ -n $when ]]; then
        echo "accounts: last poll $(local_time "$when")"
    else
        echo "accounts: none"
    fi
    if [[ $body =~ \"accounts_poll_error\":\"([a-z_]+)\" ]]; then
        echo "WARNING accounts ${BASH_REMATCH[1]}"
    elif [[ -z $when ]]; then
        echo "WARNING accounts no poll yet"
    fi
else
    echo "accounts: unknown"
    echo "WARNING accounts last poll unknown"
fi

volumes=$(d system df -v |
    awk '/^Local Volumes space usage:/ { v = 1; next }
         /space usage:|^Build cache/ { v = 0 }
         v && $1 ~ /^assistant_/ { print "disk: volume " $1 " " $NF }') || volumes=
[[ -n $volumes ]] && echo "$volumes"
root=$(d run --rm --pull never --network none -v /:/host:ro assistant-app:current df -h /host |
    awk 'NR == 2 { print "disk: / size " $2 " used " $3 " (" $5 ") avail " $4 }') || root=
echo "${root:-disk: / unavailable}"
if [[ $root =~ \(([0-9]+)%\) ]] && ((BASH_REMATCH[1] > 85)); then
    echo "WARNING disk / ${BASH_REMATCH[1]} % used"
fi

# The last backup and its age (AC-42, AC-43).
if [[ -n $BACKUP_DIR ]]; then
    status_out=
    if [[ ${line[backup]} == "backup running"* ]]; then
        status_out=$(dc exec -T backup python -m assistant.entrypoints.backup --status) || status_out=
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
