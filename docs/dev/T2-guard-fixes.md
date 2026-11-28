# T2: Guard fixes — doc-writer path ownership, quoted `>` in read-only Bash

- Status: done
- Stage: none — **[P]** tooling item `T2`; `docs/dev/dev-plan.md` §7 has no tooling stage (`T1` 6.4, still open). Done when: "all acceptance criteria 4.1–4.11 pass" (tooling rule, `.claude/agents/README.md` "Plan file contract", `Status:` row; `T1` 6.4)
- Project: repo tooling (`.claude/hooks/`, `.claude/agents/README.md`, root `INSIGHTS.md`) · Branch: `feature/reviewer-writer-agents` (same branch as `T1`, which is done but not committed)

## 1. Scope

- 1.1 In:
  - the implementer guard blocks the doc-writer's own paths;
  - `readonly_bash` ignores `>` inside single-quoted arguments, and blocks commands that run a string as shell code;
  - guard test cases for all of it;
  - README: implementer Permissions, Guard hook, Rule sources, Known gaps;
  - one root `INSIGHTS.md` entry.
- 1.2 **Executor: the main session**, under the README "Plan file contract" exception (`T1` 6.5). The implementer guard blocks `.claude/hooks/` and `.claude/agents/`. The main session sets `Status: in progress` when it starts, sets each step to `[x]` as soon as its `Check` passes (`[!]` if blocked), and sets `Status: done` once 4.1–4.11 pass. All `Check` commands run from the repo root.
- 1.3 Flow (founder, 2026-11-28):
  1. planner;
  2. main session runs 3.1–3.6;
  3. `test-writer`, on demand: a coverage review of `.claude/hooks/agent-guard.test.sh` against §2 and §3. It reports only, because its guard allows writes only under `backtester/tests/` and `agents/tests/`;
  4. main session runs 3.7 (gap cases);
  5. `plan-verifier`;
  6. `architecture-reviewer`;
  7. `doc-writer`: only if a docs location must change, otherwise it reports "nothing to document";
  8. done.

  Re-plan 2026-11-28: the plan-verifier reported 20 PASS and 0 FAIL. The architecture-reviewer reported two `blocking` regressions against the pre-T2 guard:
  - re-parse forms missing from `re_reparse`;
  - `strip_single_quotes` opening a quote where bash doesn't.

  The flow continues:
  9. main session runs 3.8–3.10;
  10. a fresh `plan-verifier` and `architecture-reviewer` on the T2 change, against the same pre-T2 snapshot;
  11. `doc-writer`;
  12. done (4.7 is the gate).

  Second re-plan 2026-11-28:
  - The plan-verifier reported 0 FAIL. Its two PARTIALs are expected: 3.5 is superseded by 3.9, and the test-writer report was not attached for 3.7. The main session holds that report, and all 25 gap lines were added.
  - The architecture-reviewer reported two `blocking` findings:
    - The quote scan runs on `$stripped`, after the `2>&1`, `2>/dev/null` and `>/dev/null` deletions. A deletion can re-pair a backslash and shift every quote boundary after it.
    - The README's "The allowlist is the guarantee" is false.

  The flow continues:
  13. main session runs 3.11–3.13;
  14. a fresh `plan-verifier`, given the test-writer report from item 3, and a fresh `architecture-reviewer` on the T2 change, against the same pre-T2 snapshot;
  15. `doc-writer`;
  16. done (4.7 is the gate).

  Third re-plan 2026-11-28:
  - The plan-verifier reported 0 FAIL.
  - The architecture-reviewer reported one `blocking` finding: a function definition passes the first-word check. `grep () ( trap 'echo x > f' EXIT ); grep` exits 0 now and exited 2 before T2, for all four read-only roles.
  - Unverified: the space replacement reopens `r2>&1m x`.
  - Not yet in Known gaps: `rg --pre` runs a program.

  The flow continues:
  17. main session runs 3.14–3.16;
  18. a fresh `plan-verifier`, given the test-writer report, and a fresh `architecture-reviewer` on the T2 change, against the same pre-T2 snapshot;
  19. `doc-writer`;
  20. done (4.7 is the gate), or the stop rule in 6.8 applies.
- 1.4 Out:
  - changes to agent prompts: no prompt describes the redirect workaround, checked with `grep -n -i 'rewrit\|without it' .claude/agents/*.md`, which hits only the README Known-gaps line;
  - project READMEs (`backtester/README.md`, `agents/README.md`): they stay writable by the implementer, which creates them with the skeleton (`CLAUDE.md` "Read when"). The founder decision names only `docs/dev/architecture.md` and `docs/guides/`;
  - a full shell parser, and inline interpreters that write files without `>` (e.g. `python3 -c 'open(...)'`). The guard is a net, not a sandbox → 7.1;
  - a guard role for the researcher, and `settings.json` deny rules (README Known gaps);
  - commit and merge: the founder's call.

## 2. Constraints

