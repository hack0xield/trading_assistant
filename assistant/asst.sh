#!/usr/bin/env bash
# ./asst.sh <target> <asst arguments…>: runs `asst` in the target's running `assistant` service,
# against its store, and exits with asst's exit code (A0-skeleton AC-30, AC-32). The arguments are
# passed on as they are, never through a shell.
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=deploy/lib.sh
source deploy/lib.sh

load_target "${1:-}"
shift

running=$(dc ps -q --status running assistant) || die "cannot reach Docker on $TARGET"
[[ -n $running ]] || die "the assistant service is not running on $TARGET"

# Without a terminal on both ends `exec` must not ask for one.
tty=()
[[ -t 0 && -t 1 ]] || tty=(-T)
code=0
dc exec ${tty[@]+"${tty[@]}"} assistant asst "$@" || code=$?
exit "$code"
