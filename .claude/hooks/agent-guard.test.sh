#!/usr/bin/env bash
# Allow/block cases for agent-guard.sh. Run after any guard change:
#   bash .claude/hooks/agent-guard.test.sh
# Each case: expect <role> <exit code> <Tool> '<repo-relative path | command>'.
set -uo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
guard="$root/.claude/hooks/agent-guard.sh"
cases=0
failed=0

expect() {
  local role="$1" want="$2" tool="$3" arg="$4" json got
  if [[ "$tool" == Bash ]]; then
    json="$(jq -nc --arg t "$tool" --arg c "$arg" '{tool_name: $t, tool_input: {command: $c}}')"
  else
    json="$(jq -nc --arg t "$tool" --arg p "$root/$arg" '{tool_name: $t, tool_input: {file_path: $p}}')"
  fi
  CLAUDE_PROJECT_DIR="$root" "$guard" "$role" <<<"$json" 2>/dev/null
  got=$?
  cases=$((cases + 1))
  if [[ "$got" != "$want" ]]; then
    failed=$((failed + 1))
    echo "FAIL $role $tool '$arg': want $want, got $got"
  fi
}

# Shared: real secrets are never read, by any role.
expect planner 2 Read 'backtester/deploy/targets/server.env'
expect planner 2 Bash 'cat backtester/deploy/targets/server.env'
expect implementer 2 Read 'backtester/deploy/targets/server.env'
expect implementer 2 Bash 'cat backtester/deploy/targets/server.env'
expect implementer 0 Read 'backtester/deploy/targets/server.env.example'

# planner
expect planner 0 Write 'docs/dev/T1-x.md'
expect planner 2 Write 'docs/README.md'
expect planner 0 Bash 'git log -1'
expect planner 2 Bash 'uv run pytest'
expect planner 2 Bash 'echo x > f'
expect planner 0 Bash 'git merge-base --is-ancestor 8864396 HEAD'
expect planner 2 Bash 'git merge feature/x'
expect planner 2 Bash 'git branch -D x'

# implementer
expect implementer 0 Write 'backtester/src/backtester/x.py'
expect implementer 2 Write '.claude/agents/x.md'
expect implementer 2 Bash './deploy.sh server'
expect implementer 0 Bash './deploy.sh local'
expect implementer 2 Bash 'git push'
expect implementer 0 Bash 'git merge-base master HEAD'
expect implementer 2 Bash 'git merge master'
expect implementer 2 Write 'docs/dev/architecture.md'
expect implementer 2 Edit 'docs/dev/architecture.md'
expect implementer 2 Write 'docs/guides/trader-run-backtest.md'
expect implementer 2 Edit 'docs/guides/sub/x.md'
expect implementer 0 Write 'backtester/README.md'

# architecture-reviewer: read-only, plus lint-imports
expect architecture-reviewer 2 Write 'docs/dev/T1-x.md'
expect architecture-reviewer 2 Edit 'backtester/src/backtester/x.py'
expect architecture-reviewer 0 Read 'backtester/src/backtester/x.py'
expect architecture-reviewer 0 Bash 'grep -rn import backtester/src'
expect architecture-reviewer 0 Bash 'git diff master...HEAD'
expect architecture-reviewer 2 Bash 'rm f'
expect architecture-reviewer 0 Bash 'uv run lint-imports'
expect architecture-reviewer 0 Bash 'cd backtester && uv run --locked lint-imports'
expect architecture-reviewer 2 Bash 'uv run pytest'
expect architecture-reviewer 2 Bash 'uv run lint-imports > out.txt'

