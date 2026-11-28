#!/usr/bin/env bash
# PreToolUse guard for the planner and implementer subagents (see .claude/agents/README.md).
# Usage: agent-guard.sh <planner|implementer>, with the hook JSON on stdin.
# Exit 2 blocks the tool call and shows stderr to the agent. The Bash checks are
# a best-effort net under the prompt rules, not a sandbox.
set -euo pipefail

role="${1:?usage: agent-guard.sh <planner|implementer>}"
input="$(cat)"
tool="$(jq -r '.tool_name // ""' <<<"$input")"
path="$(jq -r '.tool_input.file_path // .tool_input.notebook_path // ""' <<<"$input")"
cmd="$(jq -r '.tool_input.command // ""' <<<"$input")"
root="${CLAUDE_PROJECT_DIR:-$PWD}"
rel="${path#"$root"/}"

block() {
  echo "agent-guard ($role): $1" >&2
  exit 2
}

# Bash parses regex literals inside [[ ]] itself, so keep every pattern in a variable.
re_secret_path='deploy/targets/[^/]+\.env$'
re_secret_cmd='deploy/targets/[^[:space:]/]*\.env([^.[:alnum:]_-]|$)'
re_plan_file='^docs/dev/[A-Z][0-9][A-Za-z0-9.-]*\.md$'
re_redirect='(^|[^-=])>'
re_mutating='\b(tee|rm|mv|cp|mkdir|touch|chmod|ln)[[:space:]]|\bsed[[:space:]]+-i'
re_git_write='\bgit[[:space:]]+(add|checkout|switch|commit|push|reset|restore|stash|merge|rebase|cherry-pick|tag|branch[[:space:]]+-[dDmMcC])'
re_uv_write='\buv[[:space:]]+(add|remove|sync|run|lock|pip|init)'
re_ops='(deploy|stop)\.sh'
re_ops_local='(deploy|stop)\.sh[[:space:]]+local([[:space:];&|]|$)'
re_impl_protected='^(promt\.txt$|((backtester|agents)/)?(data|runs|reports)/|\.claude/(settings(\.local)?\.json$|hooks/|agents/)|docs/(business|decisions)/|docs/README\.md$|docs/dev/(dev-plan|backtester-plan|agents-plan)\.md$)'
re_impl_git='\bgit[[:space:]]+(push|clean|rebase|merge|reset[[:space:]]+--hard)'

# Both roles: real secrets are never read or written.
if [[ -n "$path" && "$rel" =~ $re_secret_path ]]; then
  block "deploy/targets/*.env holds real secrets; use the .env.example file"
fi
if [[ "$tool" == Bash && "$cmd" =~ $re_secret_cmd ]]; then
  block "commands must not touch deploy/targets/*.env (real secrets)"
fi

case "$role" in
  planner)
    if [[ "$tool" == Write || "$tool" == Edit ]] && ! [[ "$rel" =~ $re_plan_file ]]; then
      block "the planner writes only docs/dev/<stage-id>-<slug>.md, not '$rel'"
    fi
    if [[ "$tool" == Bash ]]; then
      stripped="${cmd//2>&1/}"
      stripped="${stripped//2>\/dev\/null/}"
      stripped="${stripped//>\/dev\/null/}"
      for re in "$re_redirect" "$re_mutating" "$re_git_write" "$re_uv_write" "$re_ops"; do
        if [[ "$stripped" =~ $re ]]; then
          block "the planner's Bash is read-only (ls, cat, grep, find, git log/show/diff/blame/status, uv tree)"
        fi
      done
    fi
    ;;
  implementer)
    if [[ "$tool" == Write || "$tool" == Edit ]] && [[ "$rel" =~ $re_impl_protected ]]; then
      block "'$rel' is outside the implementer's scope (CLAUDE.md 'Do not touch', agent config, or founder-owned plans)"
    fi
    if [[ "$tool" == Bash ]]; then
      if [[ "$cmd" =~ $re_ops ]] && ! [[ "$cmd" =~ $re_ops_local ]]; then
        block "the implementer may deploy or stop only the 'local' target"
      fi
      if [[ "$cmd" =~ $re_impl_git ]]; then
        block "git push, clean, rebase, merge and reset --hard are outside the implementer's scope"
      fi
    fi
    ;;
  *)
    block "unknown role '$role'"
    ;;
esac
exit 0