- 2.1 Only the doc-writer writes `docs/dev/architecture.md` and `docs/guides/`, matching "Written by the `doc-writer` agent" in the docs layout — source: founder decision 2026-11-28; `docs/README.md:14-15`; `ADR-0006`.
- 2.2 `ADR-0006` is accepted and is not rewritten. No new ADR, because this enforces an ownership that §1 already states **[P]** — source: `docs/README.md` §5.1, §5.3.
- 2.3 The redirect check skips single-quoted segments only. Double quotes stay checked, because `"$(cmd > f)"` still runs. Every other read-only regex keeps running on the command without quote stripping — source: founder decision 2026-11-28 (**[P]** fix from the main session).
- 2.4 Read-only roles block any command that re-parses a string as shell code. Without this, quote stripping opens a hole — source: founder decision 2026-11-28.
- 2.5 Keep every regex in a variable; never a bare literal inside `[[ ]]` — source: `INSIGHTS.md:26`; `.claude/hooks/agent-guard.sh:22`.
- 2.6 Every guard change adds an allow or block case and runs `bash .claude/hooks/agent-guard.test.sh` — source: `.claude/agents/README.md` "Changing an agent" (line 223), "Guard hook".
- 2.7 Guard Bash checks are best-effort pattern matches and not a sandbox. Prefer a false block over a false allow — source: `.claude/hooks/agent-guard.sh:5-6`; README "Guard hook".
- 2.8 Write test-case lines whose argument contains a single quote with a double-quoted argument (`expect planner 0 Bash "grep -q 'a>b' f"`) — source: existing case format, `.claude/hooks/agent-guard.test.sh:4`.
- 2.9 Checks avoid `>` and the re-parse forms, so they also pass the planner's guard as it is today — source: coordinator brief.
- 2.10 Never commit or push — source: `CLAUDE.md` Rules.
- 2.11 Minimal first; extras go to §7 — source: founder feedback 2026-11-25.
- 2.12 Quote stripping for the `>` check is an allowlist; the default is the pre-T2 strict check. A blocklist of re-parse forms can't be complete, so `re_reparse` stays only as an extra layer, and the README must not call it a guarantee — source: architecture-reviewer findings 1–2 (re-plan brief 2026-11-28); main-session **[P]** fix; refinements in 6.5.
- 2.13 Every probe the reviewer reported, including the two unverified ones, becomes a `→ 2` case for the planner and the architecture-reviewer, the two roles it tested. These allow cases stay at 0: the four-role `grep -q 'guides/<audience>-<slug>.md'`, `grep -n 'a > b' f` and `awk '/^## A/,/^## B/' f` — source: re-plan brief 2026-11-28; 2.6.
- 2.14 README, Rule sources and INSIGHTS text claim no more than the guard does. No text calls any part of the guard a "guarantee" — source: re-plan brief 2026-11-28; second-review finding 2; 2.7.
- 2.15 The quote scan and `quote_strip_safe` read the original command (`$cmd`). Text is deleted only after the scan, from its output, and nothing is deleted before it. A backslash anywhere in the raw command turns quote stripping off. That prefers a false block, per 2.7: a backslash is the only scanner state a deletion can re-pair — source: architecture-reviewer second-review finding 1 (brief 2026-11-28); main-session **[P]** fix; refinements in 6.7.
- 2.16 Ignore `>` inside single quotes only for a single simple command. The raw `$cmd` must contain no backslash. Its single-quote-stripped form must match one whole-line regex: an allowlisted command word, then arguments drawn only from `[A-Za-z0-9_./=:,%@+-]`, separated by literal spaces (no tab, newline or `[[:space:]]`). Everything else gets the strict pre-T2 redirect check. Accepted false blocks: pipes, `&&`, `;`, `2>&1`, `!`, globs and tabs next to a quoted `>` — source: architecture-reviewer third-review finding (brief 2026-11-28); main-session **[P]** rule; 2.7.
- 2.17 Run the null-redirect-sensitive checks on both forms of the command: null redirects deleted (pre-T2) and replaced with a space (3.11). Block if either form matches. The checks are `re_redirect` (on the strict path), `re_mutating`, `re_git_write`, `re_uv_write`, `re_reparse` and `re_ops` — source: third-review unverified finding (`r2>&1m x`); second-review payload `echo a-2>&1>f`; brief 2026-11-28.

## 3. Steps

### 3.1 [x] Block the doc-writer's paths for the implementer
- Files: `.claude/hooks/agent-guard.sh` (change), `.claude/hooks/agent-guard.test.sh` (change)
- Area: guard hook
- Skills: `comment-slop` (on changed comments)
- Do: add `docs/dev/architecture\.md$` and `docs/guides/` as alternatives inside `re_impl_protected` (`agent-guard.sh:32`). Add cases under `# implementer`: Write `docs/dev/architecture.md` → 2, Edit `docs/dev/architecture.md` → 2, Write `docs/guides/trader-run-backtest.md` → 2, Edit `docs/guides/sub/x.md` → 2, Write `backtester/README.md` → 0. The doc-writer cases (`agent-guard.test.sh:106-108`) still expect 0.
- Check: `bash -n .claude/hooks/agent-guard.sh && bash .claude/hooks/agent-guard.test.sh && test "$(grep -cE '^expect implementer 2 (Write|Edit) .docs/(dev/architecture|guides/)' .claude/hooks/agent-guard.test.sh)" -ge 4`
- Depends on: —

### 3.2 [x] Block commands that re-parse a string as shell code in read-only Bash
- Files: `.claude/hooks/agent-guard.sh` (change), `.claude/hooks/agent-guard.test.sh` (change)
- Area: guard hook
- Skills: `comment-slop`
- Do: add `re_reparse` and apply it in `readonly_bash` to the command without quote stripping (after the allowed-command removal). Let `SH = (^|[^[:alnum:]_.-])(ba|z|da|k)?sh` (path prefixes like `/bin/bash` still match; `deploy.sh` does not). Alternatives:
  - `SH` then options, then a `-…c` option: `bash -c`, `bash -xc`, `bash --norc -c`;
  - `SH` then options only, followed by the end, `|`, `;`, `&`, `<` or `)`: a shell that reads stdin, a here-string or a process substitution;
  - `\beval([[:space:]]|$)`, `\bsource\b`, and `.` used as a command at the start or after `;`, `&` or `|`;
  - `\bxargs\b[^|;&]*` followed by `SH`;
  - `\bwatch\b`;
  - `\bgit[[:space:]]+(-c|--config-env)`.

  New test section `# readonly_bash: commands that re-parse a string as shell code`, ended by a blank line, with at least 18 cases:
  - planner → 2: `bash -c ls`, `sh -c ls`, `/bin/zsh -c ls`, `bash -xc ls`, `bash --norc -c ls`, `ls | bash`, `ls | sh -s`, `bash -`, `bash < f`, `bash <(ls)`, `eval ls`, `source f`, `cd x && . f`, `find . -exec sh -c ls \;`, `ls | xargs bash`, `watch ls`, `git -c alias.x=!ls x`, and `grep -n eval f` (a pinned false positive);
  - planner → 0: `bash -n .claude/hooks/agent-guard.sh`, `bash .claude/hooks/agent-guard.test.sh`, `ls | xargs grep -l x`, `grep -rn evaluate f`, `ls .`;
  - one blocked case each for `plan-verifier`, `architecture-reviewer` and `doc-writer`: `bash -c ls` → 2;
  - plan-verifier: `uv run pytest && bash -c ls` → 2.
- Check: `bash -n .claude/hooks/agent-guard.sh && bash .claude/hooks/agent-guard.test.sh && test "$(sed -n '/^# readonly_bash: commands that re-parse/,/^$/p' .claude/hooks/agent-guard.test.sh | grep -c '^expect')" -ge 18`
- Depends on: —

