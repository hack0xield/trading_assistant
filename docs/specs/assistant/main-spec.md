# Assistant main spec: how `assistant` is built

- Status: draft
- Scope: project `assistant`, stages A0–A4 (`roadmap-assistant.md`)
- Kind: global plan, not a feature spec. It has no acceptance criteria and is never implemented directly. Each building block in §8 becomes one feature spec through `spec-creator`, which cites this file (`assistant/main-spec D-2`, `assistant/main-spec 4.3`).

## 1. Use

- 1.1 What and why stay where they are: requirements in `product.md` (BIZ), stage items and "Done when" in `roadmap-assistant.md`, cross-project structure in `architecture.md` (ARCH), the `backtester` contract in ARCH-5 and `backtester/contract/`. This file says how `assistant` is built and in what order. It cites those IDs and never restates them.
- 1.2 Each block in §8 owns the stage items listed for it, and its spec covers exactly those items. A block that only starts an item names it in its Goals and leaves it to the block that owns it.
- 1.3 A block's spec may refine the decisions here, but never silently contradict them. A spec that needs a different decision says so in its own `D-n` and names the decision here that it replaces. This file is then updated to match.
- 1.4 Items marked **[P]** are Claude's proposals. Each is settled at the latest in the interview of the first block that depends on it.
- 1.5 The agent runtime was chosen on 2026-12-24 (`A0-runtime` D-1, D-2): our own agent loop on the Claude API inside `assistant`, with our own web chat app. OpenClaw is dropped, and with it options **a** and **b** of A0.2.5 and every *runtime* part this file had for them.

## 2. Principles

- 2.1 **The model is a port.** Our service holds the conversation, the trader data, the rules and every computation. The model is reached only through a small interface: Anthropic in production, OpenRouter for development and evals, a scripted fake in tests (`A0-runtime` D-4–D-6). The model sees only what one request needs (D-1).
- 2.2 **Identity comes from the login, never from the model.** Each tool call is bound to the trader ID of the logged-in session. No tool takes a trader ID as an argument (`B4-mcp` D-2, D-2).
- 2.3 **Rules in code, words in the model.** Whether a rule was broken, a limit is near or a news window is open is decided in Python from stored data. The model explains and words the result; it never decides it (D-3).
- 2.4 **Every number comes from a tool.** Every number in a message is quoted from a tool result or a fact bundle (3.5.2): strategy stats from `backtester` (ARCH-7.3, BIZ-3.5), account figures from the account source, events from the calendar. The A1.4 evals check this.
- 2.5 **Read-only toward traders.** The assistant never places orders (BIZ-1.5). It never starts or stops live runs, and the MCP access cannot either (ARCH-5.2).
- 2.6 **Single user first, multi-user by design** (ARCH-7.1). Every stored row of trader data is keyed by trader ID from the start; market data shared by all traders, such as the economic calendar, is not (`A0-calendar` D-3). A minimal login exists from the start, because a public chat would spend our model credits (`A0-runtime` D-3); roles wait, and the one per-user limit built now is each trader's monthly budget (3.5.7, `A1-runtime-limits` D-1).
- 2.7 **Minimal first.** Each block builds the smallest version that meets its "Done when". Extras go to A4 or a later list.
- 2.8 **Tokens are the main running cost** (overlay 9.3). We pay the provider and record every model call per trader and purpose in the usage ledger (`A0-runtime` D-7). Tools return compact answers, requests keep their shared part first so it is cached, and a proactive message starts a model turn only where the wording needs the model (D-6). The trader's monthly budget is the cost guard, not small fixed limits on what a reply may do (D-13).
- 2.9 **Our default, the trader's choice.** We ship a default behaviour and test it; a trader may change tone and behaviour in their own settings, up to replacing the default entirely, at their own risk (D-10). What code decides (identity, flags, warnings, the numbers tools return) does not change with it.
- 2.10 **Standard Claude.** The model gets what Claude can do: long replies, code execution, waking itself up for jobs it waits on, and the model and effort the trader picks. Only the limits of D-13 stay, and the instructions guide its judgement rather than replace it (D-14).

## 3. Core concepts

The terms code uses. Terms already in `docs/glossary.md` keep their meaning. A term marked *new* goes into the glossary in the spec that introduces it.

### 3.1 People and identity

- 3.1.1 **Trader**, **admin**, **requester**: as in the glossary. The founder is both admin and the first trader (BIZ-1.7).
- 3.1.2 **Trader ID** *(new)*: a stable ID matching `^[a-z0-9_-]{1,64}$`, the same pattern as `backtester`'s `X-Requester` (`B4-api` AC-20), so it is passed through unchanged. Assigned by the admin with `asst trader add` (BIZ-2.1, `A0-runtime` AC-1), never chosen by the model.
- 3.1.3 *Dropped 2026-12-24: there is no chat app sender ID; the trader ID comes from the login session (3.1.4).*
- 3.1.4 **Login session** *(new)*: a trader's signed-in browser session; the only source of the trader ID for chat requests and tools (`A0-runtime` D-3).
- 3.1.5 **User profile** *(new)*: an Anthropic user profile (`uprof_` ID) stored per trader and sent with that trader's Anthropic requests, so a restriction applies to that trader only (`A0-runtime` D-5). Created when a second trader joins.

### 3.2 Trader setup

