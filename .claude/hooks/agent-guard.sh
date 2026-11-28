#!/usr/bin/env bash
# PreToolUse guard for the project subagents (see .claude/agents/README.md).
# Usage: agent-guard.sh <role>, with the hook JSON on stdin. Roles: planner, implementer,
# architecture-reviewer, plan-verifier, test-writer, doc-writer. Tests: agent-guard.test.sh.
# Exit 2 blocks the tool call and shows stderr to the agent. The Bash checks are
# a best-effort net under the prompt rules, not a sandbox.
set -euo pipefail

role="${1:?usage: agent-guard.sh <role>}"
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
re_git_write='\bgit[[:space:]]+(add|checkout|switch|commit|push|reset|restore|stash|merge|rebase|cherry-pick|tag|branch[[:space:]]+-[dDmMcC])([[:space:]]|$)'
re_uv_write='\buv[[:space:]]+(add|remove|sync|run|lock|pip|init)|\buvx[[:space:]]'
re_ops='(deploy|stop)\.sh'
re_ops_local='(deploy|stop)\.sh[[:space:]]+local([[:space:];&|]|$)'
re_impl_protected='^(promt\.txt$|((backtester|agents)/)?(data|runs|reports)/|\.claude/(settings(\.local)?\.json$|hooks/|agents/)|docs/(business|decisions)/|docs/README\.md$|docs/dev/(dev-plan|backtester-plan|agents-plan)\.md$|docs/dev/architecture\.md$|docs/guides/)'
re_impl_git='\bgit[[:space:]]+(push|clean|rebase|merge|reset[[:space:]]+--hard)([[:space:]]|$)'
re_uv_run_opts='\buv[[:space:]]+run[[:space:]]+(--(locked|frozen)[[:space:]]+)?'
re_lint_imports_run="$re_uv_run_opts"'lint-imports\b'
re_check_run="$re_uv_run_opts"'(pytest|ruff[[:space:]]+check|ruff[[:space:]]+format[[:space:]]+--(check|diff)|lint-imports|ty[[:space:]]+check)\b'
re_check_mutating='--(fix|unsafe-fixes|snapshot-update|inline-snapshot)'
re_ruff_format='\bruff[[:space:]]+format\b'
re_ruff_format_check='\bruff[[:space:]]+format[[:space:]]+--(check|diff)\b'
re_dotdot='(^|/)\.\.(/|$)'
re_test_path='^(backtester|agents)/tests/.+'
re_uv_deps='\buv[[:space:]]+(add|remove|lock|pip|init)'
re_doc_path='^(docs/dev/architecture\.md|docs/guides/[a-z0-9-]+\.md|(backtester|agents)/README\.md)$'
# Commands that run a string as shell code: a shell with -c or reading stdin, eval, source, '.',
# xargs with a shell, watch, git -c. An extra layer for read-only roles; quote_strip_safe decides
# whether single quotes count for the '>' check. The guard stays a best-effort net.
re_sh='(^|[^[:alnum:]_.-])(ba|z|da|k)?sh([[:space:]]|$|[|;&<)])'
re_sh_word='(^|[^[:alnum:]_.-])(ba|z|da|k)?sh'
re_reparse="${re_sh_word}"'([[:space:]]+-[[:alnum:]-]*)*[[:space:]]+-[[:alnum:]]*c[[:alnum:]]*([[:space:]]|$)'
re_reparse+="|${re_sh_word}"'([[:space:]]+-[^[:space:]]*)*[[:space:]]*($|[|;&<)])'
re_reparse+='|\beval([[:space:]]|$)|\bsource\b|(^|[;&|][[:space:]]*)\.[[:space:]]'
re_reparse+='|\bxargs\b[^|;&]*'"$re_sh"
re_reparse+='|\bwatch\b|\bgit[[:space:]]+(-c|--config-env)'
# The one command shape whose single-quoted arguments may hold a '>': one allowlisted read-only
# command, then plain arguments, separated by literal spaces (not [[:space:]], which matches newline).
re_quote_simple='^ *(grep|egrep|fgrep|ls|cat|head|tail|wc|cut|uniq|tr|git +(log|show|diff|status|blame|rev-list|merge-base))( +[A-Za-z0-9_./=:,%@+-]+)* *$'