### 3.3 [x] Ignore `>` inside single quotes in the read-only redirect check
- Files: `.claude/hooks/agent-guard.sh` (change), `.claude/hooks/agent-guard.test.sh` (change)
- Area: guard hook
- Skills: `comment-slop`
- Do:
  - Add `strip_single_quotes <text>`, a character scan with three states:
    - unquoted: a backslash keeps itself and the next character; `'` starts a single-quoted segment; `"` starts a double-quoted one;
    - single-quoted: characters are dropped and the closed segment becomes one space;
    - double-quoted: kept unchanged; backslash escapes; `'` is literal.

    If a single quote is never closed, it returns the input unchanged.
  - In `readonly_bash`, run `re_redirect` on `strip_single_quotes "$stripped"`, except when the command contains `$'` or matches `re_inline_interp='(^|[^[:alnum:]_.-])(g?awk|perl|python3?|ruby|node)\b'` (their programs have their own `>`). In those cases, run it on `$stripped` as today. All other regexes stay on `$stripped` (2.3).
  - New test section `# readonly_bash: quotes and redirects`, ended by a blank line, with at least 12 cases:
    - → 0: planner, plan-verifier, architecture-reviewer and doc-writer each run `grep -q 'guides/<audience>-<slug>.md' docs/README.md`; planner `grep -n 'a > b' f`; planner `awk '/^## A/,/^## B/' f`;
    - → 2, planner: `echo 'x' > f`, `grep -n "a>b" f`, `echo "it's" > f "x'y"`, `echo $'a\'b' > f`, `echo 'open > f`, `awk '{print > "f"}' x`, `python3 -c 'import os; os.system("ls > f")'`, and the unquoted command substitution `` echo `cat 'x'` > f ``;
    - existing cases (e.g. `uv run lint-imports > out.txt` → 2) stay unchanged.
- Check: `bash -n .claude/hooks/agent-guard.sh && bash .claude/hooks/agent-guard.test.sh && test "$(sed -n '/^# readonly_bash: quotes and redirects/,/^$/p' .claude/hooks/agent-guard.test.sh | grep -c '^expect')" -ge 12`
- Depends on: 3.2 (the re-parse block lands before quote stripping opens the hole)

### 3.4 [x] Record doc-writer path ownership in the README
- Files: `.claude/agents/README.md` (change)
- Area: agent config docs
- Skills: —
- Do:
  - In the `### implementer` Permissions write list, add `docs/dev/architecture.md` and `docs/guides/`.
  - Delete the Known-gaps line that starts "The implementer guard does not block the doc-writer's paths".
  - Add a Rule sources row: `| Only the doc-writer writes `docs/dev/architecture.md` and `docs/guides/`; the implementer guard blocks them | implementer, doc-writer | Founder's decision (2026-11-28); docs conventions §1 ("Written by the `doc-writer` agent"); `ADR-0006` |`.
- Check: `f=.claude/agents/README.md; sed -n '/^### implementer/,/^### test-writer/p' $f | grep -q 'docs/dev/architecture.md' && sed -n '/^### implementer/,/^### test-writer/p' $f | grep -q 'docs/guides/' && ! grep -q 'implementer guard does not block the doc-writer' $f && grep -qE '^\| Only the doc-writer writes .docs/dev/architecture.md.' $f`
- Depends on: 3.1

### 3.5 [x] Add the quoting finding to root INSIGHTS.md
- Files: `INSIGHTS.md` (change)
- Area: repo tooling
- Skills: `engineering-insights`
- Do: append one Tool & Library Notes bullet. In a regex-based read-only Bash guard, strip only single-quoted segments before the `>` check. Double quotes still run `$(…)`, and `$'…'`, awk, perl and python have their own `>`. Stripping is safe only together with a block on re-parse forms (`sh -c`, piping to a shell, `eval`, `source`, `xargs sh`, `watch`, `git -c`). Ref: `.claude/hooks/agent-guard.sh` (`strip_single_quotes`, `re_reparse`).
- Check: `grep -qE '^- \*\*2026-[0-9]{2}-[0-9]{2}\*\*: .*single-quoted.*re-parse' INSIGHTS.md && test "$(git diff --numstat -- INSIGHTS.md | cut -f2)" -le 1`
- Depends on: 3.3

### 3.6 [x] Update the README guard section, Known gaps and Rule sources for read-only Bash
- Files: `.claude/agents/README.md` (change)
- Area: agent config docs
- Skills: —
- Do:
  - "Guard hook": add one bullet. `readonly_bash` ignores `>` inside single quotes, but not inside double quotes or `$'…'`, and not when the command runs awk, perl, python, ruby or node. It blocks commands that run a string as shell code: a shell with `-c` or reading stdin, `eval`, `source` or `.`, `xargs` with a shell, `watch`, `git -c`.
  - Known gaps: delete the line that starts "Read-only Bash treats any". Add **[P]** this line instead: "Read-only Bash still treats `>` inside double quotes as a redirect and blocks words such as `rm`, `eval` or `bash -c` even inside quotes; inline interpreters (`python3 -c`) can still write files without `>`."
  - Rule sources: add `| Read-only Bash: `>` inside single quotes is not a redirect; commands that re-parse a string as shell code are blocked | planner, plan-verifier, architecture-reviewer, doc-writer | Founder's decision (2026-11-28); root `INSIGHTS.md` Tool & Library Notes (T2) |`.
- Check: `f=.claude/agents/README.md; ! grep -q 'Read-only Bash treats any' $f && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'single quotes' && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'xargs' && grep -qE '^\| Read-only Bash: .*single quotes.*Founder.s decision \(2026-11-28\)' $f && grep -q 'still treats' $f`
- Depends on: 3.3, 3.5

### 3.7 [x] Close the gaps from the test-writer's coverage review
- Files: `.claude/hooks/agent-guard.test.sh` (change, only if the report lists gaps)
- Area: guard hook
- Skills: —
- Do: for each `gap` row in the test-writer report, add one `expect` case in the matching section. If a gap shows a guard defect, mark this step `[!]` and re-plan; don't change the guard here. If there are no gaps, mark `[x]` and note "no gaps" in the T2 hand-off.
- Check: `bash .claude/hooks/agent-guard.test.sh`
- Depends on: 3.1–3.3; the test-writer run (1.3 item 3)