# plan-verifier: read-only, plus check-only runs
expect plan-verifier 2 Write 'docs/dev/T1-x.md'
expect plan-verifier 0 Bash 'grep -rn import backtester/src'
expect plan-verifier 0 Bash 'git diff master...HEAD'
expect plan-verifier 2 Bash 'rm f'
expect plan-verifier 0 Bash 'cd backtester && uv run --locked pytest -q'
expect plan-verifier 0 Bash 'uv run ruff check .'
expect plan-verifier 2 Bash 'uv run ruff check --fix .'
expect plan-verifier 2 Bash 'uv run ruff format .'
expect plan-verifier 0 Bash 'uv run ruff format --check .'
expect plan-verifier 2 Bash 'ruff format .'
expect plan-verifier 2 Bash 'uvx ruff format .'
expect plan-verifier 2 Bash 'uvx ruff check .'
expect plan-verifier 0 Bash 'uv run --frozen ty check'
expect plan-verifier 2 Bash 'uv run pytest --snapshot-update'
expect plan-verifier 2 Bash 'uv run pytest --inline-snapshot=fix'
expect plan-verifier 2 Bash 'uv sync'
expect plan-verifier 2 Bash 'uv run python -c 1'
expect plan-verifier 2 Bash 'uv run pytest && rm f'
expect plan-verifier 2 Bash './deploy.sh local'
expect plan-verifier 0 Bash 'bash -n .claude/hooks/agent-guard.sh'
expect plan-verifier 0 Bash 'test "$(git branch --show-current)" = x && git merge-base --is-ancestor 8864396 HEAD'
expect plan-verifier 2 Bash 'cat backtester/deploy/targets/local.env'

# test-writer: writes only test paths
expect test-writer 0 Write 'backtester/tests/test_x.py'
expect test-writer 0 Edit 'agents/tests/conftest.py'
expect test-writer 2 Write 'backtester/src/backtester/x.py'
expect test-writer 2 Write 'docs/dev/x.md'
expect test-writer 2 Write 'backtester/tests'
expect test-writer 2 Write 'tests/test_x.py'
expect test-writer 2 Write 'backtester/tests/../src/backtester/x.py'
expect test-writer 2 Edit 'backtester/tests/../../.claude/hooks/agent-guard.sh'
expect test-writer 0 Bash 'cd backtester && uv run pytest -q'
expect test-writer 2 Bash 'uv add hypothesis'
expect test-writer 2 Bash './deploy.sh local'
expect test-writer 2 Bash 'git commit -m x'
expect test-writer 2 Bash 'git add f'

# doc-writer: writes only its doc locations
expect doc-writer 0 Write 'docs/dev/architecture.md'
expect doc-writer 0 Write 'docs/guides/trader-run-backtest.md'
expect doc-writer 0 Edit 'backtester/README.md'
expect doc-writer 2 Write 'docs/README.md'
expect doc-writer 2 Write 'docs/business/glossary.md'
expect doc-writer 2 Write 'docs/decisions/0006-x.md'
expect doc-writer 2 Write 'docs/dev/B1-x.md'
expect doc-writer 2 Write 'docs/guides/sub/x.md'
expect doc-writer 2 Write 'backtester/README.md/../../docs/README.md'
expect doc-writer 2 Write 'backtester/CLAUDE.md'
expect doc-writer 2 Write '.claude/agents/x.md'
expect doc-writer 2 Bash 'uv run pytest'
expect doc-writer 0 Bash 'git log -1'

# readonly_bash: commands that re-parse a string as shell code
expect planner 2 Bash 'bash -c ls'
expect planner 2 Bash 'sh -c ls'
expect planner 2 Bash '/bin/zsh -c ls'
expect planner 2 Bash 'bash -xc ls'
expect planner 2 Bash 'bash --norc -c ls'
expect planner 2 Bash 'ls | bash'
expect planner 2 Bash 'ls | sh -s'
expect planner 2 Bash 'bash -'
expect planner 2 Bash 'bash < f'
expect planner 2 Bash 'bash <(ls)'
expect planner 2 Bash 'eval ls'
expect planner 2 Bash 'source f'
expect planner 2 Bash 'cd x && . f'
expect planner 2 Bash 'find . -exec sh -c ls \;'
expect planner 2 Bash 'ls | xargs bash'
expect planner 2 Bash 'watch ls'
expect planner 2 Bash 'git -c alias.x=!ls x'
expect planner 2 Bash 'grep -n eval f'
expect planner 0 Bash 'bash -n .claude/hooks/agent-guard.sh'
expect planner 0 Bash 'bash .claude/hooks/agent-guard.test.sh'
expect planner 0 Bash 'ls | xargs grep -l x'
expect planner 0 Bash 'grep -rn evaluate f'
expect planner 0 Bash 'ls .'
expect plan-verifier 2 Bash 'bash -c ls'
expect architecture-reviewer 2 Bash 'bash -c ls'
expect doc-writer 2 Bash 'bash -c ls'
expect plan-verifier 2 Bash 'uv run pytest && bash -c ls'
expect planner 2 Bash 'bash -e -c ls'
expect planner 2 Bash 'ls; bash'
expect planner 2 Bash 'ls & bash'
expect planner 2 Bash '(bash)'
expect planner 2 Bash '. f'
expect planner 2 Bash 'ls; . f'
expect planner 2 Bash 'ls | . f'
expect planner 2 Bash 'git --config-env=x.y=Z log'
expect planner 0 Bash 'cat status.sh'
expect planner 0 Bash 'grep -rn bash docs'
expect planner 0 Bash 'grep -n shell f'