- 3.2.1 **Trader profile** *(new)*: the settings of BIZ-2.2. From A1, the profile holds language, tone, detail level, timezone and the trader's free-text instructions (D-10), which the trader sets on the chat app's Settings page or in conversation (BIZ-2.2.11); onboarding fills the rest later (A4.2). It lives in our database.
- 3.2.2 **Trading account** *(new)*: one of a trader's MT5 accounts, connected read-only (BIZ-2.3). It is not the demo account (glossary). Each one has **challenge rules** (glossary, BIZ-2.4).
- 3.2.3 **Account state** *(new)*: balance, equity and open positions of a trading account at a time, and its closed trades, all as the account source reports them (A0.4).
- 3.2.4 **Account source** *(new)*: the outside service that reads a trading account read-only through its investor password: Myfxbook (`A0-account-source` D-1); a paid source such as MetaApi is a later feature (8.5.5). Never our server's MT5 terminal (ARCH-3.7).

### 3.3 Coaching

- 3.3.1 **Discipline rule** *(new)*: a check over a trader's trades and the trader's risk rules (BIZ-2.2.6, BIZ-5.3), with a default threshold the trader can change (BIZ-5.7). Pure code.
- 3.3.2 **Discipline flag** and **challenge guard**: as in the glossary. Each is a stored finding with the data that triggered it, so a message can cite it.

### 3.4 Market context

- 3.4.1 **Calendar event** *(new)*: one economic calendar entry (time UTC, currency or country, impact, title), stored by `assistant` from the A0.5 source (ARCH-5.5).
- 3.4.2 **Market date** *(new)*: an expiration, a quarter, half-year or year end, a holiday or a bank holiday (BIZ-4.2). Holidays and bank holidays come from the calendar source; period ends and expirations (monthly CME options and quarterly futures of EUR, GBP and gold) from fixed rules built in block 11 (`A0-calendar` D-2).

### 3.5 Messages

- 3.5.1 **Proactive message** *(new)*: a message the assistant sends first (BIZ-9.1), added to one of the trader's chats. It has a type (alert, brief, warning, report-back), a trader, a dedupe key and a sent time. Every proactive message is stored.
- 3.5.2 **Fact bundle** *(new)*: the data `assistant` hands the model for one proactive message: the numbers, links and texts it may quote, and nothing else (2.4, D-6).
- 3.5.3 **Event cursor** *(new)*: the last `backtester` event ID that `assistant` handled (ARCH-5.6).
- 3.5.4 **Chat** *(new)*: one conversation of one trader in the chat app: messages, replies, thinking summaries and tool calls, stored in our database (`A0-runtime` D-8).
- 3.5.5 **Usage ledger** *(new)*: one entry per model call: trader, purpose (`chat`, `alert`, `brief`, `eval`, `review`, `warning`, `news`), provider, model, token counts, cost, request ID and time (`A0-runtime` D-7, `A2-discipline` D-7, `A2-challenge-guard` D-4, `A3-reminders` D-2).
- 3.5.6 **Assistant instructions** *(new)*: our default instructions, version-controlled files in `assistant/`, the same for every trader and first in every model request (`A0-runtime` D-10).
- 3.5.7 **Budget** *(new)*: a trader's monthly spending limit in USD, counted from the usage ledger by calendar month in UTC; when it is used up, chat replies stop and alerts, briefs and warnings go on (`A1-runtime-limits` D-1, D-2).
- 3.5.8 **Mark** *(new)*: the model's note that it waits for some of the trader's jobs; when all have ended, `assistant` starts one model turn in that chat, a **wake-up turn** (`A1-autonomous-analysis` D-2).

## 4. Architecture

### 4.1 Layers and modules

- 4.1.1 **[P]** Onion layers as in `backtester` (ARCH-4.1): `domain`, `app`, `adapters`, `entrypoints` in `assistant/src/assistant/`, enforced by import-linter (D-7). The `onion-architecture` skill gains an `assistant` section in block 3.
- 4.1.2 Module map **[P]**. Each block's plan sets the final names.

| Module | Layer | Owns | Interface (small) |
|---|---|---|---|
| `domain/traders` | domain | trader, login session, user profile ID, profile, trading account, challenge rules | value types |
| `domain/discipline` | domain | discipline rules, defaults, flags | `evaluate(trades, rules) -> list[Flag]` |
| `domain/guard` | domain | drawdown math per challenge rules | `check(state, rules) -> Warning \| None` |
| `domain/context` | domain | calendar events, market dates, news windows | `window(events, t, rules)` |
| `domain/messages` | domain | chat, message, proactive message, dedupe, fact bundle | value types |
| `domain/usage` | domain | usage ledger entry, purpose, price table | `cost(usage, prices)` |
| `app/usecases` | app | log in, chat turn (the agent loop), connect account, sync account state, handle event, build brief, send message; ports `Model`, `Backtester`, `Store` | one function per use case |
| `adapters/model` | adapters | Anthropic, OpenRouter and the scripted fake | satisfies `Model` |
| `adapters/backtester` | adapters | REST client from `backtester/contract/v1.json`, MCP client from `mcp-v1.json` | satisfies `Backtester` |
| `adapters/accounts` | adapters | Myfxbook client of the account source (`A0-account-source` D-1) | plain client; an `AccountSource` port only when a second source is added (8.5.5, ARCH-4.3) |
| `adapters/calendar` | adapters | client of the A0.5 source (`A0-calendar` D-1) | plain client; a `CalendarSource` port only when a second source is added (ARCH-4.3) |
| `adapters/webpush` | adapters | encrypted sends to the browsers' push services (`A3-push` D-1) | satisfies `PushSender`; the other implementation is a test fake |
| `adapters/store` | adapters | SQLite | satisfies `Store` |
| `entrypoints/*` | entrypoints | chat API and the served chat app, webhook receiver, scheduler, `asst` CLI, composition root | processes (4.2) |

