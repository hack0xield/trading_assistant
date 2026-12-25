# Plan: A0 own agent runtime: login, web chat and model calls on the Claude API

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a0-runtime` · Workflow: single-agent · Chunks: 2.1 | 2.2 | 2.3 opus | 2.4 | 2.5 | 2.6 | 2.7 | 2.8

## 1. Constraints

- 1.1 Layers: `domain` and `app` stay pure (no I/O, clock, randomness or env; pass `now` and IDs in), ports in `app/ports.py` as `Protocol`s, wiring only in `entrypoints/`, core tests on the real SQLite store in `tmp_path` and the scripted fake model, no `mock.patch` of internals — skill `onion-architecture`, `assistant/main-spec` 4.1, D-7
- 1.2 Isolation in code: every store read and write of chats, messages, replies and unread state takes the session's trader ID and filters by it; another trader's chat, message or reply is answered exactly as a missing one (404, no content). No tool takes a trader ID as an argument — spec AC-12, D-2, D-8, `assistant/main-spec` 2.2, 4.3.2
- 1.3 Thinking history (founder, 2026-12-25, planning item 7): each assistant model turn stores the provider's raw content blocks unchanged and a fingerprint, SHA-256 over the instructions text and the tool definitions. A request replays those blocks byte for byte; when a chat holds a turn whose fingerprint differs from the current one, the request leaves out every earlier thinking block of that chat. History stays append-only otherwise: AC-45 and AC-46 drop only the chat's last turn. OpenRouter turns are replayed as text only — `claude-api` skill, Sonnet 5.6 history-editing check
- 1.4 Anthropic requests: `MODEL`, streaming, `thinking={"type": "adaptive", "display": "summarized"}`, `output_config={"effort": "medium"}`, `max_tokens=64000`, top-level `cache_control={"type": "ephemeral"}`, the SDK's default 2 retries, **no `fallbacks`** (founder, 2026-12-25, planning item 1). Tool arguments are validated against the tool's schema before the tool runs — spec 6.5, 9.2, AC-24, AC-31, 7.3
- 1.5 Logs: JSON lines through the existing `json_logs()`, with trader ID, chat ID and provider request ID; never message text, thinking, tool results, passwords, session tokens or API keys — spec 7.1, 7.2, `A0-skeleton` AC-9
- 1.6 Dependencies, and no others (founder, 2026-12-25, planning item 5): Python `anthropic`; OpenRouter over `httpx`; passwords by stdlib `hashlib.scrypt` with a random salt. Web: `@assistant-ui/react`, `@assistant-ui/react-markdown`, Tailwind v4 with shadcn/ui, `@tanstack/react-query`, `react-router`. Pin exact versions — spec D-9, skill `react-spa` Stack
- 1.7 Tests: every test of a criterion carries `rt_ac<n>_` in its name (Vitest: in the title), one tag per criterion it proves; expected values come from the spec or a hand calculation; the scripted fake model lives in `tests/fakes.py`; no test calls a paid provider except the smoke test marked `paid` (step 2.5) — spec 7.4, §3 selects by these tags
- 1.8 pytest markers: `check.sh` passes `-m "not slow and not docker and not paid"` and `-m "slow and not docker and not paid"`, and `addopts` gets `-m "not docker and not paid"`; never a bare `-m "not slow"` — `assistant/CLAUDE.md` Commands
- 1.9 The chat API is not contract (overlay 9.2): its paths and shapes are those step 2.4's `Do:` fixes, which steps 2.6 and 2.7 build on. The service serves no OpenAPI schema, so the web types are hand-written once, in `web/src/api/types.ts` (an accepted exception to skill `react-spa` rule 3)
- 1.10 Chat app: assistant-ui's standard layout with shadcn/ui, colours and type from `backtester/web/DESIGN.md`; no `assistant/web/DESIGN.md`. Skill `react-spa` applies to `assistant/web/` except rule 3 (1.9) and the chart rules 5–9 — spec D-9, `assistant/main-spec` D-11
- 1.11 Vitest and Testing Library only, no Playwright; keep each test file under about 5 s; the implement session checks screenshots at 1440×900 and 390×844 (founder, 2026-12-25, planning item 6) — skill `react-spa` Testing
- 1.12 `create_app` keeps its keyword overrides for tests and gains `model`, `instructions`, `prices`, `new_id` and `new_token`; with no `model` passed it builds the provider from the settings (AC-32, AC-33). The existing tests in `tests/test_api.py` keep their assertions — `src/assistant/entrypoints/api.py` `create_app`
- 1.13 State-changing requests (`POST`) are accepted only with an `Origin` equal to `CHAT_BASE_URL`'s origin; the Vite dev proxy sets that origin — spec 7.1
- 1.14 One process (asyncio): a reply runs as a background task owned by the app, not by the HTTP request, and at most one reply per chat is being written at any time — `assistant/main-spec` D-5, spec AC-20, AC-47

## 2. Steps

### 2.1 [ ] Add the domain types, the price table and the store tables
- Covers: AC-28
- Files: `src/assistant/domain/traders.py` (new), `src/assistant/domain/chats.py` (new), `src/assistant/domain/usage.py` (new), `src/assistant/app/ports.py` (new), `src/assistant/adapters/store.py` (change), `config/prices.json` (new), `Dockerfile` (change), `tests/test_usage.py` (new), `tests/test_chats_domain.py` (new), `tests/test_store.py` (change)
- Skills: onion-architecture
- Do: `TRADER_ID = re.compile(r"^[a-z0-9_-]{1,64}$")`, `MIN_PASSWORD = 12` (AC-2); `chat_title(text) -> str`, first 60 characters (AC-9). `Message(id, chat_id, role: "user" | "assistant" | "notice", parts: list[Part], status, created_at)`, `Part` = `{"type": "text", "text"}` | `{"type": "thinking", "text"}` | `{"type": "tool", "id", "name", "status": "running" | "done" | "failed", "args", "result"}`; reply `status` is one of `writing`, `complete`, `stopped`, `cut_off`, `failed`, `interrupted`, `refused`, `limit`, `too_long`. `Purpose` = `chat`, `alert`, `brief`, `eval` (AC-27). `UsageEntry` per AC-26 with `cost_usd: Decimal | None` and `complete: bool` (AC-43); `cost(tokens, price) -> Decimal` per AC-28 from `config/prices.json` (`{"<model>": {"input": .., "output": .., "cache_read": .., "cache_write": ..}}` in USD per million tokens; `claude-sonnet-5-6`: 2, 10, 0.10, 2.50). `Store` gains tables for traders (with `user_profile_id`), sessions (token hash, trader, created_at), failed logins, chats (with `unread`), messages, model turns (raw content JSON, fingerprint, 1.3) and the ledger, created forward-only in `Store.open`, and the methods the later steps need, each chat method taking `trader_id` (1.2). `app/ports.py`: `Store` and `Model` (step 2.3) protocols. Dockerfile copies `config/` and `instructions/` into `/app`.
- Check: `uv run pytest -q -x --tb=short tests/test_usage.py tests/test_chats_domain.py tests/test_store.py && uv run lint-imports`

### 2.2 [ ] Build traders, login sessions and the `asst trader` and `asst usage` commands
- Covers: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-30, AC-36
- Files: `src/assistant/app/traders.py` (new), `src/assistant/adapters/passwords.py` (new), `src/assistant/app/ports.py` (change), `src/assistant/adapters/store.py` (change), `src/assistant/entrypoints/auth.py` (new), `src/assistant/entrypoints/api.py` (change), `src/assistant/entrypoints/cli.py` (change), `tests/test_auth_api.py` (new), `tests/test_cli_traders.py` (new), `tests/test_cli_usage.py` (new), `tests/test_api.py` (change)
- Skills: onion-architecture
- Do: Use cases `add_trader`, `set_password` (ends every session, AC-3), `set_user_profile` (AC-36), `login` (AC-5–AC-7: failures kept in SQLite and counted per typed ID whether it exists or not, founder planning item 10), `logout` (AC-8), `session_trader(token) -> str | None`. Sessions are random tokens stored as a hash, valid 30 days from login, in an HttpOnly, SameSite=Lax cookie `session`, Secure when `CHAT_BASE_URL` is HTTPS (7.1). Routes: `POST /api/login {trader_id, password}` → 204 or 401 `{"code": "bad_login"}` or 429 `{"code": "locked"}`; `POST /api/logout` → 204; `GET /api/me` → `{"trader_id"}` or 401; a FastAPI dependency gives every chat route the trader or 401 (AC-4); the origin check of 1.13. CLI: `asst trader add|set-password|set-user-profile` with `getpass` twice (AC-1, AC-2), `asst usage --from --to` per AC-30: one line per trader and purpose sorted by trader then purpose, columns `trader purpose calls incomplete input output cache_read cache_write cost_usd`, cost with 4 decimals, prefixed `>=` on a line with incomplete calls, then a `total` line.
- Check: `uv run pytest -q -x --tb=short tests/test_auth_api.py tests/test_cli_traders.py tests/test_cli_usage.py tests/test_api.py tests/test_cli.py`

### 2.3 [ ] Build the agent loop on the model port with the scripted fake
- Covers: AC-17, AC-19, AC-22, AC-23, AC-24, AC-26, AC-27, AC-31, AC-43, AC-44, AC-45, AC-46
- Files: `src/assistant/app/ports.py` (change), `src/assistant/app/chat.py` (new), `src/assistant/app/replies.py` (new), `src/assistant/app/tools.py` (new), `src/assistant/adapters/store.py` (change), `instructions/assistant.md` (new), `tests/fakes.py` (new), `tests/test_chat_turn.py` (new)
- Skills: onion-architecture, agents-best-practices
- Do: `Model.stream(request: ModelRequest) -> AsyncIterator[ModelEvent]`; `ModelRequest(system, tools, messages, purpose, trader_user_profile_id)`; events `TextDelta(text)`, `ThinkingDone(text)`, `ToolUse(id, name, args)`, `Usage(input, output, cache_read, cache_write, cost_usd | None, complete)`, `TurnEnd(stop: "end_turn" | "tool_use" | "max_tokens" | "refusal", request_id, raw_content)`, `ModelFailed(kind: "unavailable" | "too_long", request_id | None)`. `ChatService` with `send(trader_id, chat_id | None, text, now)`, `run_reply(reply_id)`, `stop`, `retry` (last reply only, AC-46), `notify(trader_id, text)`, `recover()` (marks `writing` replies `interrupted` at start, spec 6.2) and `trader_events(trader_id)`. The loop: instructions first (AC-31, D-10), history per AC-44, AC-45, AC-46 and 1.3, tools `current_time` (AC-17), the 20-round cap (AC-22), purpose check before any call (AC-27), one ledger entry per call per AC-26 and AC-43, edge cases 6.2–6.6. `ReplyHub` keeps each reply being written (snapshot plus subscribers) and fans out `ReplyEvent` = `{"type": "text", "delta"}` | `{"type": "thinking", "text"}` | `{"type": "tool", "id", "name", "status", "args", "result"}` | `{"type": "end", "status"}`; trader events are `{"type": "chat", "chat"}` and `{"type": "message", "chat_id", "message"}`. The fake replays a script of `ModelEvent`s per call and records each `ModelRequest`.
- Check: `uv run pytest -q -x --tb=short tests/test_chat_turn.py && uv run lint-imports`

### 2.4 [ ] Serve the chat API, the reply and event streams, and `asst notify`
- Covers: AC-9, AC-10, AC-12, AC-14, AC-20, AC-21, AC-25, AC-47, AC-48
- Files: `src/assistant/entrypoints/chat_api.py` (new), `src/assistant/entrypoints/api.py` (change), `src/assistant/app/ports.py` (change), `src/assistant/app/chat.py` (change), `src/assistant/adapters/store.py` (change), `src/assistant/entrypoints/cli.py` (change), `tests/test_chat_api.py` (new), `tests/test_notify.py` (new)
- Skills: onion-architecture
- Do: Routes, all behind the session dependency (2.2) and 1.2: `GET /api/chats` → `[{id, title, updated_at, unread, writing}]`, most recent activity first (AC-10); `POST /api/chats {text}` → 201 `{chat, message, reply_id}` (AC-9); `GET /api/chats/{chat_id}` → `{id, title, messages: [Message]}`, marks it read; `POST /api/chats/{chat_id}/messages {text}` → 202 `{message, reply_id}`; `POST /api/chats/{chat_id}/replies/{reply_id}/stop` → 202; `POST /api/chats/{chat_id}/replies/{reply_id}/retry` → 202 `{reply_id}`; `GET /api/chats/{chat_id}/replies/{reply_id}/stream` → SSE, first `{"type": "snapshot", "message"}`, then the `ReplyEvent`s, ending at `end` (AC-14, AC-48); `GET /api/events` → SSE of trader events (AC-25). Every SSE response has `Cache-Control: no-cache`, `X-Accel-Buffering: no` and a named `event: ping` every 15 s. Errors: 404 `{"code": "not_found"}` (AC-12), 409 `{"code": "reply_in_progress"}` (AC-47), 422 `{"code": "empty" | "too_long"}` (AC-21: 1 to 20,000 characters). A reply keeps running when its stream's client goes away (AC-20, 1.14). `asst notify <trader_id> <text>` per AC-25 and spec 6.7 reaches an open `/api/events` stream.
- Check: `uv run pytest -q -x --tb=short tests/test_chat_api.py tests/test_notify.py tests/test_api.py`

### 2.5 [ ] Add the Anthropic and OpenRouter providers and the model settings
- Covers: AC-29, AC-32, AC-33, AC-35, AC-37, AC-38
- Files: `src/assistant/adapters/model_anthropic.py` (new), `src/assistant/adapters/model_openrouter.py` (new), `src/assistant/entrypoints/settings.py` (change), `src/assistant/entrypoints/api.py` (change), `compose.yaml` (change), `deploy/targets/local.env.example` (change), `deploy/targets/server.env.example` (change), `pyproject.toml` (change), `uv.lock` (change), `check.sh` (change), `CLAUDE.md` (change), `tests/data/anthropic/` (new), `tests/test_model_anthropic.py` (new), `tests/test_model_openrouter.py` (new), `tests/test_settings.py` (new), `tests/test_target_file.py` (change), `tests/test_api.py` (change)
- Skills: onion-architecture, uv
- Do: Both satisfy `Model` (2.3). Anthropic per 1.4: maps stream events to `ModelEvent`s, `refusal` and `max_tokens` stops, a too-long prompt to `ModelFailed("too_long")`, typed SDK errors after its retries to `ModelFailed("unavailable")` keeping reported usage (AC-24), `request-id` as the request ID, `anthropic-user-profile-id` header only when set (AC-37, AC-38); cost by AC-28 in the loop. OpenRouter: streamed chat completions over `httpx` with reasoning shown when returned (AC-35), cost from the reported usage cost, and an empty cost with `complete=False` and a log line when none is reported (AC-29, spec 6.9). Tests feed recorded SSE bodies through `httpx.MockTransport` (`tests/data/anthropic/`). `Settings` reads `MODEL_PROVIDER`, `MODEL`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` and refuses per AC-33, naming the setting. Compose passes the four with `${VAR:-}`; the examples list them, `MODEL=claude-sonnet-5-6` in the server one (AC-32). Markers per 1.8; one `paid` smoke test sends two messages of a chat above 512 tokens to Anthropic and asserts cache-read tokens on the second ledger entry (spec 7.3).
- Check: `uv run pytest -q -x --tb=short tests/test_model_anthropic.py tests/test_model_openrouter.py tests/test_settings.py tests/test_target_file.py tests/test_api.py tests/test_check_script.py`