### 3.8 [x] Strip single quotes for the `>` check only on an allowlist
- Files: `.claude/hooks/agent-guard.sh` (change), `.claude/hooks/agent-guard.test.sh` (change)
- Area: guard hook
- Skills: `comment-slop`
- Do:
  - In `strip_single_quotes`, replace each closed single-quoted segment with `_` instead of a space. A quoted first word (`'eval' grep …`) then can't vanish and expose the next word.
  - Add `quote_strip_safe <raw> <stripped>`. It returns 0 only when all of these hold; otherwise `readonly_bash` runs `re_redirect` on the unstripped `$stripped`, as before T2:
    1. `<raw>` contains no newline or CR, `$(`, `${`, backtick, `<<`, `<(`, `>(` or `$'`;
    2. `<stripped>` contains no `#` and no `"`;
    3. split `<stripped>` on every run of `|`, `&` and `;`. Skip empty segments; drop a leading `!`. Each segment's first word must be one of `grep`, `egrep`, `fgrep`, `rg`, `ls`, `cat`, `head`, `tail`, `wc`, `cut`, `uniq`, `tr`, `test`, `[`, `cd`, or `git` followed by `log`, `show`, `diff`, `status`, `blame`, `rev-list`, `merge-base`, or `branch --show-current`.

    `sed`, `git grep`, `find`, `xargs`, `awk`, `sort`, `env`, `ssh`, `make` and every interpreter are excluded (6.5).
  - Delete `re_inline_interp` and its branch; the allowlist covers it. Keep `re_reparse` and its comment, reworded to "extra layer; the allowlist is what makes quote stripping safe" (2.12).
  - Tests: in `# readonly_bash: quotes and redirects`, change the expected exit from 0 to 2 for `grep "a\"b" 'x > y'`, `grep "it's" 'a > b'` and `grep 'a'"b"'c > d' f`, because they contain `"`. All other existing cases keep their value.
  - Add a section `# readonly_bash: quote-stripping allowlist`, ended by a blank line. Write newline cases as `$'…'` arguments.
    - → 2 for both `planner` and `architecture-reviewer`:
      - `trap 'echo x > f' EXIT`
      - `a='z[$(echo y > f)]'; echo $((a))`
      - `script -qc 'echo x > f' /dev/null`
      - `flock /tmp/lk -c 'echo x > f'`
      - `ssh localhost 'echo x > f'`
      - `make --eval='$(shell echo x > f)' -n`
      - `git ls-remote --upload-pack='echo x > f' .`
      - `man -P 'echo x > f' ls`
      - the comment probe (`ls # '` ⏎ `echo x > f #'`)
      - the heredoc probe (`cat <<E` ⏎ `'` ⏎ `E` ⏎ `echo x > f; cat <<E` ⏎ `'` ⏎ `E`)
      - `echo "$(echo "'" > f "'")"`
    - → 2 for `planner`:
      - `'eval' grep 'x > f'`
      - `ls & trap 'echo x > f' EXIT`
      - `cat <(trap 'echo x > f' EXIT)`
      - `git grep -O'echo x > f' x`
      - `sed -n '1e echo x > f' f`
      - `grep 'x > y' f # c`
      - `grep -n "a" 'x > y'`
      - `test -v 'a[$(echo x > f)]'`
      - `grep ${a:-'x > y'} f`
    - → 0 for `planner`:
      - `grep 'a > b' node.txt`
      - `git log --format='%h > %s' -1`
      - `! grep -q 'x > y' f`
      - `cd docs && grep -n 'a > b' README.md`
      - `grep -n 'a > b' f | wc -l`
- Check: `bash -n .claude/hooks/agent-guard.sh && bash .claude/hooks/agent-guard.test.sh && ! grep -q 're_inline_interp' .claude/hooks/agent-guard.sh && grep -q 'quote_strip_safe' .claude/hooks/agent-guard.sh && test "$(sed -n '/^# readonly_bash: quote-stripping allowlist/,/^$/p' .claude/hooks/agent-guard.test.sh | grep -c '^expect')" -ge 36`
- Depends on: 3.3

### 3.9 [x] Correct the T2 INSIGHTS entry in place
- Files: `INSIGHTS.md` (change: the T2 Tool & Library Notes entry only)
- Area: repo tooling
- Skills: `engineering-insights`
- Do: rewrite the uncommitted T2 entry written in 3.5; earlier entries stay untouched (6.6). New content:
  - in a regex-based read-only Bash guard, a blocklist of re-parse forms is never complete. The T2 review bypassed it with `trap`, `script -c`, `flock -c`, `ssh`, `make --eval`, arithmetic on array subscripts, and comments or heredocs that open quotes a scanner can't see;
  - strip single quotes before the `>` check only on an allowlist: no newline, `$(`, `${`, backtick, `<<`, `<(`, `>(` or `$'`; no `#` or `"` outside single quotes; every `|`/`&`/`;` segment starts with an allowlisted read-only command. Leave out `sed` (`e` runs a shell) and `git grep` (`-O` runs a pager);
  - `Why:` a quote scanner can't see bash's own parsing;
  - `Ref: .claude/hooks/agent-guard.sh:<line of quote_strip_safe>`, with a real line number.
- Check: `grep -qE '^- \*\*2026-[0-9]{2}-[0-9]{2}\*\*: .*allowlist.*Ref: .\.claude/hooks/agent-guard\.sh:[0-9]+' INSIGHTS.md && ! grep -q 'Stripping is safe only together with' INSIGHTS.md && test "$(git diff --numstat -- INSIGHTS.md | cut -f2)" -le 1`
- Depends on: 3.8

### 3.10 [x] Make the README guard text match the allowlist
- Files: `.claude/agents/README.md` (change)
- Area: agent config docs
- Skills: —
- Do:
  - **Guard hook:** replace the `readonly_bash` quoting bullet. It now says that `>` inside single quotes is ignored only when the line passes the allowlist (conditions 1–3 of 3.8, in short form), that otherwise any `>` blocks the call, and that the re-parse blocklist is an extra layer, not the guarantee.
  - **Rule sources:** reword the T2 row to `| Read-only Bash: `>` inside single quotes is ignored only for allowlisted read-only commands with no nested quoting, substitution, heredoc or comment; re-parse forms are blocked as an extra layer | planner, plan-verifier, architecture-reviewer, doc-writer | Founder's decision (2026-11-28); architecture review of T2 (bypass probes); root `INSIGHTS.md` Tool & Library Notes (T2) |`.
  - **Known gaps:** replace the T2 line with two sentences. First: outside the allowlist, any `>` blocks the call, even inside quotes (e.g. `grep "a>b" f`, `awk '/x>1/' f`), and words such as `rm`, `eval` or `bash -c` block even inside quotes. Second: the allowlist governs only the `>` check, so `python3 -c`, `sort -o`, `uniq in out`, `find -fprint` and `git log --output` can still write files without `>`. Drop the `node.txt`/`perl.log` sentence: with the interpreter regex gone, it no longer applies (case `grep 'a > b' node.txt` → 0).