- 4.1.3 Outside the Python package **[P]**: `assistant/web/` holds the chat app (`A0-runtime` D-9) and, from the design round on, its `DESIGN.md` (D-11); `assistant/instructions/` holds the assistant instructions and its own skills (3.5.6, A0.7.2); `assistant/evals/` holds the A1.4 conversations (4.8.3).

### 4.2 Runtime processes

```mermaid
flowchart LR
    TR["trader<br/>browser"] -- "HTTPS, login" --> CORE
    subgraph asst["compose project assistant"]
        CORE["assistant<br/>chat app · chat API · agent loop<br/>webhook · scheduler"]
        DB[("SQLite volume")]
        CORE --- DB
    end
    subgraph trading["Docker network trading"]
        BT["backtester:8000<br/>REST + MCP"]
    end
    CORE -- "Messages API" --> LLM["Claude API<br/>(OpenRouter on local only)"]
    CORE -- "REST v1, MCP, X-Requester from session" --> BT
    BT -- "webhook AGENTS_WEBHOOK_URL" --> CORE
    CORE --> ACC["account source (A0.4)"]
    CORE --> CAL["calendar source (A0.5)"]
```

- 4.2.1 **[P]** One service, `assistant`, in its compose project: one Python process with the chat API, the served chat app, the agent loop, the webhook receiver and the scheduler (D-5). It may not be named `api` or `worker` on the `trading` network (root `INSIGHTS.md`, 2026-12-13), and joins `trading` (ARCH-6.11). Its chat is reached over public HTTPS (block 3).
- 4.2.2 The agent loop takes the trader ID from the login session and gives it to every tool, and sets `backtester`'s `X-Requester` from it; the model can change neither (D-2, D-4).
- 4.2.3 `assistant` reaches `backtester` only through REST v1, MCP and the event feed (ARCH-5.1, ARCH-1.6); backtest tools go through `backtester`'s MCP (D-4).
- 4.2.4 On start, `assistant` reads `GET /api/v1/events?after=<cursor>` before it takes webhooks, so events sent while it was down are not lost. It drops event IDs at or below the cursor (ARCH-5.6).

### 4.3 Storage

- 4.3.1 **[P]** One SQLite file in WAL mode on a volume (D-8). It holds traders, their login sessions and user profile IDs, chats, the usage ledger, profiles, trading accounts with challenge rules, account states and closed trades, flags and warnings, calendar events, proactive messages, the event cursor, scheduler state, and the push key pair with the devices' push subscriptions (`A3-push` D-2).
- 4.3.2 Every table with trader data has a trader ID column, and every use case filters by it (2.6). A test reads each tool as trader A and checks that no row of trader B is returned.
- 4.3.3 **[P]** Credentials for a trading account never enter chat, the model or logs (D-9). The account source holds them, and `assistant` stores only the source's account ID (`A0-account-source` D-3). *Refined 2026-12-28 by `A2-accounts` D-1: every account sits under our one Myfxbook login, which only the admin uses.*
- 4.3.4 Chats and what the assistant "remembers" (BIZ-8.3) are in our database, so A4.3 can show and delete them (BIZ-8.4); the provider keeps no conversation state for us (`A0-runtime` D-8).
- 4.3.5 Backups follow `backtester`'s pattern **[P]**: the SQLite file in the daily `restic` backup (ARCH-6.9), set up in block 3.

### 4.4 Data flow

```mermaid
flowchart LR
    MSG["trader message"] --> RT["agent loop turn"]
    RT -- tools --> CORE["use cases"]
    RT -- "backtest tools" --> BTM["backtester MCP"]
    RT --> LED["usage ledger"]
    EV["backtester events"] --> H["handle event"]
    POLL["account source poll"] --> SYNC["sync account state"] --> RULES["discipline · guard"]
    CALF["calendar fetch"] --> CTX["news windows · brief"]
    SCH["scheduler"] --> CTX
    H & RULES & CTX --> FB["fact bundle"] --> SEND["send message<br/>dedupe, then a turn in the chat"]
```

- 4.4.1 Use cases, one function each **[P]**: `connect_trader`, `set_profile`, `connect_account`, `sync_account_state`, `evaluate_discipline`, `check_guard`, `fetch_calendar`, `handle_event`, `build_brief`, `send_message`, and the queries the MCP tools answer.
- 4.4.2 `handle_event` by type: `job.finished` goes to the event's requester as a report-back with the run link (BTS-1.13), and ends the job's waits in marks (3.5.8); `live_run.problem` goes to the admin; `trade_signal` and `strategy_signal` are stored and wait for A4.1; any other type is ignored (ARCH-5.6). *Changed by `A1-backtests-in-chat` D-2, 2026-12-26: a `job.finished` report-back goes to each chat whose `run_backtest` returned the job, as a notice with the job's final result card and one fixed line, made with no model call.*
- 4.4.3 `send_message` order: build the fact bundle → dedupe by key → (from A4.3, quiet hours and mutes) → model turn in the trader's chat → store the sent message (the chat app shows it live, `A0-runtime` AC-25).

### 4.5 Tools the model sees