### 2.6 [ ] Build the chat app shell: login, chat list and layout
- Covers: AC-6, AC-39
- Files: `web/package.json` (change), `web/package-lock.json` (change), `web/vite.config.ts` (change), `web/components.json` (new), `web/src/index.css` (new), `web/src/main.tsx` (change), `web/src/App.tsx` (change), `web/src/App.test.tsx` (change), `web/src/routes.tsx` (new), `web/src/api/types.ts` (new), `web/src/api/client.ts` (new), `web/src/api/events.ts` (new), `web/src/components/ui/` (new), `web/src/lib/utils.ts` (new), `web/src/features/login/LoginPage.tsx` (new), `web/src/features/login/Login.test.tsx` (new), `web/src/features/chats/ChatLayout.tsx` (new), `web/src/features/chats/ChatList.tsx` (new), `web/src/features/chats/ChatLayout.test.tsx` (new), `web/src/features/chats/ChatList.test.tsx` (new)
- Skills: react-spa, ui-design, shadcn
- Do: Routes `/login` and `/chats/:chatId?`; without a session (`GET /api/me` 401) only the login page shows (AC-4), which names the assistant and shows the deployed version (keeps `A0-skeleton` AC-10). Login errors per AC-6 and AC-7 from the codes of 2.2; logout control. `types.ts` mirrors step 2.4's shapes (1.9); `events.ts` keeps one `EventSource` on `/api/events` and finds a dead one by ping silence (skill `react-spa` rule 7). Chat list per AC-10 with unread marks (AC-25), new chat; below 768 px the list opens as a panel over the chat (AC-39). Theme per 1.10. The Vite proxy passes `/api` with SSE unbuffered and the origin of 1.13.
- Check: `cd web && npm run test -- src/App.test.tsx src/features/login/Login.test.tsx src/features/chats/ChatLayout.test.tsx src/features/chats/ChatList.test.tsx`

