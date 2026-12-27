# Insights: assistant

Findings about `assistant` only, including its deploy. Findings about both projects, the server host or repo tooling go in `../INSIGHTS.md`.

Rules: the `sdd` plugin's `engineering-insights` skill. Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

_None yet._

## What Doesn't Work

- **2026-12-25**: Myfxbook's API docs page (`https://www.myfxbook.com/api`) answers 403 to WebFetch and to `curl` with a browser User-Agent; read a copy the founder saves from a browser. The API itself (`/api/*.json`) answers plain requests, errors as HTTP 200 with `{"error": true, "message": "Invalid session."}`. Ref: `A0-account-source` 8.2
- **2026-12-25**: `forexfactory.com` (`/calendar`) answers 403 to `curl` with a browser User-Agent, so read its pages from the founder's browser copies; the weekly feed `https://nfs.faireconomy.media/ff_calendar_thisweek.json` answers plain requests. Ref: `A0-calendar` spec 8.2

## Codebase Patterns

- **2026-12-25**: Anthropic requests send no server-side `fallbacks`, although the `claude-api` skill adds them by default for `claude-sonnet-5-6` (founder): a refusal ends the reply and the ledger keeps one model per call. Why: rare in trading chat, and a fallback model breaks one-model ledger entries and the price table. Ref: `A0-runtime` 6.4, AC-45, AC-26
- **2026-12-25**: `.dockerignore` is a whitelist (`*`, then `!` lines), so every new `COPY` source in the `Dockerfile` needs its own `!` line. Why: `./check.sh` builds no image, so only a deploy shows the missing file. Ref: `assistant/.dockerignore`
- **2026-12-26**: `ChatService.recover()` is synchronous and runs in `create_app` before the event loop, and a Stop cancels the reply task; so a `backtester` read that a report-back needs must finish and be stored where the event cursor protects it (`job_finished`), not in a reply or at recovery. Ref: `assistant/src/assistant/app/report_backs.py` `read_finished`, `keep_job`
- **2026-12-27**: A new required compose variable also goes into `tests/scripts.py` `COMMON` (and its prefix into `run_script`'s stripped caller variables) and into the exact `environment` dict of `tests/test_target_file.py`. Why: that test is `slow`, so `./check.sh` misses it. Ref: `assistant/tests/test_target_file.py`
- **2026-12-27**: An env autouse fixture in `tests/conftest.py` must be session-scoped (`pytest.MonkeyPatch.context()`): `test_facts.py` builds the app in a module-scoped fixture, which runs before any function-scoped one. Ref: `assistant/tests/conftest.py`
- **2026-12-27**: A test that enters the app's lifespan without a fake `make_calendar` downloads the live Forex Factory feed and uses up its rate limit. Ref: `assistant/tests/test_api.py`

## Tool & Library Notes

- **2026-12-25**: Sonnet 5.6 rejects (400) a replayed thinking block once the `system`, tools or any earlier message before it changed, so editing `instructions/` would break old chats. Store raw assistant blocks with a fingerprint of instructions and tools, replay them unchanged, and drop a chat's earlier thinking blocks when the fingerprint differs; remove only trailing turns. Ref: `claude-api` skill (history-editing check), `A0-runtime` AC-31, AC-45, AC-46
- **2026-12-27**: `Store` opens one SQLite connection per call: `NO_CKPT_ON_CLOSE` keeps a write at ~0.6 ms (7–17 ms without; `synchronous = NORMAL` alone doesn't help), but then the `-wal` file grows forever and every open re-reads it, unless one idle connection stays open. The service holds one (log levels off at ~4 MB); a test or script with thousands of store calls needs `held_open` too. Ref: `assistant/src/assistant/adapters/store.py` `held_open`, `_connect`
- **2026-12-25**: For SSE and reply tasks, drive the ASGI app on one event loop, not `TestClient`/`httpx.ASGITransport`. Why: `TestClient` without `with` runs each request on its own loop (a started reply task dies with it), and both buffer the whole response, so an endless SSE stream hangs. Ref: `assistant/tests/test_chat_api.py` `Stream`, `running`
- **2026-12-25**: `anthropic` 2.x runs on `httpx2`, not `httpx`: fake it with `httpx2.AsyncClient(transport=httpx2.MockTransport(...))`; it sends the key as `Authorization: Bearer`, not `x-api-key`. Ref: `assistant/tests/test_model_anthropic.py`
- **2026-12-25**: Compose takes a variable exported in the caller's shell over `--env-file`, and re-assigning it in a script keeps the export (with the file's raw quotes); only `unset` makes compose read the target file. Ref: `assistant/deploy/lib.sh` `load_target`
- **2026-12-25**: `httpx` logs every request's full URL at INFO, so a source that takes credentials in the query (Myfxbook `login.json`: email and password) leaks them to the logs unless the `httpx` logger is at WARNING. Ref: `assistant/src/assistant/adapters/myfxbook.py:34`
- **2026-12-25**: Myfxbook's `get-my-accounts.json` gives the broker name (`MetaQuotes`, `Admiral Markets`) as `server.name`, not the MT5 server, and has no leverage field; a deposit is a history row with `action: "Deposit"`, empty `symbol`, amount in `profit`, dates `%m/%d/%Y %H:%M`. Ref: `assistant/src/assistant/adapters/myfxbook.py`, `docs/guides/account-source.md` 4
- **2026-12-25**: Myfxbook refresh delay (Auto Update, free; target `local`): 3 h 35 min to 4 h 23 min from close to the first `asst account probe` showing the trade, 4 trades on an Admirals demo; updates came 12:40 and 17:06 UTC. Never assume a fresh account view. Ref: `docs/guides/account-source.md` 4.2
- **2026-12-25**: Myfxbook's `lastUpdateDate` is UTC, while trade and transfer times are the broker's server time cut to the minute; the history drops the symbol's suffix (`BTCUSD-T` → `BTCUSD`). Ref: `assistant/src/assistant/adapters/myfxbook.py` `_update_time`
- **2026-12-25**: The Forex Factory feed allows about 2 downloads per 5 minutes per file (else a "Request Denied" HTML page, HTTP status unknown), and the service fetches at startup when due, so a deploy plus `asst calendar fetch` uses both; wait 5 minutes before another deploy or fetch. Ref: `assistant/src/assistant/entrypoints/calendar.py` `fetch_daily`, `docs/guides/calendar-source.md` 2.5
- **2026-12-25**: The Forex Factory feed gives every time in New York time, holidays too, so a far-east holiday lands on the day before (NZD Christmas: `2026-12-24T15:00:00-05:00`), and `assistant` stores it all-day on that New York date (AC-25). Mind this in holiday reminders. Ref: `assistant/tests/data/calendar/ff_calendar_thisweek.json`, `A0-calendar` AC-25
- **2026-12-27**: With programmatic tool calling, a turn that only carries code's next call to our tools has 0 tokens and comes whole in `message_start`: no block events, no `message_delta`. Read calls and usage from the final message too, not only from `content_block_stop`. Ref: `assistant/src/assistant/adapters/model_anthropic.py` `_block_events`
- **2026-12-26**: `mcp` 2.3.0's `ClientSession.call_tool` sends `tools/list` first when the session hasn't listed the tool, so with one session per call use `session.send_request` for `tools/call`. Ref: `assistant/src/assistant/adapters/backtester.py`
- **2026-12-26**: Anthropic's prefix check ignores `model` and `effort`, and drops a thinking block the new model can't read without error, so a model or effort switch mid-chat needs no history change. Per-trader text before the chat (profile, instructions, A4.2 fields) costs older chats their thinking on each change, and must not change between rounds of one reply (400 on Fable 5.2, Opus 5.6, Sonnet 5.6). Ref: Anthropic docs "Prefix checks on thinking blocks", `A1-settings` AC-12, 6.9
- **2026-12-26**: `mcp` 2.3.0's `streamable_http_client` turns an HTTP 4xx/5xx into a generic JSON-RPC error without the status; keep the status with an `httpx2` response event hook. Ref: `assistant/src/assistant/adapters/backtester.py`
- **2026-12-26**: In a Playwright mock of the chat app on the Vite dev server, `page.route("**/api/**")` also catches the source modules under `/src/api/`, so the page never renders; match `new URL(url).pathname.startsWith("/api/")`. Ref: `assistant/web/src/api/`
- **2026-12-26**: `npx shadcn add` stops at an overwrite prompt when a dependency file (e.g. `label.tsx`) already exists and writes nothing; pipe `n` into it. Ref: `assistant/web/src/components/ui/`
- **2026-12-26**: The chat app's app-level tests (`Login.test.tsx`, `ChatList.test.tsx`) mock fetch with `[]` or other shapes for unlisted paths, so a query mounted app-wide must tolerate a wrong shape; a step's own test list misses this, so run all of `npm run test`. Ref: `assistant/web/src/features/thread/ModelMenus.tsx`
- **2026-12-27**: In the chat app's Playwright tests, answering an SSE route (`/api/events`, the reply stream) with `route.fulfill` closes the stream at once, so the app shows "reconnecting"; leave the route unanswered unless the test needs events. Ref: `assistant/web/e2e/mock.ts`
- **2026-12-27**: In `assistant/web`, `buttonVariants({ variant: "outline" })` used as a bare `className` keeps both `border-transparent` and `border-border-strong`, and the transparent one wins; always wrap it as `cn(buttonVariants(...))`, which runs tailwind-merge. Ref: `assistant/web/src/components/ui/button.tsx`
- **2026-12-27**: A `document.scrollingElement.scrollWidth` check misses sideways scroll inside the chat app's thread viewport (`overflow-y-auto` makes x scrollable too); scan the scroll boxes as well. Ref: `assistant/web/e2e/whole-app.spec.ts` `expectNoSideways`
- **2026-12-27**: Nothing type-checks `assistant/web/e2e/*.ts` or `playwright.config.ts`: `tsconfig.app.json` includes only `src` and `vite.config.ts`, and Playwright strips types unchecked, so a type error there shows only when a test runs. Ref: `assistant/web/tsconfig.app.json`
- **2026-12-27**: In assistant-ui's markdown a code block's text ends in a line break, so a `pre > code::after` streaming caret lands on its own line; `Markdown.tsx` passes a `SyntaxHighlighter` (`CodeBlock`) that drops it. Ref: `assistant/web/src/features/thread/Markdown.tsx`
- **2026-12-27**: With `compact-2026-01-12`, send only the last summary: start the history at the assistant turn whose first block is the stored `compaction` block, unchanged (one block per request; an edited one is refused). Top-level `usage` leaves out the summary's tokens; sum `usage.iterations`. Exception: while a code run waits on calls or `pause_turn`, keep the earlier turns (the API ignores blocks before a `compaction` block; the docs call keeping them the only always-safe option while a call runs). From the docs, not yet tried live. Ref: `assistant/src/assistant/adapters/model_anthropic.py`, `domain/chats.py` `from_summary`
- **2026-12-27**: Playwright's headless Chromium draws no scrollbars but still reserves 15 px a side for `scrollbar-gutter: stable both-edges`, so a gutter on phone layouts breaks their measured widths; the thread sets it from `md:` up only. Ref: `assistant/web/src/features/thread/Thread.tsx`
- **2026-12-27**: The chat app's Playwright config starts `vite preview` on a fixed port with `reuseExistingServer: false`, so two browser runs at once (e.g. both reviewers) collide and the second stops with "port already used"; run them one at a time. Ref: `assistant/web/playwright.config.ts`

## Recurring Errors & Fixes

- **2026-12-25**: `WARN unmarked slow` in the full check (`sdd-verify-plan`, `check.sh --full`) can be false for fast store- or `TestClient`-backed tests (1.3–1.4 s there, 0.01–0.03 s alone, twice). Rerun the test alone with `--durations` before marking it `slow`. Why: load from the web checks running beside pytest. Ref: `assistant/check.sh`
- **2026-12-27**: A `caplog` count of `assistant.*` INFO lines passes alone but fails in the full run: an earlier app startup (`entrypoints/api.py` `log.setLevel(logging.INFO)`) leaves the logger at INFO, so lines from before `caplog.set_level` count too. Call `caplog.clear()` before the action under test. Ref: `assistant/tests/test_marks.py`

## Open Questions

- **2026-12-27**: The image's SQLite is 3.46.1, in the range of the WAL-reset corruption bug (fixed in 3.51.3; very rare, needs two connections writing or checkpointing at the same instant). Not checked: whether Debian patched it. Ref: `https://www.sqlite.org/wal.html` 11, `assistant/Dockerfile`
