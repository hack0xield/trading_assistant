#!/usr/bin/env bash
# ./deploy.sh <target>: builds the missing images on the target's Docker daemon, starts the
# long-running services, waits until they are healthy, prunes old images and prints the status
# (B0-deploy-skeleton AC-1–AC-12, plan 1.3).
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
[[ $# -eq 1 ]] || die "usage: $(basename "$0") <target>"
if [[ -n $BACKUP_DIR && $BACKUP_PASSWORD_SET != 1 ]]; then
    die "RESTIC_PASSWORD is empty in deploy/targets/$TARGET.env (BACKUP_DIR is set)"
fi
unset APP_TAG MT5_TAG # set only for `build`, so `up` never changes an unchanged service

d() { run docker --context "$DOCKER_CONTEXT" "$@"; }
# restarts: the name and restart count of each project container, to tell whether one restarted.
restarts() {
    local out ids
    out=$(dc ps -a -q) || return 0
    [[ -n $out ]] || return 0
    mapfile -t ids <<<"$out"
    d inspect --format '{{.Name}} {{.RestartCount}}' "${ids[@]}" || true
}
# restarted: prints the containers listed in `healthy_restarts` that have restarted since, and
# fails when there are none; one removed meanwhile, such as `backup` of a profile the target turns
# off, is no restart.
restarted() {
    local -A before=()
    local name count found=()
    while read -r name count; do
        [[ -n $name ]] && before[$name]=$count
    done <<<"$healthy_restarts"
    while read -r name count; do
        if [[ -n $name && -n ${before[$name]:-} ]] && ((count > before[$name])); then
            found+=("${name#/}")
        fi
    done < <(restarts)
    ((${#found[@]})) || return 1
    echo "${found[*]}"
}
# quiet <cmd…>: like `run`, with the command's own output and errors dropped.
quiet() {
    echo "+ $*" >&2
    "$@" >/dev/null 2>&1
}

# Git and tags (D-2, D-9).
if [[ $TARGET != local && -n $(git status --porcelain) ]]; then
    die "working tree not clean"
fi
app_tag=$(git rev-parse --short HEAD)
mt5_tag=$(git rev-parse --short HEAD:./mt5bridge)
if [[ $TARGET == local ]]; then
    if [[ -n $(git status --porcelain -- Dockerfile .dockerignore pyproject.toml uv.lock src brokers datasets web) ]]; then
        app_tag+=-dirty
        echo "deploying uncommitted changes as $app_tag"
    fi
    if [[ -n $(git status --porcelain -- mt5bridge) ]]; then
        mt5_tag+=-dirty
        echo "deploying uncommitted changes as $mt5_tag"
    fi
fi

# Docker (AC-5, AC-6).
if [[ $TARGET != local ]] && ! quiet docker context inspect "$DOCKER_CONTEXT"; then
    run docker context create "$DOCKER_CONTEXT" --docker "host=ssh://$SSH_TARGET"
fi
if ! run timeout 60 docker --context "$DOCKER_CONTEXT" info --format '{{.ServerVersion}}' >/dev/null; then
    die "cannot reach Docker on $TARGET"
fi
# The backup folder must lie outside every Docker volume (B1-run-store AC-41).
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
# any `current` tag moves (AC-4).
dc ps -a -q >/dev/null

# Images: reuse a clean tag that exists on the target, build the rest (plan 1.3).
build=()
for spec in "api backtester-app $app_tag" "mt5 backtester-mt5 $mt5_tag"; do
    read -r service repo tag <<<"$spec"
    if [[ $tag != *-dirty ]] && quiet docker --context "$DOCKER_CONTEXT" image inspect --format '{{.Id}}' "$repo:$tag"; then
        d tag "$repo:$tag" "$repo:current"
    else
        echo "building $repo:$tag"
        build+=("$service")
    fi
done
for service in "${build[@]}"; do
    APP_TAG=$app_tag MT5_TAG=$mt5_tag dc build "$service"
done
# The proxy image only adds deploy/Caddyfile to the pinned Caddy image: rebuilt on every deploy, so
# a changed Caddyfile can't stay behind; an unchanged one keeps the cached image and its container.
if [[ -n $PUBLIC_HOST ]]; then
    dc build proxy
fi

# The backup repository's folder, owned by the `backup` service's uid (B1-run-store D-10).
if [[ -n $BACKUP_DIR ]]; then
    d run --rm --pull never --network none --user 0 -v "$BACKUP_DIR:/backup" --entrypoint sh \
        backtester-app:current -c 'chown 10001:10001 /backup && chmod 700 /backup'
fi

# The network shared with the assistant project; compose declares it external, so it is created here
# and never removed or changed (B4-mcp AC-24, AC-27).
if ! quiet docker --context "$DOCKER_CONTEXT" network inspect trading; then
    d network create trading
fi

# not_healthy: what a deploy whose services are not healthy within WAIT_TIMEOUT prints, then exit 1
# (AC-12).
not_healthy() {
    local service cid health
    echo "services not healthy within $WAIT_TIMEOUT s; containers left running"
    dc ps -a
    for service in mt5 api refdata worker live ${BACKUP_DIR:+backup} ${PUBLIC_HOST:+proxy}; do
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

# Start and wait (AC-1, AC-12).
dc up -d --remove-orphans --wait --wait-timeout "$WAIT_TIMEOUT" || not_healthy
healthy_restarts=$(restarts)

# Containers of a profile the target file turns off, such as `backup` once BACKUP_DIR is emptied:
# `up --remove-orphans` leaves them running on an old image. Their data stays.
off=()
[[ -n $BACKUP_DIR ]] || off+=(backup)
[[ -n $PUBLIC_HOST ]] || off+=(proxy)
if ((${#off[@]})); then
    dc rm -s -f "${off[@]}" >/dev/null
fi

# Prune: keep the 3 newest tags of each image, never one a container uses (AC-11).
used=" "
cids=$(d ps -a -q) || cids=
if [[ -n $cids ]]; then
    mapfile -t ids <<<"$cids"
    used+=$(d inspect --format '{{.Image}}' "${ids[@]}" | tr '\n' ' ') || true
fi
for repo in backtester-app backtester-mt5; do
    kept=0
    while read -r tag id; do
        [[ -z $tag || $tag == current || $tag == '<none>' ]] && continue
        if ((kept < 3)); then
            kept=$((kept + 1))
        elif [[ $used != *" $id "* ]]; then
            d image rm "$repo:$tag" >/dev/null
        fi
    done < <(d image ls --no-trunc --format '{{.Tag}} {{.ID}}' "$repo")
done
# Untagged leftovers of this project's rebuilds, such as an old `-dirty` image, by the label
# compose.yaml gives each build.
d image prune -f --filter label=backtester.image >/dev/null
# Build cache over 10 GB, least recently used first: about two full mt5 builds, so the cache of
# the current Dockerfiles stays. Needs Docker 28 or newer.
d builder prune -f --max-used-space 10g >/dev/null

# A service that restarts after `up --wait` saw it healthy fails the status though it comes back
# on its own: the MT5 terminal installs a new build when it starts, then restarts `mt5` once. Wait
# for health once more then; a service that stays unhealthy still fails the deploy.
if ./status.sh "$TARGET"; then
    exit 0
fi
again=$(restarted) || exit 1
echo "restarted after it was healthy: $again; waiting for it again"
dc up -d --wait --wait-timeout "$WAIT_TIMEOUT" || not_healthy
exec ./status.sh "$TARGET"
