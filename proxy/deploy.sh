#!/usr/bin/env bash
# ./deploy.sh <target>: builds the image on the target's Docker daemon when it is missing, starts
# the proxy, waits until it is healthy, prunes old images and prints the status
# (A0-skeleton AC-44, AC-48, AC-51, AC-52).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"
if [[ -z $PUBLIC_HOST && -z $CHAT_HOST ]]; then
    die "no host to serve: set PUBLIC_HOST or CHAT_HOST in deploy/targets/$TARGET.env"
fi
unset APP_TAG # set only for `build`, so `up` never changes an unchanged service

d() { run docker --context "$DOCKER_CONTEXT" "$@"; }
# quiet <cmd…>: like `run`, with the command's own output and errors dropped.
quiet() {
    echo "+ $*" >&2
    "$@" >/dev/null 2>&1
}

# Git and the tag (AC-15, AC-17).
changes=$(git status --porcelain)
if [[ $TARGET != local && -n $changes ]]; then
    die "working tree not clean"
fi
tag=$(git rev-parse --short HEAD)
if [[ -n $changes ]]; then
    tag+=-dirty
    echo "deploying uncommitted changes as $tag"
fi

# Docker (AC-13, AC-14).
if [[ $TARGET != local ]] && ! quiet docker context inspect "$DOCKER_CONTEXT"; then
    run docker context create "$DOCKER_CONTEXT" --docker "host=ssh://$SSH_TARGET"
fi
if ! run timeout 60 docker --context "$DOCKER_CONTEXT" info --format '{{.ServerVersion}}' >/dev/null; then
    die "cannot reach Docker on $TARGET"
fi
# Ports 80 and 443 must not be held by another project, such as `backtester`'s old proxy; its
# container is left running (AC-52).
for port in 80 443; do
    holders=$(d ps --filter "publish=$port" \
        --format '{{.Names}} {{.Label "com.docker.compose.project"}}') ||
        die "cannot list the containers of $TARGET"
    while read -r name project; do
        [[ -z $name || $project == proxy ]] ||
            die "port $port on $TARGET is taken by the container $name, left running (see README.md)"
    done <<<"$holders"
done
# Compose reads the target file here, so a broken one stops the deploy before the `current` tag
# moves (AC-13).
dc ps -a -q >/dev/null

# The image: reuse a clean tag that exists on the target, else build it.
if [[ $tag != *-dirty ]] && quiet docker --context "$DOCKER_CONTEXT" image inspect --format '{{.Id}}' "proxy-caddy:$tag"; then
    d tag "proxy-caddy:$tag" proxy-caddy:current
else
    echo "building proxy-caddy:$tag"
    APP_TAG=$tag dc build proxy
fi

# The network shared with `backtester` and `assistant`; compose declares it external, so it is
# created here and never removed or changed (AC-20, D-5).
if ! quiet docker --context "$DOCKER_CONTEXT" network inspect trading; then
    d network create trading
fi

# not_healthy: what a deploy whose proxy is not healthy within WAIT_TIMEOUT prints, then exit 1
# (AC-19).
not_healthy() {
    echo "services not healthy within $WAIT_TIMEOUT s; containers left running"
    dc ps -a
    dc logs --no-color --tail 100 proxy
    exit 1
}

# Start and wait (AC-12, AC-19).
dc up -d --remove-orphans --wait --wait-timeout "$WAIT_TIMEOUT" || not_healthy

# Prune: keep the 3 newest tags of the image, never one a container uses (AC-18).
used=" "
cids=$(d ps -a -q) || cids=
if [[ -n $cids ]]; then
    mapfile -t ids <<<"$cids"
    used+=$(d inspect --format '{{.Image}}' "${ids[@]}" | tr '\n' ' ') || true
fi
kept=0
while read -r old id; do
    [[ -z $old || $old == current || $old == '<none>' ]] && continue
    if ((kept < 3)); then
        kept=$((kept + 1))
    elif [[ $used != *" $id "* ]]; then
        d image rm "proxy-caddy:$old" >/dev/null
    fi
done < <(d image ls --no-trunc --format '{{.Tag}} {{.ID}}' proxy-caddy)
# Untagged leftovers of this project's rebuilds, by the label compose.yaml gives the build.
d image prune -f --filter label=proxy.image >/dev/null
# Build cache over 10 GB, least recently used first, as backtester's deploy does. Needs Docker 28
# or newer.
d builder prune -f --max-used-space 10g >/dev/null

exec ./status.sh "$TARGET"
