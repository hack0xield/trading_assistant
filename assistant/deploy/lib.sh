# Shared by deploy.sh, status.sh, logs.sh, stop.sh, asst.sh, backup.sh and restore.sh; sourced,
# never run. The target file is read as KEY=VALUE lines, never with `source` or `eval`, and no
# secret value is ever printed (A0-skeleton 9.2, AC-28).

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

die() {
    echo "$*" >&2
    exit 1
}

# filled <value>: the value as compose reads it for an empty check: without quotes and spaces.
filled() {
    local value=${1//[\"\' ]/}
    echo "${value//$'\t'/}"
}

# load_target <target>: checks and reads deploy/targets/<target>.env, then sets TARGET, ENV_FILE,
# DOCKER_CONTEXT, SSH_TARGET, WAIT_TIMEOUT, ASSISTANT_PORT, MODEL_PROVIDER, MODEL, CHAT_BASE_URL,
# TRADER_MONTHLY_BUDGET_USD, BACKUP_DIR, and BACKUP_PASSWORD_SET, ANTHROPIC_KEY_SET and OPENROUTER_KEY_SET (1 when the file
# gives RESTIC_PASSWORD or the key a value; the value itself is never kept). With BACKUP_DIR set
# it also exports COMPOSE_PROFILES=backup (D-4). Runs no docker command.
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
        DOCKER_CONTEXT | SSH_TARGET | WAIT_TIMEOUT | ASSISTANT_PORT | BACKUP_DIR | MODEL_PROVIDER | MODEL | CHAT_BASE_URL | TRADER_MONTHLY_BUDGET_USD) settings[$key]=$value ;;
        RESTIC_PASSWORD) [[ -n $value ]] && settings[$key]=1 ;;
        ANTHROPIC_API_KEY | OPENROUTER_API_KEY) [[ -n $(filled "$value") ]] && settings[$key]=1 ;;
        esac
    done <"$file"

    TARGET=$target
    ENV_FILE=$file
    export TARGET ENV_FILE
    DOCKER_CONTEXT=${settings[DOCKER_CONTEXT]:-}
    SSH_TARGET=${settings[SSH_TARGET]:-}
    WAIT_TIMEOUT=${settings[WAIT_TIMEOUT]:-300}
    ASSISTANT_PORT=${settings[ASSISTANT_PORT]:-8100}
    BACKUP_DIR=${settings[BACKUP_DIR]:-}
    # Compose takes a variable the caller exported over the target file's, so the service's
    # settings are never exported from here: compose reads them from the file alone.
    unset MODEL_PROVIDER MODEL CHAT_BASE_URL ANTHROPIC_API_KEY OPENROUTER_API_KEY
    unset MYFXBOOK_EMAIL MYFXBOOK_PASSWORD TRADER_MONTHLY_BUDGET_USD
    unset EVAL_JUDGE_PROVIDER EVAL_JUDGE_MODEL
    MODEL_PROVIDER=${settings[MODEL_PROVIDER]:-}
    MODEL=${settings[MODEL]:-}
    CHAT_BASE_URL=${settings[CHAT_BASE_URL]:-}
    TRADER_MONTHLY_BUDGET_USD=${settings[TRADER_MONTHLY_BUDGET_USD]:-}
    ANTHROPIC_KEY_SET=${settings[ANTHROPIC_API_KEY]:-0}
    OPENROUTER_KEY_SET=${settings[OPENROUTER_API_KEY]:-0}
    BACKUP_PASSWORD_SET=${settings[RESTIC_PASSWORD]:-0}
    if [[ $target == local ]]; then
        DOCKER_CONTEXT=${DOCKER_CONTEXT:-default}
    else
        [[ -n $DOCKER_CONTEXT ]] || die "$rel: DOCKER_CONTEXT is missing or empty"
        [[ -n $SSH_TARGET ]] || die "$rel: SSH_TARGET is missing or empty"
    fi
    [[ $WAIT_TIMEOUT =~ ^[0-9]+$ ]] || die "$rel: WAIT_TIMEOUT must be an integer"
    [[ $ASSISTANT_PORT =~ ^[0-9]+$ ]] || die "$rel: ASSISTANT_PORT must be an integer"
    if [[ -n $BACKUP_DIR ]]; then
        # No colon or comma either: the path goes into `docker run -v`.
        [[ $BACKUP_DIR =~ ^/[^[:space:][:cntrl:]:,]*$ ]] ||
            die "$rel: BACKUP_DIR must be an absolute path without space, colon, comma or control character"
        export COMPOSE_PROFILES=backup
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
# `YYYY-MM-DD HH:MM:SS ±HH:MM` (AC-23, AC-42).
local_time() {
    date -d "$1" '+%Y-%m-%d %H:%M:%S %:z'
}