- 4.5.1 **`backtester` MCP** (`backtester/contract/mcp-v1.json`), called by our agent loop as an MCP client (D-4). **[P]** The loop offers a subset per stage: in A1, listing strategies and types, reading a schema and a strategy config (`get_strategy_config`), listing datasets and their versions (`list_datasets`, `get_dataset_versions`), running a backtest, reading a job, finding runs, run summaries, trades, breakdowns and comparisons, and listing live runs. `list_jobs` is offered with every requester's jobs, and `cancel_job` for the trader's own jobs only, checked by our loop (`A1-backtests-in-chat` D-5, AC-36).
- 4.5.2 **Our own tools** **[P]**: a few task-shaped tools with compact answers (skill `mcp-builder` for their shape), called in-process by the loop: `current_time` (A0), `get_profile` and `update_profile` (BIZ-2.2.11; `update_profile` never changes the free-text instructions, D-10), and the mark tool (3.5.8, `A1-autonomous-analysis` AC-8), from A2 `get_account_state`, `get_account_trades` (named apart from `backtester`'s `get_trades`, which A1 offers), `get_flags`, `get_discipline_rules` and `update_discipline_rules` (`A2-discipline` D-1), `get_challenge` and `set_challenge_rules` (`A2-challenge-guard` D-1); from A3 `get_calendar` and `get_market_dates` (`A3-reminders` D-4). Every tool is bound to the trader of the session (2.2).
- 4.5.3 Run links carry `?lang=` from the trader's profile (BTS-1.45).
- 4.5.4 **Code execution**: Anthropic's code execution sandbox, whose code calls `current_time` and the `backtester` tools through our loop, `cancel_job` only on the trader's own jobs, with the requester from the session; only `backtester` data reaches it (`A1-autonomous-analysis` D-1, D-4).

### 4.6 Proactive messages

- 4.6.1 **[P]** `assistant` starts a model turn in one of the trader's chats with the fact bundle (D-6). The message then stays in the chat, so the trader can ask about it. Trade reviews go into two standing chats per trader, Trade reviews and Discipline alerts, made at their first message (`A2-discipline` D-4). Morning briefs go into one standing Morning brief chat per trader, made at the first brief (`A3-morning-brief` D-1). News warnings go into the same chat, made at the first of either (`A3-reminders` D-2).
- 4.6.2 The chat app shows a message the service adds without a reload (`A0-runtime` AC-25). A notice, or a turn the service started that ends complete, is also pushed to each device where its trader turned push on, so it reaches a trader whose browser is closed; the notification shows the chat's title and the start of the message (`A3-push` D-1, D-4).
- 4.6.3 Times shown to a trader are in the trader's profile timezone with its UTC offset. Storage and every API stay UTC (ARCH-7.6, `backtester/main-spec` 4.7.5). The founder's timezone is `Europe/Kyiv`.
- 4.6.4 A wake-up turn (3.5.8) is a model turn in the chat that made the mark, with the model and effort of the trader's message that started the task, and counts in the budget (`A1-autonomous-analysis` AC-10, AC-12).

### 4.7 Account monitoring

- 4.7.1 The account source is never our server's MT5 terminal (ARCH-3.7, A0.4). Block 2 tries Myfxbook (`A0-account-source` D-1) and measures what it gives: positions, closed trades, balance and equity history, latency, polling limits and cost per account. MetaApi, which needs payment, is a later feature (8.5.5).
- 4.7.2 **[P]** `assistant` polls each connected account on an interval that block 7 sets from the rate limits and refresh delay block 2 measures (`A0-account-source` AC-17, AC-19). Discipline and guard checks run on each new state (2.3). *Settled 2026-12-28 by `A2-accounts` D-3: every 15 min, start to start, for every connected account; positions and history are read only when Myfxbook's update time changed (D-2: the tools read our store, never Myfxbook).*
- 4.7.3 **[P]** The assistant instructions (3.5.6) state the account source's known limits, so the assistant never presents what it reads as the trader's full or current account state, and says so when a question needs what the source can't give (founder, 2026-12-25). For Myfxbook these are the limits the guide `docs/guides/account-source.md` records: updates hours apart (usually 3.5–5.5 h, guide 4.2, 4.3), no leverage, a closed trade's stop loss and take profit often missing (`A2-closed-trade-values`), at most the last 50 history entries (AC-23), and broker-time stamps without a zone (D-4). An answer built on account data names when the source last updated the account (AC-7). Block 7 writes the limits into the instructions from the guide and keeps them in step when the guide changes.

### 4.8 Cross-cutting

- 4.8.1 **Logs**: structured JSON lines with trader ID, chat ID and provider request ID; never credentials, passwords, message text or thinking (`A0-runtime` 7.2). `health` reports the `backtester` link, the event feed state (`A1-backtests-in-chat` AC-32), the last account poll and the last calendar fetch.
- 4.8.2 **Untrusted inputs**:
  - trader chat text: it may try to make the model act for another trader or invent numbers. Defended by 2.2 and 2.4, not by prompt wording.
  - the trader's free-text instructions: only the trader writes them, on the Settings page; no tool writes them, so text in a tool result can't plant them (D-10). They change only that trader's chats.
  - calendar texts and account source strings: data, never instructions, quoted as data in fact bundles.
  - `backtester` event payloads: validated against the v1 envelope; unknown types are ignored.
  - tool arguments: validated in `assistant` as the API validates them.
- 4.8.3 **Tests**:
  - domain: unit tests for discipline rules, guard math and news windows on fixed trades and events;
  - contract tests against `backtester/contract/v1.json` and `mcp-v1.json` (ARCH-5.1);
  - isolation check: two test traders, from block 1 (`A0-runtime` AC-13), run by `./deploy.sh <target>` on every deploy (`A0-runtime` AC-41);
  - behaviour evals (A1.4) in `assistant/evals/`: fixed conversations run against a target, checking that numbers match tool results, that the tone matches the profile and that no other trader's data appears. They test the default behaviour only, never a trader's own instructions (D-10), and run on the production model (`A0-runtime` D-6). They run once after implementing a change to the assistant's behaviour and in the stage check, not on every deploy; their tone judge may run on OpenRouter (`A1-evals` D-2, D-3).

## 5. Decisions

- **D-1** **[P]** `assistant` owns all trader data, chats and rules; the model gets only what one request needs (2.1). Why: isolation then lives in our code (`A0-runtime` D-2), and the provider can change (`A0-runtime` D-4). Rejected: profiles and rules in OpenClaw memory files, because one shared agent is not a security boundary (A0.2.1) and the data would be lost on a runtime swap. *Rewritten 2026-12-24 for `A0-runtime` D-2: the runtime is our own.*
- **D-2** **[P]** The trader ID reaches tools from the login session, and never as a tool argument (2.2). *Rewritten 2026-12-24 for `A0-runtime` D-3: it came from an OpenClaw agent's configuration or the channel.* Why: same reason as `B4-mcp` D-2, since the model could write any ID. Rejected: a `trader_id` argument checked against the session, which leaves a second path to get wrong.
- **D-3** **[P]** Discipline flags, guard warnings and news windows are computed in code; the model only words them (2.3). Why: the checks are then testable and repeatable, and BIZ-3.5 holds for coaching too. Rejected: asking the model whether a trade broke a rule, which gives answers that vary and can't be tested.
- **D-4** **[P]** Our agent loop calls `backtester`'s MCP as a client, with `X-Requester` set from the session's trader ID (4.2.2), and REST for events and fact bundles. Why: `backtester`'s MCP is already thin and contract-tested (ARCH-5.1), and its tool schemas can be offered to the model as they are. Rejected: our own wrapper tool per backtest endpoint, kept for when per-trader run visibility needs filtering (6.2). *Rewritten 2026-12-24 for `A0-runtime` D-2: the header was fixed per OpenClaw agent.*
- **D-5** **[P]** One `assistant` process (asyncio) holds the chat API, the agent loop, the webhook receiver and the scheduler (4.2.1). Why: the work is input-output bound and small, so a second process adds nothing yet. Rejected: separate `worker` and scheduler services as in `backtester` D-7, which fit CPU-bound backtests, not this.
- **D-6** **[P]** A proactive message is a model turn that `assistant` starts with a fact bundle (4.6.1). Why: the trader's tone and language apply, and the message stays in the conversation. Rejected: fixed templates added to the chat outside the conversation, which the model would not know about. Templates stay the fallback if token cost (2.8) needs them for high-volume alerts (A4.1). *Changed by `A1-backtests-in-chat` D-2, 2026-12-26: report-backs on `job.finished` are a notice with the final result card and a fixed line, with no model turn; alerts and briefs keep this decision.*
- **D-7** **[P]** Onion layers as in `backtester`, with import-linter (4.1.1). Why: `assistant` talks to many outside systems (model providers, `backtester`, account source, calendar, SQLite), and the rules must be testable without them. Rejected: flat modules, where a runtime or source swap reaches into the rules.
- **D-8** **[P]** SQLite only, with no Parquet or file stores (4.3.1). Why: the data is small rows per trader and is queried by trader and time.
- **D-9** **[P]** Credentials for trading accounts are entered outside chat, on a one-time link `assistant` serves, or held by the account source (4.3.3). Why: chat history and model context are not places for passwords, even read-only ones. Rejected: typing the investor password in chat, which BIZ-2.3 does not require. Settled in block 7. *Refined 2026-12-25 by `A0-account-source` D-3: the account source holds the investor password; in that spike the founder enters it on the source's own site.* *Settled 2026-12-28 by `A2-accounts` D-1: only the admin connects accounts, adding each on Myfxbook's site with its investor password under our one Myfxbook login and linking it with `asst account add`; no one-time link and no trader-facing connect flow.*
- **D-10** A trader can customize their assistant on the chat app's Settings page: the profile fields of 3.2.1 and free-text instructions, which follow the assistant instructions in each request (`A0-runtime` AC-31). The trader may change the default behaviour entirely; that is the trader's choice and risk, and evals test only our default (founder, 2026-12-24). Only the trader writes the free-text instructions: no tool, `update_profile` included, changes them. **[P]** They are capped at 1,500 characters. Why: traders want their own tone and behaviour; the account risk of a misused instruction is limited to that trader by user profiles (3.1.5, `A0-runtime` D-5), which every trader but the founder has before using the assistant. Rejected: fixed tone options only — too narrow for the founder's aim; instructions the model can write — text in a tool result could then plant lasting instructions. Built in block 13 (`A1-settings`, `A1-backtests-in-chat` D-1).
- **D-11** The chat app's look is made in Claude Design, a Design artifact in Claude, after block 1 (`A0-runtime`) and before block 5 (`A1-backtests-in-chat`), by the flow of skill `ui-design`; on the founder's approval it is written to `assistant/web/DESIGN.md` and the shadcn theme (founder, 2026-12-24). The round designs the backtest result cards and Settings that blocks 5 and 13 add against the running chat, and may restyle block 1's screens. Until then the chat has assistant-ui's standard layout with the colours and type of `backtester/web/DESIGN.md` (`A0-runtime` D-9). **[P]** The design starts from those colours and type, so both apps read as one product. Why: the chat is the screen traders use every day, and its distinctive parts (backtest result cards, Settings) are domain screens, not the library's default layout. Accepted cost: some chat screens may be restyled in block 14 (`A1-chat-restyle`). Rejected: a design round before block 1 — little to design then, and the distinctive screens are in block 5; no design round at all — the block 5 screens have no library default. *Changed 2026-12-24 (founder): the round was before block 1.*
- **D-12** The trader can pick the model for a chat message in the chat app; the default is `claude-sonnet-5-6` (founder, 2026-12-26). **[P]** The picker is in the composer and its choice applies to the messages sent after it until it is changed; it offers the Anthropic models that have a row in the price table (`A0-runtime` AC-28), so every call stays priced, and the usage ledger already records the model per call (3.5.5). Proactive messages and the deploy-gating evals use the default model (`A0-runtime` D-6). Why: a hard question may be worth a stronger model and a simple one a cheaper one, and the trader decides that per message. Rejected: one model per target in `MODEL` only — the trader can't choose. Built in block 13 (`A1-settings`). *Extended 2026-12-26 (founder): the trader also picks the effort level in the composer, beside the model: the levels the chosen model supports, `medium` by default, applying to the messages after it as the model does; wake-up turns use the model and effort of the message that started the task (`A1-autonomous-analysis` AC-12).*
- **D-13** The assistant behaves like standard Claude, with as few limits as possible; its goal includes end-to-end strategy analysis and finding the best strategy config on its own (BIZ-6.2) (founder, 2026-12-26). Only these limits stay: identity from the login (2.2); no orders and no starting or stopping live runs (2.5, ARCH-5.2); every number from a tool result or from code run on tool results (2.4, ARCH-7.3); the trader's monthly budget (3.5.7); `backtester`'s own limits, given to the model as facts (`A1-backtests-in-chat` D-4). Our agent loop stays (`A0-runtime` D-2). Why: small fixed limits ended tasks halfway and made the assistant far weaker than Claude itself; the budget bounds the cost where it matters. Rejected: the 20-round cap, the 30 s wait and report-backs only (`A0-runtime` AC-22, `A1-backtests-in-chat` AC-6, D-2) — each a guess at the cost guard; Claude Managed Agents or the Claude Agent SDK as the runtime — user profiles (`A0-runtime` D-5, `A1-autonomous-analysis` D-1).
- **D-14** Behaviour rules in the assistant instructions are principles with defaults, never fixed limits on the model's judgement: the model may depart from a default when the task calls for it, and says which and why in its reply (founder, 2026-12-26). Fixed numbers stay only for safety ceilings (tool rounds, wake-ups in a row, the budget, waiting time), for product rules the founder set (BIZ-3.5 and 2.4: numbers from tools; BTS-1.16: asking before a short history), and for limits of outside systems (`backtester`'s, given as facts). A spec that adds an instruction states its principle and its defaults (`A1-autonomous-analysis` D-6). Why: Claude judges a case better than a threshold set in advance, and defaults keep a baseline that evals and reports can check. Rejected: fixed thresholds — wrong for every case they weren't set for; no defaults — each reply would use its own standard.