### 2.7 [ ] Build the chat thread: streamed replies, thinking, tool calls, stop and retry
- Covers: AC-11, AC-15, AC-16, AC-18, AC-40
- Files: `web/src/api/stream.ts` (new), `web/src/features/thread/useChatRuntime.ts` (new), `web/src/features/thread/Thread.tsx` (new), `web/src/features/thread/parts.tsx` (new), `web/src/features/thread/Markdown.tsx` (new), `web/src/features/thread/Thread.test.tsx` (new), `web/src/features/thread/Markdown.test.tsx` (new), `web/src/features/chats/ChatLayout.tsx` (change)
- Skills: react-spa, aui-runtime, aui-tools
- Do: `useExternalStoreRuntime` over the chat from `GET /api/chats/{chat_id}` and the reply stream of 2.4 (founder, 2026-12-25, planning item 4): history as written (AC-11); text as it streams (AC-14); thinking collapsed and expandable (AC-15); tool calls with name, state, arguments and result (AC-16); composer locked with a stop control while a reply is written (AC-18); empty and over-long messages refused with the reason before sending (AC-21); the reply-in-progress message on 409 (AC-47); a reply being written rejoins on open (AC-48); retry on the last failed or interrupted reply, replacing it (AC-24, AC-46); stopped, cut-off, refused, limit and too-long replies marked by status (AC-22, AC-23, spec 6.3, 6.4); a new chat added to the list on first message (AC-9); notices arriving live (AC-25). Markdown through `@assistant-ui/react-markdown` with raw HTML shown as text (AC-40, spec 9.2).
- Check: `cd web && npm run test -- src/features/thread/Thread.test.tsx src/features/thread/Markdown.test.tsx src/features/chats/ChatLayout.test.tsx`

