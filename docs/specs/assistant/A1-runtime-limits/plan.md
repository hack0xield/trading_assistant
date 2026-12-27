# Plan: A1 runtime limits: a budget per trader, a high round ceiling and long chats

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a1-runtime-limits` · Workflow: single-agent · Chunks: 2.1 | 2.2 | 2.3 | 2.4–2.5 opus | 2.6

## 1. Constraints

- 1.1 Onion layers: domain has no I/O, app holds the use cases and ports, adapters and entrypoints sit outside; `uv run lint-imports` passes — skill `onion-architecture`, `assistant/CLAUDE.md` Conventions
- 1.2 Every store read and write takes the trader ID; another trader's data reads as missing — `assistant/main-spec` 2.6, `A0-runtime` AC-12
- 1.3 Tests use the scripted fake model (`tests/fakes.py` `ScriptedModel`) and, for the Anthropic adapter, `httpx2.MockTransport`; no test calls a paid provider — spec 7.3, `A0-runtime` 7.4, `assistant/INSIGHTS.md` (anthropic 2.x on `httpx2`)
- 1.4 Log lines carry trader ID and chat ID, never message text, thinking, tool results or summaries — spec 7.2, `A0-runtime` 7.2
- 1.5 Money shown to the trader or the admin has two decimals (`161.20 of 200.00 USD`); the reset is 00:00 UTC on the first of the next month, shown by the chat app in the profile's zone — spec AC-9, `A1-settings` AC-14, `web/DESIGN.md` "Notices in the thread"
- 1.6 Planning answers (founder, 2026-12-27): when the budget ends a reply, the tools its last call asked for are not run (they end as not run, `NOT_RUN`); budget notices carry no text for the model, so the model never sees them; a summary the provider refuses ends the reply as `failed` (Retry shown), not `refused`, so `A0-runtime` AC-45 does not drop the trader's message (AC-21); the summary uses our own prompt, `assistant/instructions/compaction.md` (spec 6.10)
- 1.7 `deploy/targets/*.env` is never read or edited; only the `.env.example` files — root `CLAUDE.md` Do not touch
- 1.8 Replayed turns stay byte-identical, and thinking is dropped only when the fingerprint differs — `assistant/INSIGHTS.md` (Sonnet 5.6 thinking replay, prefix checks), `app/chat.py` `_history`, `_turns`
- 1.9 The chat app matches `web/DESIGN.md` ("How a reply ended", "Notices in the thread", "Compaction marker", "Composer refusals") and the artboards `web/design/screens/NoticeStates.png`, `ComposerStates.png` — skill `ui-design`
- 1.10 Each criterion's tests carry `rl_ac<n>_` in their name (pytest `test_rl_ac9_…`, Vitest titles `rl_ac9_ …`), so the Verification selectors find them and no other spec's tests — `assistant/tests/test_deploy_script.py` naming

## 2. Steps

### 2.1 [ ] Count a trader's monthly spend and set budgets with `asst`
- Covers: AC-3, AC-4, AC-6, AC-8
- Files: `assistant/src/assistant/domain/budget.py` (new), `assistant/src/assistant/adapters/store.py` (change), `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/app/traders.py` (change), `assistant/src/assistant/entrypoints/settings.py` (change), `assistant/src/assistant/entrypoints/cli.py` (change), `assistant/tests/test_budget.py` (new), `assistant/tests/test_cli_traders.py` (change)
- Skills: onion-architecture
- Do: `domain/budget.py`: `NOTICE_SHARE = Decimal("0.8")`; `month_start(now) -> datetime`, `resets_at(now) -> datetime` (00:00 UTC on the first of the next month); `parse_usd(text: str) -> Decimal` (a number from 0 with at most two decimals, else `ValueError`, AC-6); `usd(d: Decimal) -> str` (two decimals, half up); frozen `Budget(spend: Decimal, budget: Decimal, resets_at: datetime)` with `used_up` (spend ≥ budget) and `near` (spend ≥ 80 % of the budget and below it). `Store` (port and SQLite): `budget(trader_id) -> Decimal | None`, `set_budget(trader_id, usd: Decimal | None, now)` (None removes the trader's own budget), `spend(trader_id, since, until) -> Decimal` (by `started_at` in `[since, until)`, every purpose, an empty cost adds nothing, AC-8), `add_budget_notice(trader_id, month: str) -> bool` (False when that month's notice exists; used in 2.3). `Settings.trader_monthly_budget_usd: str` from `TRADER_MONTHLY_BUDGET_USD` and `Settings.budget_default() -> Decimal`, which raises `SettingsError` naming the variable (AC-7). `app/traders.py`: `read_budget(store, trader_id, default, now) -> Budget`, `set_budget(store, trader_id, amount: str, default, now) -> tuple[Budget, bool]` (bool: the trader's own budget), which raises `TraderError` for an unknown trader or a bad amount (AC-6). `asst trader set-budget <trader_id> <usd|default>` prints one line `<trader_id>: spent <spend> of <budget> USD in <YYYY-MM> (UTC), own budget|default budget` (planning answer 7) and exits 0, or exits 1 as the other `trader` actions do (AC-3, AC-4, AC-6).
- Check: `uv run pytest -q -x --tb=short tests/test_budget.py tests/test_cli_traders.py tests/test_store.py && uv run lint-imports`

### 2.2 [ ] Need the default budget to start and to deploy
- Covers: AC-5, AC-7, AC-20
- Files: `assistant/src/assistant/entrypoints/api.py` (change), `assistant/compose.yaml` (change), `assistant/deploy/lib.sh` (change), `assistant/deploy.sh` (change), `assistant/deploy/targets/local.env.example` (change), `assistant/deploy/targets/server.env.example` (change), `assistant/tests/conftest.py` (change), `assistant/tests/test_api.py` (change), `assistant/tests/test_compose.py` (change), `assistant/tests/test_deploy_script.py` (change)
- Skills: deploy-ops
- Do: `create_app` calls `env.budget_default()` inside its existing `SettingsError` → log and `SystemExit(1)` block (AC-7); it gets a `budget_default: Decimal | None = None` argument that wins over the env, and `tests/conftest.py` sets `TRADER_MONTHLY_BUDGET_USD=200` for every test with an autouse fixture, so existing app tests keep starting. Compose passes the variable; `load_target` unsets it like the other service settings (`assistant/INSIGHTS.md`, compose and exported variables); both examples list it, `200` in the server one (AC-5), with a comment; `deploy.sh` stops before any image moves when it is missing or empty, naming it, as it does for `MODEL` (planning answer 6).
- Check: `uv run pytest -q -x --tb=short tests/test_api.py tests/test_compose.py tests/test_deploy_script.py tests/test_target_file.py`

### 2.3 [ ] Lift the round ceiling and enforce the budget in the agent loop
- Covers: AC-1, AC-2, AC-9, AC-10, AC-11, AC-12, AC-13, AC-22
- Files: `assistant/src/assistant/app/chat.py` (change), `assistant/src/assistant/domain/chats.py` (change), `assistant/src/assistant/entrypoints/chat_api.py` (change), `assistant/src/assistant/entrypoints/api.py` (change), `assistant/tests/test_budget_chat.py` (new), `assistant/tests/test_chat_turn.py` (change), `assistant/tests/test_chat_api.py` (change)
- Skills: onion-architecture
- Do: `MAX_ROUNDS = 500` (AC-1, AC-2; changes `A0-runtime` AC-22, whose 5.4 note is already there). `ChatService(..., budget_default: Decimal)`, which `create_app` passes. `send` and `retry` raise `ChatError("budget_used_up")`, whose `budget: Budget` attribute is set, before they store anything, for purpose `chat` while `read_budget(...).used_up` (AC-9). `chat_api` answers 402 `{"code": "budget_used_up", "spend_usd", "budget_usd", "resets_at"}` (money as `usd()` strings, time as UTC ISO). After each model call of purpose `chat` ends, the loop reads the budget again from the store, with no cache (AC-13). If it is used up, the reply ends with no further call and no tool run (1.6), with the new `Status` `"budget"` and a `BudgetPart` `{"type": "budget", "spend_usd": str, "budget_usd": str, "resets_at": str}` among its parts (AC-10). If it is `near` and `add_budget_notice(trader_id, "YYYY-MM")` returns True, a notice message whose only part is a `BudgetPart` goes to that call's chat and is announced as other notices are (AC-11, 6.11, 6.12). `"budget"` is not in `RETRYABLE` (AC-22). `_notice` sends a notice that has no text part as nothing (1.6). Other purposes skip every check (AC-12, D-2).
- Check: `uv run pytest -q -x --tb=short tests/test_budget_chat.py tests/test_chat_turn.py tests/test_chat_api.py && uv run lint-imports`

### 2.4 [ ] Ask Anthropic to compact long chats and count the summary's tokens
- Covers: AC-14, AC-17
- Files: `assistant/src/assistant/adapters/model_anthropic.py` (change), `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/entrypoints/api.py` (change), `assistant/instructions/compaction.md` (new), `assistant/tests/test_model_anthropic.py` (change)
- Skills: onion-architecture
- Do: The adapter streams with `client.beta.messages.stream(betas=["compact-2026-01-12"], context_management={"edits": [{"type": "compact_20260112", "trigger": {"type": "input_tokens", "value": COMPACT_AT}, "instructions": <prompt>}]})`, with `COMPACT_AT = 150_000` (AC-14) and every argument it sends now unchanged. `AnthropicModel(api_key, model, http_client=None, summary_prompt: str = "")`; `create_app` reads `instructions/compaction.md`, which holds the docs' no-tools summary prompt plus keeping run IDs, links and every figure exactly as the tool results gave them (1.6, ARCH-7.3). `Usage` gets `summary_input: int | None = None` and `summary_output: int | None = None`. The adapter sums every entry of `usage.iterations` into the four counts and sets the two summary fields from the `compaction` iteration (AC-17; Anthropic docs "Compaction at a token threshold", Understanding usage). A `compaction` block stays in `TurnEnd.raw_content` as the API sent it, also when its `content` is null; 2.5 judges it. The `Dockerfile`'s `instructions/` copy already takes the new file; check `.dockerignore` (`assistant/INSIGHTS.md`).
- Check: `uv run pytest -q -x --tb=short tests/test_model_anthropic.py tests/test_api.py && uv run lint-imports`

### 2.5 [ ] Keep long chats going on their summary
- Covers: AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-21
- Files: `assistant/src/assistant/app/chat.py` (change), `assistant/src/assistant/domain/chats.py` (change), `assistant/tests/test_compaction.py` (new)
- Skills: onion-architecture
- Do: At `TurnEnd`, a turn whose `raw_content` opens with a `compaction` block that has usable content is stored as it is. A `CompactionPart` `{"type": "compaction", "at": str}` (UTC ISO) goes into the reply's parts at the index where that turn's parts start, and the reply stream publishes `{"type": "compaction", "index": int, "at": str}` (AC-15). The summary is logged with chat ID and `summary_input`/`summary_output` (spec 7.2). A block that is unusable (null or empty content; a turn that stopped at `max_tokens` with nothing after the block; `refusal`) is taken out of the stored turn and logged with the chat ID. A refusal then ends the reply `failed` (1.6, AC-21). Every request (`_history` and the rounds of a reply) starts at the last stored turn that holds a usable `compaction` block, also in text-only replays, which must keep that block. Turns of left-out replies (`A0-runtime` AC-45) don't count, and the turns after the cut are replayed unchanged (1.8, AC-16). A `too_long` failure after a summary keeps the existing `too_long` ending (AC-18). On `openrouter` nothing changes (AC-19). The ledger entry's counts come from 2.4's `Usage` (AC-17).
- Check: `uv run pytest -q -x --tb=short tests/test_compaction.py tests/test_chat_turn.py && uv run lint-imports`

### 2.6 [ ] Show budget refusals, budget endings, the 80 % notice and the compaction marker
- Covers: AC-9, AC-10, AC-11, AC-15, AC-18, AC-22
- Files: `assistant/web/src/api/types.ts` (change), `assistant/web/src/api/client.ts` (change), `assistant/web/src/api/stream.ts` (change), `assistant/web/src/features/thread/useChatRuntime.ts` (change), `assistant/web/src/features/thread/Composer.tsx` (change), `assistant/web/src/features/thread/parts.tsx` (change), `assistant/web/src/features/thread/Thread.tsx` (change), `assistant/web/src/features/thread/Composer.test.tsx` (change), `assistant/web/src/features/thread/parts.test.tsx` (change), `assistant/web/src/features/thread/Thread.test.tsx` (change), `assistant/web/e2e/composer.spec.ts` (change), `assistant/web/e2e/endings.spec.ts` (change), `assistant/web/e2e/thread.spec.ts` (change)
- Skills: ui-design, react-spa
- Do: The types take the shapes 2.3 and 2.5 fixed (`"budget"` status, `BudgetPart`, `CompactionPart`, the 402 body, the `compaction` stream event). `ApiError` keeps the answer's body. A 402 `budget_used_up` on send or retry keeps the text in the composer and shows the "Composer refusals" budget line, with Send still on (AC-9, AC-13). A `"budget"` reply shows the "How a reply ended" budget strip and never Retry (AC-10, AC-22). A notice with a `BudgetPart` shows the 80 % warning strip (AC-11). A `CompactionPart` shows the "Compaction marker" divider in place, also after a reload (AC-15). The too-long strip takes the DESIGN.md text (AC-18). Times use `lib/time.ts` in the profile's zone (1.5). Run the `web-design-guidelines` review on the changed files before reporting.
- Check: `cd web && npm run test -- src/features/thread/Composer.test.tsx src/features/thread/parts.test.tsx src/features/thread/Thread.test.tsx && npm run build && npm run e2e -- e2e/composer.spec.ts e2e/endings.spec.ts e2e/thread.spec.ts`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_chat_turn.py -k rl_ac1_`
- AC-2 — `uv run pytest -q tests/test_chat_turn.py -k rl_ac2_`
- AC-3 — `uv run pytest -q tests/test_cli_traders.py -k rl_ac3_`
- AC-4 — `uv run pytest -q tests/test_cli_traders.py -k rl_ac4_`
- AC-5 — `uv run pytest -q tests/test_compose.py -k rl_ac5_`
- AC-6 — `uv run pytest -q tests/test_cli_traders.py -k rl_ac6_`
- AC-7 — `uv run pytest -q tests/test_api.py tests/test_deploy_script.py -k rl_ac7_`
- AC-8 — `uv run pytest -q tests/test_budget.py -k rl_ac8_`
- AC-9 — `uv run pytest -q tests/test_budget_chat.py -k rl_ac9_`; the composer line in `cd web && npm run test -- src/features/thread/Composer.test.tsx -t rl_ac9_`
- AC-10 — `uv run pytest -q tests/test_budget_chat.py -k rl_ac10_`; the strip in `cd web && npm run test -- src/features/thread/parts.test.tsx -t rl_ac10_`
- AC-11 — `uv run pytest -q tests/test_budget_chat.py -k rl_ac11_`; the strip in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t rl_ac11_`
- AC-12 — `uv run pytest -q tests/test_budget_chat.py -k rl_ac12_`
- AC-13 — `uv run pytest -q tests/test_budget_chat.py -k rl_ac13_`
- AC-14 — `uv run pytest -q tests/test_model_anthropic.py tests/test_compaction.py -k rl_ac14_`
- AC-15 — `uv run pytest -q tests/test_compaction.py -k rl_ac15_`; the marker in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t rl_ac15_`
- AC-16 — `uv run pytest -q tests/test_compaction.py -k rl_ac16_`
- AC-17 — `uv run pytest -q tests/test_model_anthropic.py tests/test_compaction.py -k rl_ac17_`
- AC-18 — `uv run pytest -q tests/test_compaction.py -k rl_ac18_`; the strip text in `cd web && npm run test -- src/features/thread/parts.test.tsx -t rl_ac18_`
- AC-19 — `uv run pytest -q tests/test_compaction.py -k rl_ac19_`
- AC-20 — Only on the server, after the founder's `./deploy.sh server` exits 0: add a test trader, send one message, run `./asst.sh server trader set-budget <test_trader> 0.01`, send again and see the refusal of AC-9, then check that `./asst.sh server usage --from <today> --to <today>` shows no call for it.
- AC-21 — `uv run pytest -q tests/test_compaction.py -k rl_ac21_`
- AC-22 — `uv run pytest -q tests/test_budget_chat.py -k rl_ac22_`; no Retry in `cd web && npm run test -- src/features/thread/parts.test.tsx -t rl_ac22_`

## 4. Open findings

_None._