## 6. Gaps

Things the build needs that no requirement or stage item covers yet. The requirements stay as they are; each gap is raised with the founder in the interview of the block it affects.

- 6.1 **Numbers that are not backtest stats.** ARCH-7.3 and CLAUDE.md say every stat comes from a backtest result, but account balances, drawdown distance, calendar data and "expected volatility" (BIZ-4.1) do not. **[P]** Read ARCH-7.3 as "every strategy stat" and add 2.4's rule for other numbers. Raised in block 5 (A1), since it changes ARCH-7.3; settled by `A1-backtests-in-chat` D-6. BIZ-4.1's expected volatility: settled by `A3-morning-brief` D-2, stated in words from the stored calendar's high-impact events, with no figure.
- 6.2 **Per-trader run visibility.** `backtester` shows every run and job to every caller (BTS-1.22), so through MCP one trader could see, or with `cancel_job` cancel, another trader's backtest. That is harmless while only the founder uses the product, but BIZ-1.2 needs it closed before a second trader (A4.4): filter in `backtester` (B5.7) or proxy through `assistant` (D-4). *`cancel_job` closed 2026-12-26: our loop cancels only the trader's own jobs (`A1-backtests-in-chat` AC-36); seeing others' runs and jobs stays open.*
- 6.3 **Profile before onboarding.** The A1.4 evals check tone against the trader's setting, but onboarding is A4.2. In block 13 the trader sets language, tone, detail, timezone and free-text instructions on the Settings page or in conversation (D-10); A4.2 later fills the same profile in conversation. Covered by BIZ-2.2.13 (2026-12-24).
- 6.4 **Trader connection (BIZ-2.1).** Only stage A4.2 lists it. Until then, the admin creates a trader with `asst trader add` (`A0-runtime` AC-1).
- 6.6 **Push notifications.** Proactive messages (BIZ-9.1) reach a trader whose browser is closed only through push notifications (BIZ-10.3), which no stage item covers. **[P]** Web Push from the chat app installed on the phone, block 12, before A3. Settled by `A3-push` D-1.
- 6.7 **Invented numbers by the trader's choice.** ARCH-7.3 says every stat comes from a backtest result, never from the model; a trader's own instructions (D-10) could ask the model to estimate. **[P]** The invariant holds for everything we build and test: tools return only real results, and our default never estimates. What the model writes under a trader's own instructions is the trader's choice; ARCH-7.3 gets a note saying so in block 13. Settled by `A1-settings` D-2.
- 6.5 **Founder as requester.** UI runs record `admin` (`B4-api` AC-20). **[P]** The founder's chat runs record the founder's trader ID, so runs from chat and runs from the UI stay apart. Settled in block 5 (`A1-backtests-in-chat` AC-3).

