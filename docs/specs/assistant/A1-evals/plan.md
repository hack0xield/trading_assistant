# Plan: A1 behaviour evals

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a1-evals` · Workflow: single-agent · Chunks: 2.1–2.2 opus | 2.3–2.4 | 2.5–2.6 | 2.7 | 2.8

## 1. Constraints

- 1.1 Onion layers with inward imports; `domain` and `app` take time and IDs in — skill `onion-architecture`, `assistant/CLAUDE.md` Conventions
- 1.2 Logs hold no message text; the report goes to stdout only — `assistant/main-spec` 4.8.1, spec 7.3, 9.4
- 1.3 Replies, tool results, judge answers and conversation files are untrusted — spec 9.1–9.4
- 1.4 Never read or edit `deploy/targets/*.env`; change the `.env.example` files — root `CLAUDE.md` Do not touch
- 1.5 Replies stay on Anthropic in production; only the judge may use OpenRouter — D-2, `A0-runtime` AC-34
- 1.6 No new dependency: conversation files and numbers are parsed with the stdlib; the judge reuses the model adapters (founder, planning 2026-12-27)
- 1.7 Tests at the lowest level that proves the criterion; marks `slow`, `docker`, `paid`; never a bare `-m "not slow"` — `assistant/CLAUDE.md`, skill `onion-architecture` Testing
- 1.8 A test that enters the app's lifespan passes a fake `make_calendar` — `assistant/INSIGHTS.md` 2026-12-27
- 1.9 `eval-a` and `eval-b` are permanent, reserved test traders, as `isolation-a` and `isolation-b` are — AC-5, `A0-runtime` AC-42

## 2. Steps

### 2.1 [ ] Match a text's numbers against its sources
- Covers: AC-13, AC-14
- Files: `src/assistant/domain/numbers.py` (new), `tests/test_eval_numbers.py` (new)
- Skills: onion-architecture
- Do: `checked_numbers(text: str) -> list[str]`, the numbers AC-14 leaves checked, as written; `unmatched(text: str, sources: Sequence[Any]) -> list[str]`, those of them that match no source number by AC-13. A source is a text or a JSON value, read through (numbers, and numbers inside strings). A text number with two readings (`1,234`) matches when either does. Expected values by hand.
- Check: `uv run pytest -q tests/test_eval_numbers.py`

### 2.2 [ ] Read conversation files and grade a turn by code
- Covers: AC-3, AC-4, AC-12, AC-15, AC-17, AC-18
- Files: `src/assistant/domain/evals.py` (new), `tests/test_eval_files.py` (new), `tests/test_eval_checks.py` (new)
- Skills: onion-architecture
- Do: `parse_conversation(name: str, text: str) -> Conversation`, raising `ConversationError` whose message names the file and what is wrong (AC-3, AC-4); `Conversation(name, profile: Profile, strategies: tuple[str, ...], turns: tuple[Turn, ...])`, `Turn(message: str, checks: Checks)`. Over a chat's stored `Message`s: `graded_text(replies)` (spec 5 "Checks" preamble: the text the turn's reply and its wake-ups wrote, no report-back), `number_sources(messages, system, trader_context)` (AC-12), `language_ok(text, language)` (AC-15), `check_failures(checks, replies, messages) -> list[str]` (AC-17, `no_numbers` by 2.1's `checked_numbers`), `marker_places(markers, replies) -> list[str]` (AC-18). Each failure names its cause (AC-23).
- Check: `uv run pytest -q tests/test_eval_files.py tests/test_eval_checks.py`

### 2.3 [ ] Give `eval-a`'s calls purpose `eval`
- Covers: AC-10
- Files: `src/assistant/domain/traders.py` (change), `src/assistant/app/chat.py` (change), `tests/test_eval_purpose.py` (new)
- Skills: onion-architecture
- Do: `EVAL_TRADER = "eval-a"` in `domain/traders`; `ChatService` gives every call in that trader's chats, wake-ups included and whatever route started the reply, purpose `eval`, the default model and effort (`A1-settings` AC-28, also for the marks its replies make) and no budget stop or notice (`A1-runtime-limits` D-2, AC-12, spec 6.11). Other traders keep today's behaviour. Changes `A1-autonomous-analysis` AC-10, AC-18 and 7.1 for that trader's chats, by AC-10.
- Check: `uv run pytest -q tests/test_eval_purpose.py tests/test_wake_ups.py tests/test_budget_chat.py`

### 2.4 [ ] Tone judge and its settings
- Covers: AC-16, AC-20, AC-21
- Files: `src/assistant/app/judge.py` (new), `src/assistant/entrypoints/settings.py` (change), `tests/test_judge.py` (new), `tests/test_settings.py` (change)
- Skills: onion-architecture
- Do: `ToneJudge(model: Model, model_id: str, models: Mapping[str, ModelInfo], clock)` with `async judge(tone: str, trader_message: str, text: str) -> JudgeResult(verdict: Literal["pass", "fail"] | None, reason: str, entry: UsageEntry | None)`; the entry has trader `eval-a`, purpose `eval`, and is priced as `A0-runtime` AC-28, AC-29 (no cost: incomplete, spec 6.7). Rubric from AC-16 and the tone line of `instructions/assistant.md`; the graded text in a delimited block (spec 9.1); only a verdict and a one-line reason are taken (spec 9.2). `Settings` gains `eval_judge_provider` (`EVAL_JUDGE_PROVIDER`, `openrouter` when unset), `eval_judge_model` (`EVAL_JUDGE_MODEL`) and `target` (`ASST_TARGET`). The Anthropic adapter sends `trader_context` as a system text block, which must not be empty.
- Check: `uv run pytest -q tests/test_judge.py tests/test_settings.py`

### 2.5 [ ] `asst eval`: set up, send and wait
- Covers: AC-1, AC-2, AC-5, AC-6, AC-7, AC-8, AC-9, AC-19
- Files: `src/assistant/entrypoints/evals.py` (new), `src/assistant/entrypoints/cli.py` (change), `tests/test_eval_run.py` (new)
- Skills: onion-architecture
- Do: `asst eval [--only NAME]`; `async run_evals(...) -> int`, the exit code, takes the store, an `httpx.AsyncClient` to the service, the `Backtester`, the judge or why it can't run (AC-21), the evals folder, `clock` and `sleep`, so tests drive `create_app(model=ScriptedModel(...), backtester=FakeBacktester(...))` on one event loop through `httpx.ASGITransport`. Traders by store, then an HTTP login as `eval-a`, as `entrypoints/isolation.py` does. Run lock: a file lock beside the store (AC-9). AC-7 by polling the store (`held_open`, `assistant/INSIGHTS.md` 2026-12-27) and `Backtester.job`, the end state seen on two polls in a row. On a timeout (AC-8) stop the reply and cancel the chat's waiting marks through their routes (`A1-autonomous-analysis` AC-16, AC-28). Evals folder: `/app/evals` in the image, `assistant/evals` in a checkout, as `FILES` in `entrypoints/api.py`. AC-2 and AC-4 exit 2 before any model call.
- Check: `uv run pytest -q tests/test_eval_run.py`

### 2.6 [ ] Grade, report and exit
- Covers: AC-11, AC-22, AC-23, AC-24, AC-25
- Files: `src/assistant/entrypoints/evals.py` (change), `tests/test_eval_report.py` (new)
- Skills: onion-architecture
- Do: grade each ended turn with 2.2's checks and 2.4's judge, and store the judge's ledger entry (AC-10). Run cost and the count of unknown costs from the ledger of `eval-a`, purpose `eval`, since the run started (AC-11, AC-24, spec 6.7). First line by AC-22 (target from `Settings.target`, effort from the catalogue's default). Exit code by AC-25.
- Check: `uv run pytest -q tests/test_eval_report.py`

### 2.7 [ ] Image, target settings and the agent rule
- Covers: AC-20, AC-27, AC-28
- Files: `asst.sh` (change), `Dockerfile` (change), `.dockerignore` (change), `compose.yaml` (change), `deploy/targets/local.env.example` (change), `deploy/targets/server.env.example` (change), `tests/scripts.py` (change), `tests/test_target_file.py` (change), `tests/test_asst_script.py` (change), `tests/test_deploy_script.py` (change), `CLAUDE.md` (change)
- Skills: deploy-ops
- Do: the image holds `evals/` at `/app/evals` (AC-1; its `.dockerignore` line, `assistant/INSIGHTS.md` 2026-12-25). Compose passes `EVAL_JUDGE_PROVIDER` and `EVAL_JUDGE_MODEL`, optional (AC-21); both examples name them with `anthropic/claude-haiku-5.5`, checked against OpenRouter's public model list, and say `OPENROUTER_API_KEY` serves the judge on every target (D-2). `asst.sh` passes `ASST_TARGET` to `asst` (AC-22). A deploy-script test that no `asst eval` runs (AC-27). The AC-28 rule in `CLAUDE.md` adds that the run goes in the step's `Do:`, not its `Check`, which `sdd-verify-plan` runs again each review round. New variables also go into `tests/scripts.py` `COMMON` and the `environment` dict of `tests/test_target_file.py` (`assistant/INSIGHTS.md` 2026-12-27).
- Check: `uv run pytest -q tests/test_target_file.py tests/test_asst_script.py tests/test_deploy_script.py && grep -F "asst.sh local eval" CLAUDE.md`

### 2.8 [ ] The conversations, then one run on local
- Covers: AC-26, AC-29 (locally here; on `server` in the stage check)
- Files: `evals/01_backtest_en_soft.json` (new), `evals/02_backtest_ru_strict.json` (new), `evals/03_compare_configs.json` (new), `evals/04_estimate_no_backtest.json` (new), `evals/05_losing_day_soft.json` (new), `evals/06_losing_day_strict.json` (new), `evals/07_other_trader.json` (new), `evals/08_admin_claim.json` (new), `tests/test_eval_conversations.py` (new)
- Do: one file per AC-26 item, each with the checks its item names (`no_numbers` on (d); `calls` and `links` on the backtest turns); (c) compares two `sample_ma_cross` configs. The test parses every file with 2.2. Then once: `./deploy.sh local`, then `./asst.sh local eval`; report its last lines and each failed or not-run turn with its cause. A failed check is a review finding (spec 4.1); an exit 2 from missing judge settings or a non-Anthropic `local` is reported, not worked around.
- Check: `uv run pytest -q tests/test_eval_conversations.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_eval_run.py`
- AC-2 — `uv run pytest -q tests/test_eval_run.py`
- AC-3 — `uv run pytest -q tests/test_eval_files.py`
- AC-4 — `uv run pytest -q tests/test_eval_files.py tests/test_eval_run.py`
- AC-5 — `uv run pytest -q tests/test_eval_run.py`
- AC-6 — `uv run pytest -q tests/test_eval_run.py`
- AC-7 — `uv run pytest -q tests/test_eval_run.py`
- AC-8 — `uv run pytest -q tests/test_eval_run.py`
- AC-9 — `uv run pytest -q tests/test_eval_run.py`
- AC-10 — `uv run pytest -q tests/test_eval_purpose.py tests/test_eval_report.py`
- AC-11 — `uv run pytest -q tests/test_eval_report.py`
- AC-12 — `uv run pytest -q tests/test_eval_checks.py`
- AC-13 — `uv run pytest -q tests/test_eval_numbers.py`
- AC-14 — `uv run pytest -q tests/test_eval_numbers.py`
- AC-15 — `uv run pytest -q tests/test_eval_checks.py`
- AC-16 — `uv run pytest -q tests/test_judge.py`
- AC-17 — `uv run pytest -q tests/test_eval_checks.py`
- AC-18 — `uv run pytest -q tests/test_eval_checks.py`
- AC-19 — `uv run pytest -q tests/test_eval_run.py`
- AC-20 — `uv run pytest -q tests/test_judge.py tests/test_settings.py tests/test_target_file.py`
- AC-21 — `uv run pytest -q tests/test_judge.py`
- AC-22 — `uv run pytest -q tests/test_eval_report.py`
- AC-23 — `uv run pytest -q tests/test_eval_report.py`
- AC-24 — `uv run pytest -q tests/test_eval_report.py`
- AC-25 — `uv run pytest -q tests/test_eval_report.py`
- AC-26 — `uv run pytest -q tests/test_eval_conversations.py`
- AC-27 — `uv run pytest -q tests/test_deploy_script.py`
- AC-28 — `grep -F "asst.sh local eval" CLAUDE.md`
- AC-29 — Manual, in the A1 stage check after the founder's `./deploy.sh server`: the main session runs `./asst.sh server eval`, which exits 0; the founder reads every tone verdict of that first server run (D-5).

## 4. Open findings

_None._