### 2.8 [ ] Run the isolation check on every deploy and refuse OpenRouter off `local`
- Covers: AC-13, AC-34, AC-41, AC-42
- Files: `src/assistant/entrypoints/isolation.py` (new), `src/assistant/entrypoints/cli.py` (change), `deploy.sh` (change), `deploy/lib.sh` (change), `tests/test_isolation.py` (new), `tests/test_deploy_script.py` (change), `tests/scripts.py` (change), `docs/specs/assistant/A0-skeleton/spec.md` (change)
- Skills: onion-architecture, deploy-ops
- Do: `asst isolation-check [--url http://127.0.0.1:8000]` (founder, 2026-12-25, planning item 8): per AC-42 it creates or resets `isolation-a` and `isolation-b` and notifies a chat to each, logs in to the service over HTTP as each with the chat's origin (1.13), tries every route of `CHAT_ROUTES` on the other trader's chat and reply, exits 1 naming the route on any answer that returns or changes the other's content, makes no model call (AC-13); a test fails when an `/api/chats` route of the app is missing from `CHAT_ROUTES`. `deploy.sh` runs it with `dc exec -T assistant asst isolation-check` right after `up --wait` and exits non-zero with a line naming the isolation check, leaving the new version up (AC-41, spec 6.10). `load_target` reads `MODEL_PROVIDER` and `deploy.sh` refuses `openrouter` on every target but `local`, naming the setting (AC-34, founder planning item 9). Changes `A0-skeleton` AC-12 (deploy can now exit non-zero with healthy services), by AC-41: add its conventions 5.4 note.
- Check: `uv run pytest -q -x --tb=short tests/test_isolation.py tests/test_deploy_script.py tests/test_asst_script.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_cli_traders.py -k rt_ac1_`
- AC-2 — `uv run pytest -q tests/test_cli_traders.py -k rt_ac2_`
- AC-3 — `uv run pytest -q tests/test_auth_api.py -k rt_ac3_`
- AC-4 — `uv run pytest -q tests/test_auth_api.py -k rt_ac4_`; the login-only page in `web/src/features/login/Login.test.tsx`
- AC-5 — `uv run pytest -q tests/test_auth_api.py -k rt_ac5_`
- AC-6 — `cd web && npm run test -- src/features/login/Login.test.tsx -t rt_ac6_`; the one 401 code in `tests/test_auth_api.py`
- AC-7 — `uv run pytest -q tests/test_auth_api.py -k rt_ac7_`
- AC-8 — `uv run pytest -q tests/test_auth_api.py -k rt_ac8_`
- AC-9 — `uv run pytest -q tests/test_chat_api.py -k rt_ac9_`
- AC-10 — `uv run pytest -q tests/test_chat_api.py -k rt_ac10_`
- AC-11 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t rt_ac11_`
- AC-12 — `uv run pytest -q tests/test_chat_api.py -k rt_ac12_`
- AC-13 — `uv run pytest -q tests/test_isolation.py -k rt_ac13_`
- AC-14 — `uv run pytest -q tests/test_chat_api.py -k rt_ac14_`; the streamed text in `web/src/features/thread/Thread.test.tsx`
- AC-15 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t rt_ac15_`
- AC-16 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t rt_ac16_`
- AC-17 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac17_`
- AC-18 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t rt_ac18_`
- AC-19 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac19_`
- AC-20 — `uv run pytest -q tests/test_chat_api.py -k rt_ac20_`
- AC-21 — `uv run pytest -q tests/test_chat_api.py -k rt_ac21_`; the composer's refusal in `web/src/features/thread/Thread.test.tsx`
- AC-22 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac22_`
- AC-23 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac23_`
- AC-24 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac24_`; the retry control in `web/src/features/thread/Thread.test.tsx`
- AC-25 — `uv run pytest -q tests/test_notify.py -k rt_ac25_`; live notices and unread marks in `web/src/features/chats/ChatList.test.tsx`
- AC-26 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac26_`
- AC-27 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac27_`
- AC-28 — `uv run pytest -q tests/test_usage.py -k rt_ac28_`
- AC-29 — `uv run pytest -q tests/test_model_openrouter.py -k rt_ac29_`
- AC-30 — `uv run pytest -q tests/test_cli_usage.py -k rt_ac30_`
- AC-31 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac31_`
- AC-32 — `uv run pytest -q tests/test_target_file.py -k rt_ac32_`
- AC-33 — `uv run pytest -q tests/test_settings.py -k rt_ac33_`
- AC-34 — `uv run pytest -q tests/test_deploy_script.py -k rt_ac34_`
- AC-35 — `uv run pytest -q tests/test_model_openrouter.py -k rt_ac35_`
- AC-36 — `uv run pytest -q tests/test_cli_traders.py -k rt_ac36_`
- AC-37 — `uv run pytest -q tests/test_model_anthropic.py -k rt_ac37_`
- AC-38 — `uv run pytest -q tests/test_model_anthropic.py -k rt_ac38_`
- AC-39 — `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx -t rt_ac39_`; screenshots at 390×844 and 1440×900 (1.11)
- AC-40 — `cd web && npm run test -- src/features/thread/Markdown.test.tsx -t rt_ac40_`
- AC-41 — `uv run pytest -q tests/test_deploy_script.py -k rt_ac41_`
- AC-42 — `uv run pytest -q tests/test_isolation.py -k rt_ac42_`
- AC-43 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac43_`
- AC-44 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac44_`
- AC-45 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac45_`
- AC-46 — `uv run pytest -q tests/test_chat_turn.py -k rt_ac46_`
- AC-47 — `uv run pytest -q tests/test_chat_api.py -k rt_ac47_`
- AC-48 — `uv run pytest -q tests/test_chat_api.py -k rt_ac48_`

## 4. Open findings

_None._
