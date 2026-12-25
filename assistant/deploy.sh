#!/usr/bin/env bash
# ./deploy.sh <target>: builds the image on the target's Docker daemon when it is missing, starts
# the services, waits until they are healthy, prunes old images and prints the status
# (A0-skeleton AC-12–AC-20, AC-36).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"
if [[ -n $BACKUP_DIR && $BACKUP_PASSWORD_SET != 1 ]]; then
    die "RESTIC_PASSWORD is empty in deploy/targets/$TARGET.env (BACKUP_DIR is set)"
fi
unset APP_TAG # set only for `build`, so `up` never changes an unchanged service

d() { run docker --context "$DOCKER_CONTEXT" "$@"; }
# quiet <cmd…>: like `run`, with the command's own output and errors dropped.
quiet() {
    echo "+ $*" >&2
    "$@" >/dev/null 2>&1
}

# Git and the tag (AC-15–AC-17).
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
# The backup folder must lie outside every Docker volume (AC-36).
if [[ -n $BACKUP_DIR ]]; then
    root=$(run docker --context "$DOCKER_CONTEXT" info --format '{{.DockerRootDir}}') || root=
    [[ $root == /* ]] || die "cannot read the Docker root folder of $TARGET"
    root=${root%/}
    dir=${BACKUP_DIR%/}
    if [[ $dir == "$root" || $dir == "$root"/* ]]; then
        die "BACKUP_DIR $BACKUP_DIR is inside the Docker root folder $root; use a folder outside the volumes"
    fi
    # The folder is chowned and chmodded as root below, so `/` or a parent of the root must stop here.
    if [[ $root == "$dir"/* ]]; then
        die "BACKUP_DIR $BACKUP_DIR holds the Docker root folder $root; use a folder of its own"
    fi
fi
# Compose reads the target file here, so a missing or empty variable stops the deploy before
# the `current` tag moves (AC-13).
dc ps -a -q >/dev/null

# The image: reuse a clean tag that exists on the target, else build it.
if [[ $tag != *-dirty ]] && quiet docker --context "$DOCKER_CONTEXT" image inspect --format '{{.Id}}' "assistant-app:$tag"; then
    d tag "assistant-app:$tag" assistant-app:current
else
    echo "building assistant-app:$tag"
    APP_TAG=$tag dc build assistant
fi

# The backup repository's folder, owned by the `backup` service's uid (D-4).
if [[ -n $BACKUP_DIR ]]; then
    d run --rm --pull never --network none --user 0 -v "$BACKUP_DIR:/backup" --entrypoint sh \
        assistant-app:current -c 'chown 10001:10001 /backup && chmod 700 /backup'
fi

# The network shared with the proxy and `backtester`; compose declares it external, so it is
# created here and never removed or changed (AC-20, D-5).
if ! quiet docker --context "$DOCKER_CONTEXT" network inspect trading; then
    d network create trading
fi

# not_healthy: what a deploy whose services are not healthy within WAIT_TIMEOUT prints, then exit 1
# (AC-19).
not_healthy() {
    local service cid health
    echo "services not healthy within $WAIT_TIMEOUT s; containers left running"
    dc ps -a
    for service in assistant ${BACKUP_DIR:+backup}; do
        cid=$(dc ps -a -q "$service") || cid=
        cid=${cid%%$'\n'*}
        health=
        if [[ -n $cid ]]; then
            health=$(d inspect --format \
                '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
                "$cid") || health=
        fi
        [[ ${health%% *} == healthy ]] || dc logs --no-color --tail 100 "$service"
    done
    exit 1
}

# Start and wait (AC-12, AC-19).
dc up -d --remove-orphans --wait --wait-timeout "$WAIT_TIMEOUT" || not_healthy

# `backup` of a target whose BACKUP_DIR was emptied: `up --remove-orphans` leaves it running on an
# old image. Its repository stays.
if [[ -z $BACKUP_DIR ]]; then
    dc rm -s -f backup >/dev/null
fi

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
        d image rm "assistant-app:$old" >/dev/null
    fi
done < <(d image ls --no-trunc --format '{{.Tag}} {{.ID}}' assistant-app)
# Untagged leftovers of this project's rebuilds, such as an old `-dirty` image, by the label
# compose.yaml gives the build.
d image prune -f --filter label=assistant.image >/dev/null
# Build cache over 10 GB, least recently used first, as backtester's deploy does. Needs Docker 28
# or newer.
d builder prune -f --max-used-space 10g >/dev/null

exec ./status.sh "$TARGET"