- Check: `f=.claude/agents/README.md; sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'allowlist' && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'extra layer' && ! grep -q 'node.txt' $f && ! grep -q 'not when the command runs awk' $f && grep -qE '^\| Read-only Bash: .*allowlisted read-only commands' $f && sed -n '/^## Known gaps/,/^## Changing/p' $f | grep -q 'governs only'`
- Depends on: 3.8, 3.9

### 3.11 [x] Run the quote scan on the original command and reject backslashes
- Files: `.claude/hooks/agent-guard.sh` (change), `.claude/hooks/agent-guard.test.sh` (change)
- Area: guard hook
- Skills: `comment-slop`
- Do:
  - Add `drop_null_redirects <text>`, which prints the text with every `2>&1`, `2>/dev/null` and `>/dev/null` replaced by one space. Replacing with a space instead of deleting stops neighbours joining: `a-2>&1>f` no longer becomes `a->f` (6.7).
  - In `readonly_bash`, build the redirect text in this order:
    1. `quoted="$(drop_null_redirects "$(strip_single_quotes "$cmd")")"`;
    2. `plain="$(drop_null_redirects "$cmd")"`;
    3. if `quote_strip_safe "$cmd" "$quoted"` holds, `redirect_text=$quoted`, else `redirect_text=$plain`;
    4. remove the `allowed_re` matches from `redirect_text` (same loop as for `$stripped`);
    5. run `re_redirect` on `redirect_text`.

    `$stripped` is still built for `re_reparse`, `re_mutating`, `re_git_write`, `re_uv_write` and `re_ops`, from `drop_null_redirects "$cmd"` plus the allowed-command removal.
  - In `quote_strip_safe`, add a backslash to the raw-text exclusions. Run the `#`/`"` and segment checks on `<quoted>`, which already has the null redirects removed, so `2>&1` no longer splits a segment at `&`.
  - Reword the `re_reparse` and `quote_strip_safe` comments to drop "guarantee" and "what makes quote stripping safe". Say instead that the allowlist decides whether single quotes count, and that the guard stays a best-effort net.
  - Tests: change `grep \'a 'x > y'` (now `agent-guard.test.sh:182`) from 0 to 2, because it contains a backslash. All other existing cases keep their value.
  - Add a section `# readonly_bash: quote scan on the original command`, ended by a blank line, with at least 11 cases:
    - `grep \>/dev/null'A'> f '\>/dev/null'` → 2 for `planner`, `plan-verifier`, `architecture-reviewer` and `doc-writer`;
    - `cat CLAUDE.md \>/dev/null'A'> CLAUDE.md '\>/dev/null'` → 2 for `planner`;
    - `git log -1 \>/dev/null'A'> f '\>/dev/null'` → 2 for `architecture-reviewer`;
    - `grep 'a' f | cat \>/dev/null'A'> f '\>/dev/null'` → 2 for `planner`;
    - `head -1 \2>&1'A'> f '\2>&1'` → 2 for `doc-writer`;
    - `echo a-2>&1>f` → 2 for `planner`;
    - `grep 'a > b' f 2>&1 | head -1` → 0 for `planner`;
    - `cd backtester && uv run --locked pytest -q 2>&1 | tail -5` → 0 for `plan-verifier`.
- Check: `bash -n .claude/hooks/agent-guard.sh && bash .claude/hooks/agent-guard.test.sh && grep -qF 'strip_single_quotes "$cmd"' .claude/hooks/agent-guard.sh && grep -q 'drop_null_redirects' .claude/hooks/agent-guard.sh && ! grep -qi 'guarantee' .claude/hooks/agent-guard.sh && test "$(sed -n '/^# readonly_bash: quote scan on the original command/,/^$/p' .claude/hooks/agent-guard.test.sh | grep -c '^expect')" -ge 11`
- Depends on: 3.8

### 3.12 [x] Update the T2 INSIGHTS entry in place
- Files: `INSIGHTS.md` (change: the T2 Tool & Library Notes entry only)
- Area: repo tooling
- Skills: `engineering-insights`
- Do: as in 3.9 and 6.6, edit only the uncommitted T2 entry. Add that the quote scan and allowlist must read the original command, before any text is deleted, and that a backslash anywhere turns quote stripping off. The reason: deleting `>/dev/null` or `2>&1` next to a backslash re-pairs the escape and shifts every quote boundary after it, e.g. `grep \>/dev/null'A'> f '\>/dev/null'`. Set the `Ref:` line number to the line that defines `quote_strip_safe()` after 3.11.
- Check: `grep 'allowlist' INSIGHTS.md | grep -q 'original command' && grep 'allowlist' INSIGHTS.md | grep -q 'backslash' && n="$(grep 'allowlist' INSIGHTS.md | grep -oE 'agent-guard\.sh:[0-9]+' | tail -1 | cut -d: -f2)" && sed -n "${n}p" .claude/hooks/agent-guard.sh | grep -q '^quote_strip_safe()' && test "$(git diff --numstat -- INSIGHTS.md | cut -f2)" -le 1`
- Depends on: 3.11

### 3.13 [x] Remove the "guarantee" claim from the README
- Files: `.claude/agents/README.md` (change)
- Area: agent config docs
- Skills: —
- Do:
  - **Guard hook bullet** (line 128): delete "The allowlist is the guarantee." Add that the scan reads the original command and that any backslash turns quote stripping off. Then: the allowlist decides whether `>` inside single quotes counts; the re-parse blocklist is an extra layer; the guard as a whole stays a best-effort net, not a sandbox (2.7).
  - **Rule sources row** (line 176): add "no backslash, scan on the original command".
  - **Known gaps:** add "a backslash anywhere" to the cases where any `>` blocks the call.
- Check: `f=.claude/agents/README.md; ! grep -qi 'guarantee' $f && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'original command' && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'backslash' && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'best-effort' && grep -qE '^\| Read-only Bash: .*backslash' $f && sed -n '/^## Known gaps/,/^## Changing/p' $f | grep -q 'backslash'`
- Depends on: 3.11