# Prints $1 with each closed single-quoted segment replaced by '_'. Double quotes and escapes are
# kept, because "$(...)" still runs. An unclosed single quote returns the input unchanged.
strip_single_quotes() {
  local s="$1" out="" c state=u i=0 n=${#1}
  while (( i < n )); do
    c="${s:i:1}"
    case "$state" in
      u)
        if [[ "$c" == '\' ]]; then out+="$c${s:i+1:1}"; i=$((i + 1))
        elif [[ "$c" == "'" ]]; then state=s
        elif [[ "$c" == '"' ]]; then out+="$c"; state=d
        else out+="$c"; fi
        ;;
      s)
        if [[ "$c" == "'" ]]; then out+="_"; state=u; fi
        ;;
      d)
        if [[ "$c" == '\' ]]; then out+="$c${s:i+1:1}"; i=$((i + 1))
        elif [[ "$c" == '"' ]]; then out+="$c"; state=u
        else out+="$c"; fi
        ;;
    esac
    i=$((i + 1))
  done
  if [[ "$state" == s ]]; then printf '%s' "$s"; else printf '%s' "$out"; fi
}

# Returns 0 when the '>' check may ignore single-quoted text: $1 (the original command) has no
# backslash, and $2 (its single-quote-stripped form) is exactly one allowlisted read-only command
# with plain arguments (re_quote_simple). Then no unquoted '>' can be left in it.
quote_strip_safe() {
  local raw="$1" s="$2"
  if [[ "$raw" == *'\'* ]]; then return 1; fi
  [[ "$s" =~ $re_quote_simple ]]
}

# Prints $1 with each 2>&1, 2>/dev/null and >/dev/null replaced by one space, so neighbours
# can't join into a new token (a-2>&1>f must not become a->f).
drop_null_redirects() {
  local s="$1"
  s="${s//2>&1/ }"
  s="${s//2>\/dev\/null/ }"
  s="${s//>\/dev\/null/ }"
  printf '%s' "$s"
}

# Read-only Bash: blocks redirects, file changes, git writes, uv project commands, deploys and
# commands that run a string as shell code (re_reparse, an extra layer). $1 is an optional regex for
# commands the role may still run; its matches are removed first. Each check runs on two forms of
# the command, null redirects deleted (del) and replaced by a space (spc), and blocks if either
# matches. The guard stays a best-effort net, not a sandbox.
readonly_bash() {
  local allowed_re="${1:-}" del spc form re
  del="${cmd//2>&1/}"
  del="${del//2>\/dev\/null/}"
  del="${del//>\/dev\/null/}"
  spc="$(drop_null_redirects "$cmd")"
  if [[ -n "$allowed_re" ]]; then
    while [[ "$del" =~ $allowed_re ]]; do del="${del/"${BASH_REMATCH[0]}"/ }"; done
    while [[ "$spc" =~ $allowed_re ]]; do spc="${spc/"${BASH_REMATCH[0]}"/ }"; done
  fi
  for form in "$del" "$spc"; do
    if [[ "$form" =~ $re_reparse ]]; then
      block "commands that run a string as shell code (sh -c, | sh, eval, source, xargs sh, watch, git -c) are blocked for this role"
    fi
    for re in "$re_mutating" "$re_git_write" "$re_uv_write" "$re_ops"; do
      if [[ "$form" =~ $re ]]; then
        block "Bash is read-only for this role (ls, cat, grep, find, git log/show/diff/blame/status, uv tree)"
      fi
    done
  done
  # The quote scan reads the original command: deleting text first can re-pair a backslash.
  # It runs only on short commands that contain a '>' at all; the scan is slow on long input.
  if [[ "$cmd" != *'>'* ]] || (( ${#cmd} > 2000 )) || ! quote_strip_safe "$cmd" "$(strip_single_quotes "$cmd")"; then
    for form in "$del" "$spc"; do
      if [[ "$form" =~ $re_redirect ]]; then
        block "Bash is read-only for this role: no output redirects (a '>' inside single quotes counts only for one plain allowlisted command)"
      fi
    done
  fi
}

# All roles: real secrets are never read or written.
if [[ -n "$path" && "$rel" =~ $re_secret_path ]]; then
  block "deploy/targets/*.env holds real secrets; use the .env.example file"
fi
if [[ "$tool" == Bash && "$cmd" =~ $re_secret_cmd ]]; then
  block "commands must not touch deploy/targets/*.env (real secrets)"
fi

# All roles: no '..' segments in Write/Edit paths, so path allowlists can't be escaped.
if [[ ( "$tool" == Write || "$tool" == Edit ) && "$rel" =~ $re_dotdot ]]; then
  block "write paths must not contain '..' segments"
fi

case "$role" in
  planner)
    if [[ "$tool" == Write || "$tool" == Edit ]] && ! [[ "$rel" =~ $re_plan_file ]]; then
      block "the planner writes only docs/dev/<stage-id>-<slug>.md, not '$rel'"
    fi
    if [[ "$tool" == Bash ]]; then readonly_bash; fi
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
  architecture-reviewer)
    if [[ "$tool" == Write || "$tool" == Edit ]]; then
      block "the architecture-reviewer is read-only"
    fi
    if [[ "$tool" == Bash ]]; then readonly_bash "$re_lint_imports_run"; fi
    ;;
  plan-verifier)
    if [[ "$tool" == Write || "$tool" == Edit ]]; then
      block "the plan-verifier is read-only"
    fi
    if [[ "$tool" == Bash ]]; then
      if [[ "$cmd" =~ $re_check_mutating ]] || { [[ "$cmd" =~ $re_ruff_format ]] && ! [[ "$cmd" =~ $re_ruff_format_check ]]; }; then
        block "run checks in their check-only form (no --fix, --unsafe-fixes, snapshot updates or ruff format without --check/--diff)"
      fi
      readonly_bash "$re_check_run"
    fi
    ;;
  test-writer)
    if [[ "$tool" == Write || "$tool" == Edit ]] && ! [[ "$rel" =~ $re_test_path ]]; then
      block "the test-writer writes only under backtester/tests/ or agents/tests/, not '$rel'"
    fi
    if [[ "$tool" == Bash ]]; then
      if [[ "$cmd" =~ $re_ops ]]; then
        block "the test-writer never deploys or stops a target"
      fi
      if [[ "$cmd" =~ $re_git_write ]]; then
        block "the test-writer never changes git state"
      fi
      if [[ "$cmd" =~ $re_uv_deps ]]; then
        block "the test-writer adds no dependencies; list the need in the report"
      fi
    fi
    ;;
  doc-writer)
    if [[ "$tool" == Write || "$tool" == Edit ]] && ! [[ "$rel" =~ $re_doc_path ]]; then
      block "the doc-writer writes only the doc locations in docs/README.md section 1 that it owns, not '$rel'"
    fi
    if [[ "$tool" == Bash ]]; then readonly_bash; fi
    ;;
  *)
    block "unknown role '$role'"
    ;;
esac
exit 0