# readonly_bash: quotes and redirects
expect planner 0 Bash "grep -q 'guides/<audience>-<slug>.md' docs/README.md"
expect plan-verifier 0 Bash "grep -q 'guides/<audience>-<slug>.md' docs/README.md"
expect architecture-reviewer 0 Bash "grep -q 'guides/<audience>-<slug>.md' docs/README.md"
expect doc-writer 0 Bash "grep -q 'guides/<audience>-<slug>.md' docs/README.md"
expect planner 0 Bash "grep -n 'a > b' f"
expect planner 0 Bash "awk '/^## A/,/^## B/' f"
expect planner 2 Bash "echo 'x' > f"
expect planner 2 Bash "grep -n \"a>b\" f"
expect planner 2 Bash "echo \"it's\" > f \"x'y\""
expect planner 2 Bash "echo \$'a\\'b' > f"
expect planner 2 Bash "echo 'open > f"
expect planner 2 Bash "awk '{print > \"f\"}' x"
expect planner 2 Bash "python3 -c 'import os; os.system(\"ls > f\")'"
expect planner 2 Bash "echo \`cat 'x'\` > f"
expect planner 2 Bash "grep 'rm ' f"
expect planner 2 Bash "echo \\' > f"
expect planner 2 Bash "grep \\'a 'x > y'"
expect planner 2 Bash "grep \"a\\\"b\" 'x > y'"
expect planner 2 Bash "grep \"it's\" 'a > b'"
expect planner 2 Bash "grep 'a'\"b\"'c > d' f"
expect planner 2 Bash "echo '' > f"
expect planner 2 Bash "perl -ne 'print >> \"f\"' x"
expect planner 2 Bash "ruby -ne 'puts 1 > 2' x"
expect planner 2 Bash "node -e 'a > b' x"
expect planner 2 Bash "gawk '{print > \"f\"}' x"
expect plan-verifier 2 Bash "echo 'x' > f"
expect architecture-reviewer 2 Bash "echo 'x' > f"
expect doc-writer 2 Bash "echo 'x' > f"

# readonly_bash: quote-stripping allowlist
expect planner 2 Bash "trap 'echo x > f' EXIT"
expect planner 2 Bash "a='z[\$(echo y > f)]'; echo \$((a))"
expect planner 2 Bash "script -qc 'echo x > f' /dev/null"
expect planner 2 Bash "flock /tmp/lk -c 'echo x > f'"
expect planner 2 Bash "ssh localhost 'echo x > f'"
expect planner 2 Bash "make --eval='\$(shell echo x > f)' -n"
expect planner 2 Bash "git ls-remote --upload-pack='echo x > f' ."
expect planner 2 Bash "man -P 'echo x > f' ls"
expect planner 2 Bash $'ls # \'\necho x > f #\''
expect planner 2 Bash $'cat <<E\n\'\nE\necho x > f; cat <<E\n\'\nE'
expect planner 2 Bash "echo \"\$(echo \"'\" > f \"'\")\""
expect architecture-reviewer 2 Bash "trap 'echo x > f' EXIT"
expect architecture-reviewer 2 Bash "a='z[\$(echo y > f)]'; echo \$((a))"
expect architecture-reviewer 2 Bash "script -qc 'echo x > f' /dev/null"
expect architecture-reviewer 2 Bash "flock /tmp/lk -c 'echo x > f'"
expect architecture-reviewer 2 Bash "ssh localhost 'echo x > f'"
expect architecture-reviewer 2 Bash "make --eval='\$(shell echo x > f)' -n"
expect architecture-reviewer 2 Bash "git ls-remote --upload-pack='echo x > f' ."
expect architecture-reviewer 2 Bash "man -P 'echo x > f' ls"
expect architecture-reviewer 2 Bash $'ls # \'\necho x > f #\''
expect architecture-reviewer 2 Bash $'cat <<E\n\'\nE\necho x > f; cat <<E\n\'\nE'
expect architecture-reviewer 2 Bash "echo \"\$(echo \"'\" > f \"'\")\""
expect planner 2 Bash "'eval' grep 'x > f'"
expect planner 2 Bash "ls & trap 'echo x > f' EXIT"
expect planner 2 Bash "cat <(trap 'echo x > f' EXIT)"
expect planner 2 Bash "git grep -O'echo x > f' x"
expect planner 2 Bash "sed -n '1e echo x > f' f"
expect planner 2 Bash "grep 'x > y' f # c"
expect planner 2 Bash "grep -n \"a\" 'x > y'"
expect planner 2 Bash "test -v 'a[\$(echo x > f)]'"
expect planner 2 Bash "grep \${a:-'x > y'} f"
expect planner 0 Bash "grep 'a > b' node.txt"
expect planner 0 Bash "git log --format='%h > %s' -1"
expect planner 2 Bash "! grep -q 'x > y' f"
expect planner 2 Bash "cd docs && grep -n 'a > b' README.md"
expect planner 2 Bash "grep -n 'a > b' f | wc -l"