### 3.14 [x] Replace the segment allowlist with a single-command rule, and check both null-redirect forms
- Files: `.claude/hooks/agent-guard.sh` (change), `.claude/hooks/agent-guard.test.sh` (change)
- Area: guard hook
- Skills: `comment-slop`
- Do:
  - Delete `re_safe_first` and the segment loop in `quote_strip_safe`.
  - Add `re_quote_simple='^ *(grep|egrep|fgrep|ls|cat|head|tail|wc|cut|uniq|tr|git +(log|show|diff|status|blame|rev-list|merge-base))( +[A-Za-z0-9_./=:,%@+-]+)* *$'`. It uses literal spaces only, no `[[:space:]]`, because `[[:space:]]` matches newline, which separates commands.
  - Rewrite `quote_strip_safe <raw>` to return 0 only when `<raw>` has no backslash and `strip_single_quotes "<raw>"` matches `re_quote_simple`. An unclosed quote leaves the `'` in place, so the match fails. Keep the function name, because the INSIGHTS `Ref` points at it.
  - In `readonly_bash`, build `del` (null redirects deleted, as pre-T2) and `spc` (`drop_null_redirects`, as now), and remove the `allowed_re` matches from both.
    - Run `re_reparse`, `re_mutating`, `re_git_write`, `re_uv_write` and `re_ops` on each form, and block if either matches.
    - Run the `re_redirect` check on `del` and `spc` unless `quote_strip_safe "$cmd"` holds. When it holds, the stripped text cannot contain `>`, so the check is skipped.

    Drop the `quoted` variable.
  - Comments: say the rule allows exactly one simple allowlisted command with plain arguments, that `re_reparse` is an extra layer, and that the guard stays a best-effort net. Don't use the word "guarantee".
  - Tests: change these existing cases from 0 to 2, because each contains `!`, `&&`, `|` or `2>&1`:
    - `! grep -q 'x > y' f` (`agent-guard.test.sh:229`);
    - `cd docs && grep -n 'a > b' README.md` (`:230`);
    - `grep -n 'a > b' f | wc -l` (`:231`);
    - `grep 'a > b' f 2>&1 | head -1` (`:243`).

    These stay 0, because they are single simple commands:
    - the four-role `grep -q 'guides/<audience>-<slug>.md' docs/README.md`;
    - `grep -n 'a > b' f`;
    - `grep 'a > b' node.txt`;
    - `git log --format='%h > %s' -1`.

    Cases without a quoted `>` (e.g. `cd backtester && uv run --locked pytest -q 2>&1 | tail -5`, `awk '/^## A/,/^## B/' f`) stay as they are.
  - Add a section `# readonly_bash: single-command quote rule`, ended by a blank line, with at least 18 cases:
    - `grep () ( trap 'echo x > f' EXIT ); grep` → 2 for `planner`, `plan-verifier`, `architecture-reviewer` and `doc-writer`;
    - → 2 for `planner`:
      - `ls () ( trap 'echo x > f' EXIT ) && ls`
      - `cat () ( trap 'echo x > f' EXIT ) | cat`
      - `[ () ( trap 'echo x > f' EXIT ); [ 1 ]`
      - `cd () ( trap 'echo x > f' EXIT ); cd`
      - `test () ( ssh localhost 'echo x > f' ) || test`
      - `r2>&1m x`
      - `git a2>&1dd x`
      - the newline probe `$'grep a\ntrap \'echo x > f\' EXIT'`
      - the tab probe `$'grep\t\'a > b\' f'` (a pinned false block)
      - `grep 'a > b' f*`
      - `rg 'a > b' f`
      - `test 'a > b'`
    - → 0 for `planner`: `  grep -n 'a > b' f` (leading spaces) and `grep -n 'a > b' f  ` (trailing spaces).
- Check: `f=.claude/hooks/agent-guard.sh; bash -n $f && bash .claude/hooks/agent-guard.test.sh && ! grep -q 're_safe_first' $f && ! grep -qF 'read -r seg' $f && grep -qF '[A-Za-z0-9_./=:,%@+-]' $f && ! grep -E '^re_quote_simple=' $f | grep -q 'space' && ! grep -qi 'guarantee' $f && test "$(sed -n '/^# readonly_bash: single-command quote rule/,/^$/p' .claude/hooks/agent-guard.test.sh | grep -c '^expect')" -ge 18`
- Depends on: 3.11

### 3.15 [x] Update the T2 INSIGHTS entry in place for the single-command rule
- Files: `INSIGHTS.md` (change: the T2 Tool & Library Notes entry only)
- Area: repo tooling
- Skills: `engineering-insights`
- Do: as in 3.9, 3.12 and 6.6, edit only the uncommitted T2 entry.
  - Replace the segment-allowlist description with the 2.16 rule. Keep the facts: the scan reads the original command, and a backslash turns stripping off. Add the 2.17 double null-redirect check.
  - Why: per-segment first-word checks lost to function definitions (`grep () ( trap … ); grep`), so only a whole-line regex over a single simple command is easy to audit.
  - Set `Ref:` to the line that defines `quote_strip_safe()`.
- Check: `grep -qF 'single simple command' INSIGHTS.md && ! grep -qF 'segment starts with an allowlisted' INSIGHTS.md && n="$(grep -F 'single simple command' INSIGHTS.md | grep -oE 'agent-guard\.sh:[0-9]+' | tail -1 | cut -d: -f2)" && sed -n "${n}p" .claude/hooks/agent-guard.sh | grep -q '^quote_strip_safe()' && test "$(git diff --numstat -- INSIGHTS.md | cut -f2)" -le 1`
- Depends on: 3.14

### 3.16 [x] Describe the single-command rule exactly in the README
- Files: `.claude/agents/README.md` (change)
- Area: agent config docs
- Skills: —
- Do:
  - **Guard hook bullet:** replace the `readonly_bash` quoting bullet with the 2.16 rule:
    - the exact command words;
    - the exact argument characters;
    - literal spaces only;
    - no backslash;
    - everything else gets the strict check;
    - plus 2.17, both null-redirect forms;
    - plus `re_reparse` as an extra layer, and the guard as a best-effort net.
  - **Rule sources row:** reword it to `| Read-only Bash: `>` inside single quotes is ignored only for a single simple allowlisted command with plain arguments and no backslash; null-redirect forms are checked both deleted and space-replaced; re-parse forms are blocked as an extra layer | planner, plan-verifier, architecture-reviewer, doc-writer | Founder's decision (2026-11-28); architecture reviews of T2 (bypass probes); root `INSIGHTS.md` Tool & Library Notes (T2) |`.
  - **Known gaps:** rewrite the T2 line in three parts:
    - **false blocks:** any quoted `>` next to a pipe, `&&`, `;`, `!`, `2>&1`, a glob, a tab, a backslash or a double quote, or in a command outside the allowlist;
    - **writes without `>`:** `rg --pre <program>` runs a program; `uniq in out`; `git log/diff/show --output`; `sort -o`; `find -fprint`; `sed -n 'w f'`; `python3 -c`;
    - **word matches:** `rm`, `eval` and `bash -c` still block even inside quotes.
