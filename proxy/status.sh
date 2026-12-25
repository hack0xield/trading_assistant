#!/usr/bin/env bash
# ./status.sh <target>: the image tag, the proxy's state and health, its start time in the caller's
# time zone, the public mode and disk use (A0-skeleton AC-23, AC-50, AC-51). Healthy means a
# certificate on disk for each host set. Exits 0 only when the proxy is running and healthy (AC-24).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"

INSPECT='{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.State.StartedAt}} {{.Image}}'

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

ok=1 line="proxy missing" image=
cid=$(dc ps -a -q proxy) || cid=
cid=${cid%%$'\n'*}
info=
[[ -n $cid ]] && { info=$(d inspect --format "$INSPECT" "$cid") || info=; }
if [[ -z $info ]]; then
    ok=0
else
    read -r state health started image <<<"$info"
    t=$(local_time "$started" 2>/dev/null) && started=$t
    line="proxy $state $health started $started"
    [[ $state == running && $health == healthy ]] || ok=0
fi

tag=none
[[ -n $image ]] && { tag=$(tags "$image") || tag=unknown; }
echo "images: proxy $tag"
echo "$line"

# The public address's mode: the running container's, else the target file's (AC-50).
if [[ -n $PUBLIC_HOST ]]; then
    mode=$PUBLIC_ACCESS
    if [[ -n $info ]]; then
        env_lines=$(d inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$cid") || env_lines=
        while IFS= read -r env_line; do
            [[ $env_line == PUBLIC_ACCESS=* ]] && mode=${env_line#PUBLIC_ACCESS=}
        done <<<"$env_lines"
    fi
    [[ $mode == open ]] || mode=read-only
    echo "public: $mode"
fi

volumes=$(d system df -v |
    awk '/^Local Volumes space usage:/ { v = 1; next }
         /space usage:|^Build cache/ { v = 0 }
         v && $1 ~ /^proxy_/ { print "disk: volume " $1 " " $NF }') || volumes=
[[ -n $volumes ]] && echo "$volumes"
# -P: busybox's df, in this image, otherwise wraps the line of a long device name.
root=$(d run --rm --pull never --network none -v /:/host:ro proxy-caddy:current df -P -h /host |
    awk 'NR == 2 { print "disk: / size " $2 " used " $3 " (" $5 ") avail " $4 }') || root=
echo "${root:-disk: / unavailable}"
if [[ $root =~ \(([0-9]+)%\) ]] && ((BASH_REMATCH[1] > 85)); then
    echo "WARNING disk / ${BASH_REMATCH[1]} % used"
fi

((ok)) && exit 0
exit 1