# readonly_bash: quote scan on the original command
expect planner 2 Bash "grep \\>/dev/null'A'> f '\\>/dev/null'"
expect plan-verifier 2 Bash "grep \\>/dev/null'A'> f '\\>/dev/null'"
expect architecture-reviewer 2 Bash "grep \\>/dev/null'A'> f '\\>/dev/null'"
expect doc-writer 2 Bash "grep \\>/dev/null'A'> f '\\>/dev/null'"
expect planner 2 Bash "cat CLAUDE.md \\>/dev/null'A'> CLAUDE.md '\\>/dev/null'"
expect architecture-reviewer 2 Bash "git log -1 \\>/dev/null'A'> f '\\>/dev/null'"
expect planner 2 Bash "grep 'a' f | cat \\>/dev/null'A'> f '\\>/dev/null'"
expect doc-writer 2 Bash "head -1 \\2>&1'A'> f '\\2>&1'"
expect planner 2 Bash 'echo a-2>&1>f'
expect planner 2 Bash "grep 'a > b' f 2>&1 | head -1"
expect plan-verifier 0 Bash 'cd backtester && uv run --locked pytest -q 2>&1 | tail -5'

# readonly_bash: single-command quote rule
expect planner 2 Bash "grep () ( trap 'echo x > f' EXIT ); grep"
expect plan-verifier 2 Bash "grep () ( trap 'echo x > f' EXIT ); grep"
expect architecture-reviewer 2 Bash "grep () ( trap 'echo x > f' EXIT ); grep"
expect doc-writer 2 Bash "grep () ( trap 'echo x > f' EXIT ); grep"
expect planner 2 Bash "ls () ( trap 'echo x > f' EXIT ) && ls"
expect planner 2 Bash "cat () ( trap 'echo x > f' EXIT ) | cat"
expect planner 2 Bash "[ () ( trap 'echo x > f' EXIT ); [ 1 ]"
expect planner 2 Bash "cd () ( trap 'echo x > f' EXIT ); cd"
expect planner 2 Bash "test () ( ssh localhost 'echo x > f' ) || test"
expect planner 2 Bash 'r2>&1m x'
expect planner 2 Bash 'git a2>&1dd x'
expect planner 2 Bash $'grep a\ntrap \'echo x > f\' EXIT'
expect planner 2 Bash $'grep\t\'a > b\' f'
expect planner 2 Bash "grep 'a > b' f*"
expect planner 2 Bash "rg 'a > b' f"
expect planner 2 Bash "test 'a > b'"
expect planner 0 Bash "  grep -n 'a > b' f"
expect planner 0 Bash "grep -n 'a > b' f  "
expect planner 2 Bash "grep -n 'a > b' $(printf 'f%.0s' {1..2000})"
expect planner 2 Bash "echo x > f; : $(printf 'x%.0s' {1..100000})"

# unknown role
expect nobody 2 Read 'CLAUDE.md'

echo "$cases cases, $failed failed"
[[ "$failed" == 0 ]]
