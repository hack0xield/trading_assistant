# Shared by deploy.sh, status.sh, logs.sh and stop.sh; sourced, never run. The target file is read
# as KEY=VALUE lines, never with `source` or `eval` (A0-skeleton 9.2). Copied from
# `assistant/deploy/lib.sh`; the projects share no file (plan 1.1).

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

die() {
    echo "$*" >&2
    exit 1
}

# load_target <target>: checks and reads deploy/targets/<target>.env, then sets TARGET, ENV_FILE,
# DOCKER_CONTEXT, SSH_TARGET, WAIT_TIMEOUT, PUBLIC_HOST, CHAT_HOST and PUBLIC_ACCESS. Runs no
# docker command.
load_target() {
    local target=${1:-}
    [[ $target =~ ^[A-Za-z0-9_-]+$ ]] || die "usage: $(basename "$0") <target>"
    local rel="deploy/targets/$target.env"
    local file="$PROJECT_ROOT/$rel"
    [[ -f $file ]] || die "missing $rel (copy $rel.example)"
    local mode
    mode=$(stat -c %a "$file")
    (((8#$mode & 8#077) == 0)) || die "$rel must be chmod 600"

    local line key value n=0
    local -A settings=()
    while IFS= read -r line || [[ -n $line ]]; do
        n=$((n + 1))
        [[ -z ${line//[[:space:]]/} || $line =~ ^[[:space:]]*# ]] && continue
        [[ $line =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || die "$rel line $n is not KEY=VALUE"
        key=${BASH_REMATCH[1]}
        value=${BASH_REMATCH[2]}
        [[ $value == *[[:cntrl:]]* ]] && die "$rel: $key has a control character"
        case $key in
        DOCKER_CONTEXT | SSH_TARGET | WAIT_TIMEOUT | PUBLIC_HOST | CHAT_HOST | PUBLIC_ACCESS)
            settings[$key]=$value
            ;;
        esac
    done <"$file"

    TARGET=$target
    ENV_FILE=$file
    export TARGET ENV_FILE
    DOCKER_CONTEXT=${settings[DOCKER_CONTEXT]:-}
    SSH_TARGET=${settings[SSH_TARGET]:-}
    WAIT_TIMEOUT=${settings[WAIT_TIMEOUT]:-300}
    PUBLIC_HOST=${settings[PUBLIC_HOST]:-}
    CHAT_HOST=${settings[CHAT_HOST]:-}
    PUBLIC_ACCESS=${settings[PUBLIC_ACCESS]:-}
    if [[ $target == local ]]; then
        DOCKER_CONTEXT=${DOCKER_CONTEXT:-default}
    else
        [[ -n $DOCKER_CONTEXT ]] || die "$rel: DOCKER_CONTEXT is missing or empty"
        [[ -n $SSH_TARGET ]] || die "$rel: SSH_TARGET is missing or empty"
    fi
    [[ $WAIT_TIMEOUT =~ ^[0-9]+$ ]] || die "$rel: WAIT_TIMEOUT must be an integer"
    case $PUBLIC_ACCESS in
    open | read-only | '') ;;
    *) die "$rel: PUBLIC_ACCESS must be open, read-only or empty" ;;
    esac
    # The health check splits these in a shell, so nothing but a host name may reach it.
    for key in PUBLIC_HOST CHAT_HOST; do
        [[ ${!key} =~ ^[A-Za-z0-9.-]*$ ]] ||
            die "$rel: $key must be a host name of letters, digits, dots and hyphens"
    done
    # Caddy refuses two sites on one host, and with it both public addresses would go down.
    if [[ -n $PUBLIC_HOST && ${PUBLIC_HOST,,} == "${CHAT_HOST,,}" ]]; then
        die "$rel: PUBLIC_HOST and CHAT_HOST must be different hosts"
    fi
}

# run <cmd…>: prints the command to stderr, then runs it (AC-27).
run() {
    echo "+ $*" >&2
    "$@"
}

# dc <args…>: docker compose on the target's context with its target file.
dc() {
    run docker --context "$DOCKER_CONTEXT" compose --env-file "$ENV_FILE" "$@"
}

# local_time <iso-utc>: a time for people in the caller's time zone, with the offset valid then:
# `YYYY-MM-DD HH:MM:SS ±HH:MM` (AC-23).
local_time() {
    date -d "$1" '+%Y-%m-%d %H:%M:%S %:z'
}