- Check: `f=.claude/agents/README.md; ! grep -qi 'guarantee' $f && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -qF 'single simple' && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -qF '[A-Za-z0-9_./=:,%@+-]' && sed -n '/^## Guard hook/,/^## Rule sources/p' $f | grep -q 'best-effort' && grep -qE '^\| Read-only Bash: .*single simple allowlisted command' $f && sed -n '/^## Known gaps/,/^## Changing/p' $f | grep -qF 'rg --pre' && sed -n '/^## Known gaps/,/^## Changing/p' $f | grep -qF 'sort -o'`
- Depends on: 3.14, 3.15

## 4. Acceptance criteria

- 4.1 The implementer cannot write `docs/dev/architecture.md` or `docs/guides/**`; the doc-writer still can; project READMEs stay writable by the implementer (covers 2.1) — verified by: `bash .claude/hooks/agent-guard.test.sh` (3.1 cases).
- 4.2 `grep -q 'guides/<audience>-<slug>.md' docs/README.md` is allowed for the planner, plan-verifier, architecture-reviewer and doc-writer, while every redirect form in 3.3 is still blocked (covers 2.3) — verified by: `bash .claude/hooks/agent-guard.test.sh` (3.3 section).
- 4.3 Every re-parse form in 3.2 is blocked for all four read-only roles, and `bash -n` and `bash <script>` still work (covers 2.4) — verified by: `bash .claude/hooks/agent-guard.test.sh` (3.2 section).
- 4.4 The full guard suite passes: `bash .claude/hooks/agent-guard.test.sh` exits 0 and prints `0 failed`; `bash -n` passes on both scripts (covers 2.5, 2.6).
- 4.5 The README shows the implementer's new protected paths, the read-only Bash rules, the two new Rule sources rows and no stale Known-gaps lines. After the re-plan, the quoting text describes the allowlist and makes no claim the guard doesn't meet (2.14) — verified by: the 3.4, 3.6 and 3.10 Check commands.
- 4.6 Test-writer coverage review: every item in 2.1, 2.3, 2.4 and every case list in 3.1–3.3 is `covered` after 3.7, or its gap is listed in §7 with the founder's agreement — verified by: inspecting the test-writer report and the 3.7 result.
- 4.7 A fresh `plan-verifier` run on this plan, after 3.14–3.16 and given the test-writer report, returns one row per step 3.1–3.16, per 4.x and per cited ID, with no FAIL. 3.5 may be PARTIAL because 3.9 superseded it. A fresh `architecture-reviewer` run on the T2 change, against the same pre-T2 snapshot, returns `No findings. Checked: …`, or findings that each carry a rule ID, `file:line` and evidence, none of them `blocking`. If the blocking finding is a new bypass of the quote rule, the 6.8 stop rule applies — verified by: inspecting both reports.
- 4.8 The doc-writer run reports "nothing to document" or writes only its own paths (`ADR-0006`) — verified by: inspecting its report, and `git status --short` showing no new files outside §3 except doc-writer paths.
- 4.9 No regression against the pre-T2 guard. Every probe from the architecture review (findings 1 and 2, including the two unverified ones) exits 2 for the planner and the architecture-reviewer. The allow cases in 2.13 still exit 0. `re_inline_interp` is gone (covers 2.12, 2.13) — verified by: the 3.8 Check command.
- 4.10 Deleting text can't shift quote boundaries. Every second-review payload exits 2 for the roles in 3.11, and the main payload exits 2 for all four read-only roles. Any backslash turns quote stripping off. `2>&1` and the `/dev/null` redirects next to a quoted `>` don't cause a false block on allowlisted commands. No guard or README text says "guarantee" (covers 2.14, 2.15) — verified by: the 3.11 and 3.13 Check commands.
- 4.11 Single-command rule and double null-redirect check are in place (covers 2.14, 2.16, 2.17):
  - every third-review payload exits 2, the main payload for all four read-only roles;
  - `r2>&1m x` and `git a2>&1dd x` exit 2;
  - the four listed cases flip to 2, and the coordinator's four single-command allow cases stay 0;
  - `re_safe_first` and the segment loop are gone;
  - README and INSIGHTS describe the rule exactly and list `rg --pre` and the other writes without `>`.

  Verified by: the 3.14, 3.15 and 3.16 Check commands.

## 5. Verification

- 5.1 No Python changed; project ruff does not apply. `bash -n .claude/hooks/agent-guard.sh && bash -n .claude/hooks/agent-guard.test.sh`.
- 5.2 `bash .claude/hooks/agent-guard.test.sh`
- 5.3 Scope: `git diff --stat -- .claude/hooks/agent-guard.sh .claude/hooks/agent-guard.test.sh .claude/agents/README.md INSIGHTS.md`. The uncommitted T1 changes on the same branch are expected. `git diff --quiet -- .claude/settings.json .claude/agents/planner.md .claude/agents/implementer.md .claude/agents/plan-verifier.md .claude/agents/architecture-reviewer.md .claude/agents/test-writer.md .claude/agents/doc-writer.md` shows no T2 change. Compare against the pre-T2 snapshot the main session records at start, because T1 is uncommitted.
- 5.4 Every step's `Check` and criteria 4.6–4.11.

## 6. Open questions