## 7. Open questions

- 7.1 *Answered 2026-12-24: our own agent loop on the Claude API; OpenClaw dropped (`A0-runtime` D-2).*
- 7.2 *Answered 2026-12-24: our own web chat app (`A0-runtime` D-1).*
- 7.3 Account source and its cost per account (A0.4, block 2). Fixed 2026-12-25: Myfxbook, free; MetaApi dropped for now, since it needs payment (`A0-account-source` D-1, 8.5.5); the spike's guide gives the result.
- 7.4 Calendar source (A0.5, block 4). Fixed 2026-12-25: Forex Factory's weekly feed, free and with no key; financecalendar.com dropped, since it gives no currency and no earlier days of the week (`A0-calendar` D-1, D-5); the spike's guide `docs/guides/calendar-source.md` gives the result.
- 7.5 *Answered 2026-12-24: Anthropic with the founder's key, `claude-sonnet-5-6` **[P]** in production, OpenRouter on `local` only (`A0-runtime` D-4–D-6). Per-trader budgets and caps come with plans (`A0-runtime` D-7); *changed 2026-12-26: a monthly budget per trader comes in A1 (`A1-runtime-limits` D-1).* Extended 2026-12-26: `claude-sonnet-5-6` is the default, and the trader can pick another model in chat (D-12).*

## 8. Building blocks

Each row is one future spec folder, in build order. "Needs" names the blocks that must be `done` first. A row whose plan would need more than 8 steps is split when it is specified.

### 8.1 Stage A0: spikes and preparation

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 3 | `A0-skeleton` | A0.6, A0.7 | — | `assistant/` package with layers and import-linter; compose with one `assistant` service on `trading`; shared proxy project `proxy/` with the chat's public HTTPS address (`A0-skeleton` D-1); `deploy.sh`, `status.sh`, `logs.sh`, `stop.sh` for `local` and `server` (skill `deploy-ops`); health; SQLite and backup; `assistant` section in skill `onion-architecture` (A0.7.1 dropped 2026-12-25) |
| 1 | `A0-runtime` | A0.1, A0.2, A0.3 | 3 | login and `asst` trader commands; web chat app in assistant-ui's standard layout (`A0-runtime` D-9) with streamed replies, thinking summaries, tool-call activity, chat list and history; agent loop with `current_time`; model port (Anthropic, OpenRouter on `local`, fake); usage ledger and `asst usage`; user profile ID stored and sent; isolation check on two test traders run on every deploy |
| 2 | `A0-account-source` | A0.4 | — | Myfxbook on its free tier (`A0-account-source` D-1); `asst account list` and `asst account probe`, read-only; a test account's positions, closed trades, balance and equity read through its investor password; refresh delay and limits measured; MetaApi's prices recorded as the paid alternative, not built; the investor password held by the source (D-9, `A0-account-source` D-3); guide `docs/guides/account-source.md` |
| 4 | `A0-calendar` | A0.5 | 3 | source chosen; calendar events fetched daily and stored in `assistant`; market dates (3.4.2); guide entry for the source |

- 8.1.1 Block 2 is a source-choice spike; block 1 stopped being one when the runtime was decided (1.5). The spike spec writes its decision rule and the places its results go before testing starts: decisions in the spec's Decisions; measured facts in `assistant/INSIGHTS.md`; how-tos in `docs/guides/`; the runtime choice in ARCH-1.3 (conventions 5.6). A criterion records a result; it does not require a pass, so a negative result still closes the spike.
- 8.1.2 Block 3 comes first since 2026-12-24: the runtime is our own code, so block 1 needs the package and the deploy. Block 2 can run beside block 3. Block 4's source research can start before block 3 is done. A0 is done when its "Done when" holds on the server.
- 8.1.3 *Dropped 2026-12-24: block 1 builds our own chat (`A0-runtime`), so A0's "Done when" is met by its isolation check.*