- 6.1 Quote handling. The founder's [P] fix ("remove single-quoted segments") is applied with a quote-aware scan, not a `'[^']*'` regex. A regex would wrongly treat `"it's" > f "x'y"` as one single-quoted segment and allow the redirect. Stripping is also skipped for `$'…'` and for awk, perl, python, ruby and node programs, which have their own `>`. **[P]** Accept these two refinements. *Superseded 2026-11-28 by 6.5: the scan is kept, but when it is applied is now decided by an allowlist, and the interpreter exception is removed.*
- 6.2 False positives that remain by design (2.3, 2.7): `grep -n eval f`, `grep 'rm ' f` and `grep "a>b" f` stay blocked for read-only roles; the workaround is a character class (`'ev[a]l'`) or single quotes. **[P]** Accept, and record them in Known gaps (3.6). After 3.8, `>` inside single quotes is also blocked when the line uses a command outside the allowlist (`awk '/x>1/' f`, `sed -n '/a>b/p' f`) or contains any `"` (`grep "it's" 'a > b'`). The workaround is to split the command or use an allowlisted one; recorded in Known gaps (3.10).
- 6.3 Tooling stage in `dev-plan.md` (`T1` 6.4, still open): `T2` uses the same **[P]** `T` IDs.
- 6.4 No ADR for T2. **[P]** None: 2.1 enforces the ownership the docs layout already records, and 2.3–2.4 are guard internals listed in the README Rule sources. Say if `docs/README.md` §5.1 should apply.
- 6.5 Allowlist refinements to the main session's **[P]** fix (2.12), applied in 3.8. **[P]** Accept all of them:
  - **`sed` dropped:** GNU `sed` `e` and `s///e` run a shell command, so `sed -n '1e echo x > f' f` would write.
  - **`git grep` dropped:** `-O` runs a pager command [from memory, unverified].
  - **More raw-text exclusions:** `${`, `<(` and `>(`. A process substitution or a default value can hold a command that the first-word check never sees.
  - **`#` blocked anywhere:** stripped text may contain no `#` at all, not only after whitespace. Bash also starts a comment after `;`, `|` or `&`, and a bare `#` is rare.
  - **Split on single `&` too,** not only `&&`: `ls & trap '…' EXIT` runs in the background and is still a segment.
  - **Placeholder `_`:** a stripped segment becomes `_` instead of a space, so `'eval' grep 'x > f'` can't pass with `grep` as its first word.
  - **`test` and `[` kept:** the subscript-evaluation risk of `test -v 'a[$(…)]'` needs `$(` or a backtick, and condition 1 excludes both from the raw text [from memory, unverified].
  - **`rg` kept:** `--pre` runs a program directly, not through a shell, so a quoted `>` can't become a redirect [from memory, unverified].
- 6.6 Rule tension, not blocking. `engineering-insights` step 5 says "Never reword … existing entries". The re-plan brief says the T2 entry is uncommitted and written in this task, so it may be fixed in place, and the append-only rule covers earlier entries. **[P]** Fix it in place in 3.9 and touch no other entry. Say if a superseding entry with ` (superseded YYYY-MM-DD)` on the old one is preferred. Applies again in 3.12.
- 6.7 Refinements to the main session's second **[P]** fix (2.15), applied in 3.11. **[P]** Accept both:
  - **Spaces, not deletion:** the null-redirect forms become one space instead of being deleted, in both the redirect text and `$stripped`. Deleting joins neighbours, so `echo a-2>&1>f` became `echo a->f`, which `re_redirect` skips because of its `[^-=]` exclusion. That bypass already existed before T2.
  - **Checks:** use `grep -F` for literal patterns that contain `$`. GNU grep treats a mid-pattern `$` as an anchor, so `grep -q 'x "$cmd"'` never matches.
  - **Segment check after the null redirects are removed:** the `#`/`"` and first-word checks run on the scanned text with the null redirects already removed. Otherwise `2>&1` splits at `&` into a segment that starts with `1`, which would block `grep 'a > b' f 2>&1 | head -1`. This is safe because the raw text has no backslash, so the scan is exact before anything is replaced.
- 6.8 **Stop rule** (re-plan brief 2026-11-28). If the next fresh architecture review still finds a bypass of the quote rule, the main session does three things:
  - removes quote stripping entirely (`strip_single_quotes`, `quote_strip_safe`, `re_quote_simple`) and goes back to the strict pre-T2 redirect check;
  - keeps the T2 additions that only block more: the doc-writer paths (3.1), `re_reparse` (3.2), and the double null-redirect check (2.17);
  - reports this to the founder.

  The main session then changes, outside this plan's steps:
  - the README and INSIGHTS text, as a re-plan;
  - the test expectations, under 2.6: the quoted-`>` allow cases become 2.

  **[P]** Record it as a re-plan of T2, with a new step from 3.17, rather than as a new plan.
- 6.9 6.5 and the "Segment check" item in 6.7 are superseded by 2.16 (3.14), because the segment allowlist is removed. The 6.7 "Spaces, not deletion" item still holds, together with deletion (2.17). Refinements to the main session's third **[P]** rule; **[P]** accept all three:
  - **Literal spaces only:** argument separators are literal spaces, not `[[:space:]]`, which also matches newline and would let a second command through (case `$'grep a\ntrap …'`).
  - **`quote_strip_safe` keeps its name:** existing INSIGHTS `Ref`s stay valid.
  - **Redirect check skipped on a pass:** when the rule holds, the stripped text cannot contain `>` by construction, so no `re_redirect` run is needed.

## 7. Later

- 7.1 Inline interpreters that write files without `>` (`python3 -c 'open(…, "w")'`, `perl -e`, `sort -o`, `find -fprint`): block them for read-only roles, or move read-only enforcement to a sandbox or `permissions.deny` (README Known gaps).
- 7.2 Fewer false positives: apply `re_mutating` and `re_reparse` to the single-quote-stripped text when `quote_strip_safe` holds (e.g. `grep -n 'eval' f`), and consider handling double quotes, each with cases.
- 7.4 Writes without `>` by allowlisted commands (`uniq in out`, `git log --output`, `git diff --output`): block these flags or drop the commands from the allowlist (README Known gaps, 3.10).
- 7.3 A guard role for the `researcher`, reusing `readonly_bash` (README Known gaps).
- 7.5 `re_redirect='(^|[^-=])>'` misses `echo x=>f`, which writes `f` (pre-T2 exit 0, current exit 0). This old hole is outside T2's scope (second architecture review). Narrow the exclusion to the `->` and `=>` arrows inside quotes, and add cases.
- 7.6 The implementer guard does not normalise `/./` or `//` in paths, so `docs/./README.md` might slip past `re_impl_protected`. This predates T2 and is unverified (second architecture review). Normalise `rel` or block those segments, the way `re_dotdot` does, and add cases.
- 7.7 Allow a quoted `>` again in pipelines and `&&` chains, but only with a real shell parser behind the guard, not regexes (2.16 accepted false blocks).