### 8.2 Stage A1: assistant and backtests

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| — | design (activity, not a spec) | — | 1 | Design artifact in Claude (Claude Design) and `assistant/web/DESIGN.md` for the chat app, made against the running chat: backtest result card, Settings page, and the block 1 screens it restyles (login, chat with a streamed reply, thinking summary and tool-call activity, chat list); desktop and phone (390 px), light and dark (skill `ui-design`, D-11) |
| 5 | `A1-backtests-in-chat` | A1.1, A1.2, A1.3 | 1, design | backtest tools of 4.5.1 in chat, `list_jobs` included, with backtest result cards; model facts on `backtester`'s limits (`A1-backtests-in-chat` D-4); event cursor with catch-up and webhook, contract tests; report-back on `job.finished` as a notice with the final card and no model call (`A1-backtests-in-chat` D-2); settles 6.1 and 6.5 |
| 13 | `A1-settings` | — (starts 6.3) | 5 | the founder's profile and Settings page with free-text instructions (6.3, D-10); `get_profile`, `update_profile`; model picker in the composer, Sonnet by default (D-12); run links with `?lang=` from the profile (4.5.3); settles 6.7 |
| 14 | `A1-chat-restyle` | — | 1, design | the chat screens the design restyles (D-11): login, thread, activity rows, chat list, states, to `assistant/web/DESIGN.md` |
| 15 | `A1-runtime-limits` | A1.6 | 1 | monthly budget per trader from the usage ledger, set with `asst trader set-budget` and a target default; replies up to 500 tool rounds; compaction of long chats on Anthropic (D-13) |
| 16 | `A1-autonomous-analysis` | A1.5 | 5, 15 | code execution with calls to our tools, shown in the chat; marks and wake-up turns (3.5.8); the parameter-search method in the instructions; one request ends in a chosen config with its in-sample and out-of-sample runs on the server (D-13) |
| 6 | `A1-evals` | A1.4 | 5, 13 | `assistant/evals/`: fixed conversations for numbers, tone and isolation, run against a target, and part of the stage check |

- 8.2.1 Block 5 was split into blocks 5, 13 and 14 on 2026-12-26 (`A1-backtests-in-chat` D-1). Block 14 can run beside blocks 5 and 13.
- 8.2.2 Blocks 15 and 16 were added on 2026-12-26 (D-13). Block 15 can run beside block 5; block 16 follows both.

### 8.3 Stage A2: accounts and discipline

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 7 | `A2-accounts` | A2.1 | 2, 5 | connecting a trading account outside chat (D-9); polling account state into `assistant`; `get_account_state`, `get_account_trades`; the account source's known limits in the assistant instructions (4.7.3) |
| 8 | `A2-discipline` | A2.2 | 7 | discipline rules with defaults and trader overrides; a trade review message after each closed trade; flags stored and messaged |
| 9 | `A2-challenge-guard` | A2.3 | 7, 8 | challenge rules per account (BIZ-2.4); warnings as daily and max drawdown near their limits, once per level |

- 8.3.1 *Dropped (`A2-challenge-guard` D-8): block 9 needs block 8.*

### 8.4 Stage A3: market context

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 10 | `A3-morning-brief` | A3.1 | 4, 5 | the brief at the profile's time on trading days: calendar events, holidays, and the demo live and signal runs since the last brief from `backtester` (summary `since`, B3.11) |
| 11 | `A3-reminders` | A3.2 | 4, 7, 10 | reminders for market dates; a warning before high-impact news, marked when the trader has open positions |
| 12 | `A3-push` | — (6.6) | 1 | Web Push for proactive messages from the chat app installed on desktop or phone (BIZ-10.3) |
| 17 | `A3-spending-report` | — | 1, 6, 8, 10, 11, 16 | "A3: spending report: model cost by trader, time and type": the spending type of each model call in the usage ledger; `asst usage --by` groups cost by trader, day, week or month, and type, with a description of each type; a Claude Code skill that runs the report and explains it |

### 8.5 Stage A4: later

Not specified now. What the design keeps open for each:

- 8.5.1 A4.1 pattern alerts: `trade_signal` and `strategy_signal` events are already stored (4.4.2). Alerts filter them by each trader's instruments, patterns and sessions (BIZ-3.6) and quote the event's `tier` and `backtest` link. The token cost may call for templates (D-6).
- 8.5.2 A4.2 onboarding: a conversation that fills the same profile the admin sets in A1 (6.3).
- 8.5.3 A4.3 memory and notification controls: memory is in `assistant` (4.3.4); quiet hours and mutes plug into `send_message` (4.4.3).
- 8.5.4 A4.4 more traders: close 6.2 first, create each trader's user profile before their first request (3.1.5), then let traders connect themselves instead of the admin's CLI (6.4).
- 8.5.5 Paid account source (no stage item yet): MetaApi as a second account source, for when paying per account is accepted. Block 2 dropped it because it needs payment and can't be checked without paying (`A0-account-source` D-1); the guide `docs/guides/account-source.md` holds its prices and terms. Adding it brings a source choice and the `AccountSource` port (ARCH-4.3); A2-accounts or a later spec decides.

### 8.6 Order at a glance

```mermaid
flowchart LR
    b3[3 skeleton] --> b1[1 runtime]
    b1 --> design[design] --> b5[5 backtests-in-chat]
    b5 --> b13[13 settings] --> b6[6 evals]
    b1 --> b15[15 runtime-limits]
    b5 & b15 --> b16[16 autonomous-analysis]
    design --> b14[14 chat-restyle]
    b3 --> b4[4 calendar]
    b2[2 account-source]
    b1 --> b12[12 push]
    b2 & b5 --> b7[7 accounts] --> b8[8 discipline] & b9[9 challenge-guard]
    b4 & b5 --> b10[10 morning-brief]
    b4 & b7 & b10 --> b11[11 reminders]
    b6 & b8 & b11 & b16 --> b17[17 spending-report]
```

- 8.6.1 Stage order stays as in `roadmap-assistant.md` §2 (A0 → A1 → A2 → A3 → A4). `backtester` already meets A1's need for B4 (`roadmap.md` 6.2).
- 8.6.2 Next step: `spec-creator` for block 3, `A0-skeleton`, so block 1 (`A0-runtime`, specified 2026-12-24) can be built on it; block 2, `A0-account-source`, in parallel. The chat app's design (D-11) follows block 1.
