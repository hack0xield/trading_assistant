# Assistant main spec: how `assistant` is built

- Status: draft
- Scope: project `assistant`, stages A0–A4 (`roadmap-assistant.md`)
- Kind: global plan, not a feature spec. It has no acceptance criteria and is never implemented directly. Each building block in §8 becomes one feature spec through `spec-creator`, which cites this file (`assistant/main-spec D-2`, `assistant/main-spec 4.3`).

## 1. Use

- 1.1 What and why stay where they are: requirements in `product.md` (BIZ), stage items and "Done when" in `roadmap-assistant.md`, cross-project structure in `architecture.md` (ARCH), the `backtester` contract in ARCH-5 and `backtester/contract/`. This file says how `assistant` is built and in what order. It cites those IDs and never restates them.
- 1.2 Each block in §8 owns the stage items listed for it, and its spec covers exactly those items. A block that only starts an item names it in its Goals and leaves it to the block that owns it.
- 1.3 A block's spec may refine the decisions here, but never silently contradict them. A spec that needs a different decision says so in its own `D-n` and names the decision here that it replaces. This file is then updated to match.
- 1.4 Items marked **[P]** are Claude's proposals. Each is settled at the latest in the interview of the first block that depends on it.
- 1.5 The agent runtime is chosen in A0 (A0.2.6). Everything here except 4.2.2 and the parts marked *runtime* holds for any of the A0.2.5 options. If block 1 picks something other than option **a**, block 1's spec updates those parts.

## 2. Principles

- 2.1 **The runtime is a shell.** The agent runtime holds the conversation, the model, the skills and the chat channel. Trader data, rules and every computation live in our own service, `core`, which the runtime reaches only through tools (A0.2.4, D-1). Changing the runtime later (A0.2.5 **c**) replaces the shell and keeps the core.
- 2.2 **Identity comes from the channel, never from the model.** Each tool call is bound to the trader ID that the runtime's configuration gives for the sender. No tool takes a trader ID as an argument (A0.2.3, `B4-mcp` D-2, D-2).
- 2.3 **Rules in code, words in the model.** Whether a rule was broken, a limit is near or a news window is open is decided in Python from stored data. The model explains and words the result; it never decides it (D-3).
- 2.4 **Every number comes from a tool.** Every number in a message is quoted from a tool result or a fact bundle (3.5.2): strategy stats from `backtester` (ARCH-7.3, BIZ-3.5), account figures from the account source, events from the calendar. The A1.4 evals check this.
- 2.5 **Read-only toward traders.** The assistant never places orders (BIZ-1.5). It never starts or stops live runs, and the MCP access cannot either (ARCH-5.2).
- 2.6 **Single user first, multi-user by design** (ARCH-7.1). Every stored row is keyed by trader ID from the start. Login, roles and per-user limits wait.
- 2.7 **Minimal first.** Each block builds the smallest version that meets its "Done when". Extras go to A4 or a later list.
- 2.8 **Tokens are the main running cost** (`docs/README.md` 9.3). Tools return compact answers, and a proactive message starts a model turn only where the wording needs the model (D-6).

## 3. Core concepts

The terms code uses. Terms already in `docs/glossary.md` keep their meaning. A term marked *new* goes into the glossary in the spec that introduces it.

### 3.1 People and identity

- 3.1.1 **Trader**, **admin**, **requester**: as in the glossary. The founder is both admin and the first trader (BIZ-1.7).
- 3.1.2 **Trader ID** *(new)*: a stable ID matching `^[a-z0-9_-]{1,64}$`, the same pattern as `backtester`'s `X-Requester` (`B4-api` AC-20), so it is passed through unchanged. **[P]** Assigned when a trader is connected (BIZ-2.1), never chosen by the model.
- 3.1.3 **Channel identity** *(new)*: the chat app's sender ID. `core` maps it to one trader ID. Block 1 decides how the runtime carries it to tools (A0.2.3).

### 3.2 Trader setup

- 3.2.1 **Trader profile** *(new)*: the settings of BIZ-2.2. From A1, the profile holds only language, tone, detail level and timezone, set by the admin; onboarding fills the rest later (A4.2). It lives in `core`, never only in runtime memory (A0.2.4).
- 3.2.2 **Trading account** *(new)*: one of a trader's MT5 accounts, connected read-only (BIZ-2.3). It is not the demo account (glossary). Each one has **challenge rules** (glossary, BIZ-2.4).
- 3.2.3 **Account state** *(new)*: balance, equity and open positions of a trading account at a time, and its closed trades, all as the account source reports them (A0.4).

### 3.3 Coaching

- 3.3.1 **Discipline rule** *(new)*: a check over a trader's trades and the trader's risk rules (BIZ-2.2.6, BIZ-5.3), with a default threshold the trader can change (BIZ-5.7). Pure code.
- 3.3.2 **Discipline flag** and **challenge guard**: as in the glossary. Each is a stored finding with the data that triggered it, so a message can cite it.

### 3.4 Market context

- 3.4.1 **Calendar event** *(new)*: one economic calendar entry (time UTC, currency or country, impact, title), stored by `core` from the A0.5 source (ARCH-5.5).
- 3.4.2 **Market date** *(new)*: an expiration, a quarter, half-year or year end, a holiday or a bank holiday (BIZ-4.2). Block 4 decides whether these come from the calendar source or from fixed rules.

### 3.5 Messages

- 3.5.1 **Proactive message** *(new)*: a message the assistant sends first (BIZ-9.1). It has a type (alert, brief, warning, report-back), a trader, a dedupe key and a sent time. Every proactive message is stored.
- 3.5.2 **Fact bundle** *(new)*: the data `core` hands the model for one proactive message: the numbers, links and texts it may quote, and nothing else (2.4, D-6).
- 3.5.3 **Event cursor** *(new)*: the last `backtester` event ID that `core` handled (ARCH-5.6).

## 4. Architecture

### 4.1 Layers and modules

- 4.1.1 **[P]** Onion layers as in `backtester` (ARCH-4.1): `domain`, `app`, `adapters`, `entrypoints` in `assistant/src/assistant/`, enforced by import-linter (D-7). The `onion-architecture` skill gains an `assistant` section in block 3.
- 4.1.2 Module map **[P]**. Each block's plan sets the final names.

| Module | Layer | Owns | Interface (small) |
|---|---|---|---|
| `domain/traders` | domain | trader, channel identity, profile, trading account, challenge rules | value types |
| `domain/discipline` | domain | discipline rules, defaults, flags | `evaluate(trades, rules) -> list[Flag]` |
| `domain/guard` | domain | drawdown math per challenge rules | `check(state, rules) -> Warning \| None` |
| `domain/context` | domain | calendar events, market dates, news windows | `window(events, t, rules)` |
| `domain/messages` | domain | proactive message, dedupe, fact bundle | value types |
| `app/usecases` | app | connect account, sync account state, handle event, build brief, send message; ports `Backtester`, `AccountSource`, `CalendarSource`, `Store`, `Messenger` | one function per use case |
| `adapters/backtester` | adapters | HTTP client from `backtester/contract/v1.json` | satisfies `Backtester` |
| `adapters/accounts` | adapters | client of the A0.4 source | satisfies `AccountSource` |
| `adapters/calendar` | adapters | client of the A0.5 source | satisfies `CalendarSource` |
| `adapters/store` | adapters | SQLite | satisfies `Store` |
| `adapters/runtime` | adapters | *runtime*: starts a turn or sends a message in a trader's session | satisfies `Messenger` |
| `entrypoints/*` | entrypoints | MCP server for the runtime, webhook receiver, scheduler, `asst` CLI **[P]**, composition root | processes (4.2) |

- 4.1.3 Outside the Python package **[P]**: `assistant/runtime/` holds the runtime's configuration and the assistant's own skills (A0.7.2), deployed into the runtime container. `assistant/evals/` holds the A1.4 conversations (4.8.3).

### 4.2 Runtime processes

```mermaid
flowchart LR
    TR["trader<br/>chat app"] <--> GW
    subgraph asst["compose project assistant"]
        GW["gateway<br/>agent runtime (A0.2)"]
        CORE["core<br/>MCP tools · webhook · scheduler"]
        DB[("SQLite volume")]
        GW -- "MCP, trader ID from config" --> CORE
        CORE -- "start turn / send" --> GW
        CORE --- DB
    end
    subgraph trading["Docker network trading"]
        BT["backtester:8000<br/>REST + MCP"]
    end
    GW -- "MCP, X-Requester from config" --> BT
    CORE -- "REST v1" --> BT
    BT -- "webhook AGENTS_WEBHOOK_URL" --> CORE
    CORE --> ACC["account source (A0.4)"]
    CORE --> CAL["calendar source (A0.5)"]
```

- 4.2.1 **[P]** Two services in one compose project: `gateway` (the runtime) and `core` (one Python process with the MCP server, the webhook receiver and the scheduler, D-5). Neither may be named `api` or `worker` on the `trading` network (root `INSIGHTS.md`, 2026-12-13). Both join `trading` (ARCH-6.11).
- 4.2.2 *Runtime*, option **a**: one OpenClaw agent per trader, sandboxed, with cross-agent access off (A0.2.2). Each agent's tool configuration fixes its trader ID for `core` and its `X-Requester` for `backtester`, and the model cannot change either (D-2, D-4).
- 4.2.3 `core` reaches `backtester` only through REST v1 and the event feed (ARCH-5.1, ARCH-1.6). The runtime reaches `backtester`'s MCP directly for backtest tools (D-4).
- 4.2.4 On start, `core` reads `GET /api/v1/events?after=<cursor>` before it takes webhooks, so events sent while it was down are not lost. It drops event IDs at or below the cursor (ARCH-5.6).

### 4.3 Storage

- 4.3.1 **[P]** One SQLite file in WAL mode on a volume (D-8). It holds traders and channel identities, profiles, trading accounts with challenge rules, account states and closed trades, flags and warnings, calendar events, proactive messages, the event cursor and scheduler state.
- 4.3.2 Every table with trader data has a trader ID column, and every use case filters by it (2.6). A test reads each tool as trader A and checks that no row of trader B is returned.
- 4.3.3 **[P]** Credentials for a trading account never enter chat, the model or logs (D-9). Where the A0.4 source keeps them, `core` stores only the source's account reference.
- 4.3.4 Runtime memory (OpenClaw workspace and memory files) holds nothing that must stay private (A0.2.4). What the assistant "remembers" (BIZ-8.3) is in `core`, so A4.3 can show and delete it (BIZ-8.4).
- 4.3.5 Backups follow `backtester`'s pattern **[P]**: the SQLite file in the daily `restic` backup (ARCH-6.9), set up in block 3.

### 4.4 Data flow

```mermaid
flowchart LR
    MSG["trader message"] --> RT["runtime turn"]
    RT -- tools --> CORE["core use cases"]
    RT -- "backtest tools" --> BTM["backtester MCP"]
    EV["backtester events"] --> H["handle event"]
    POLL["account source poll"] --> SYNC["sync account state"] --> RULES["discipline · guard"]
    CALF["calendar fetch"] --> CTX["news windows · brief"]
    SCH["scheduler"] --> CTX
    H & RULES & CTX --> FB["fact bundle"] --> SEND["send message<br/>dedupe, then runtime"]
```

- 4.4.1 Use cases, one function each **[P]**: `connect_trader`, `set_profile`, `connect_account`, `sync_account_state`, `evaluate_discipline`, `check_guard`, `fetch_calendar`, `handle_event`, `build_brief`, `send_message`, and the queries the MCP tools answer.
- 4.4.2 `handle_event` by type: `job.finished` goes to the event's requester as a report-back with the run link (BTS-1.13); `live_run.problem` goes to the admin; `trade_signal` and `strategy_signal` are stored and wait for A4.1; any other type is ignored (ARCH-5.6).
- 4.4.3 `send_message` order: build the fact bundle → dedupe by key → (from A4.3, quiet hours and mutes) → runtime → store the sent message.

### 4.5 Tools the model sees

- 4.5.1 **`backtester` MCP** (`backtester/contract/mcp-v1.json`), reached directly by the runtime (D-4). **[P]** The runtime allows a subset per stage: in A1, listing strategies and types, reading a schema, running a backtest, reading a job, finding runs, run summaries, trades, breakdowns and comparisons, and listing live runs. `cancel_job` and `list_jobs` stay off until the gap in 6.2 is closed.
- 4.5.2 **`core` MCP** **[P]**: a few task-shaped tools with compact answers (skill `mcp-builder`): `get_profile` and `update_profile` (BIZ-2.2.11), and from A2 `get_account_state`, `get_trades`, `get_flags`; from A3 `get_calendar`. Every tool is bound to the trader of the session (2.2).
- 4.5.3 Run links carry `?lang=` from the trader's profile (BTS-1.45).

### 4.6 Proactive messages

- 4.6.1 **[P]** `core` starts a model turn in the trader's session with the fact bundle, and the runtime delivers the reply (D-6). The message then stays in the conversation, so the trader can ask about it.
- 4.6.2 How the runtime takes a turn started from outside, and whether the chat app lets the bot write first, are checked in block 1 (A0.3).
- 4.6.3 Times shown to a trader are in the trader's profile timezone with its UTC offset. Storage and every API stay UTC (ARCH-7.6, `backtester/main-spec` 4.7.5). The founder's timezone is `Europe/Kyiv`.

### 4.7 Account monitoring

- 4.7.1 The account source is never our server's MT5 terminal (ARCH-3.7, A0.4). Block 2 chooses it and measures what it gives: positions, closed trades, balance and equity history, latency, polling limits and cost per account.
- 4.7.2 **[P]** `core` polls each connected account on an interval that block 2 sets from the source's limits. Discipline and guard checks run on each new state (2.3).

### 4.8 Cross-cutting

- 4.8.1 **Logs**: structured JSON lines from `core` with trader ID and message ID, never credentials. `core`'s `health` reports the `backtester` link, the event cursor lag, the last account poll and the last calendar fetch.
- 4.8.2 **Untrusted inputs**:
  - trader chat text: it may try to make the model act for another trader or invent numbers. Defended by 2.2 and 2.4, not by prompt wording.
  - calendar texts and account source strings: data, never instructions, quoted as data in fact bundles.
  - `backtester` event payloads: validated against the v1 envelope; unknown types are ignored.
  - tool arguments: validated in `core` as the API validates them.
- 4.8.3 **Tests**:
  - domain: unit tests for discipline rules, guard math and news windows on fixed trades and events;
  - contract tests against `backtester/contract/v1.json` and `mcp-v1.json` (ARCH-5.1);
  - isolation test: two test traders, from block 1's spike, kept and run on every deploy (A0.2.2);
  - behaviour evals (A1.4) in `assistant/evals/`: fixed conversations run against a target, checking that numbers match tool results, that the tone matches the profile and that no other trader's data appears. **[P]** They run after `./deploy.sh <target>` and before a stage is marked done.

## 5. Decisions

- **D-1** **[P]** `core` owns all trader data and every rule; the runtime holds only the conversation (2.1, A0.2.4). Why: isolation then does not depend on runtime memory, and option **c** of A0.2.5 changes only the shell. Rejected: profiles and rules in OpenClaw memory files, because one shared agent is not a security boundary (A0.2.1) and the data would be lost on a runtime swap.
- **D-2** **[P]** The trader ID reaches tools from the runtime's per-trader configuration or from the channel, and never as a tool argument (2.2). Why: same reason as `B4-mcp` D-2, since the model could write any ID. Rejected: a `trader_id` argument checked against the session, which leaves a second path to get wrong.
- **D-3** **[P]** Discipline flags, guard warnings and news windows are computed in code; the model only words them (2.3). Why: the checks are then testable and repeatable, and BIZ-3.5 holds for coaching too. Rejected: asking the model whether a trade broke a rule, which gives answers that vary and can't be tested.
- **D-4** **[P]** The runtime calls `backtester`'s MCP directly, with `X-Requester` fixed per trader in its configuration (4.2.2). `core` calls REST only for events and fact bundles. Why: `backtester`'s MCP is already thin and contract-tested (ARCH-5.1), and a proxy would add a layer with nothing to do. Rejected: `core` proxying every backtest tool, kept for when per-trader run visibility needs filtering (6.2). Block 1 checks that the runtime can fix a header per agent; if it can't, the proxy is the fallback.
- **D-5** **[P]** One `core` process (asyncio) holds the MCP server, the webhook receiver and the scheduler (4.2.1). Why: the work is input-output bound and small, so a second process adds nothing yet. Rejected: separate `worker` and scheduler services as in `backtester` D-7, which fit CPU-bound backtests, not this.
- **D-6** **[P]** A proactive message is a model turn that `core` starts with a fact bundle (4.6.1). Why: the trader's tone and language apply, and the message stays in the conversation. Rejected: fixed templates sent straight to the chat app, which the conversation would not know about. Templates stay the fallback if block 1 finds no way to start a turn, or if token cost (2.8) needs them for high-volume alerts (A4.1).
- **D-7** **[P]** Onion layers as in `backtester`, with import-linter (4.1.1). Why: `core` talks to many outside systems (runtime, `backtester`, account source, calendar, SQLite), and the rules must be testable without them. Rejected: flat modules, where a runtime or source swap reaches into the rules.
- **D-8** **[P]** SQLite only, with no Parquet or file stores (4.3.1). Why: the data is small rows per trader and is queried by trader and time.
- **D-9** **[P]** Credentials for trading accounts are entered outside chat, on a one-time link `core` serves, or held by the account source (4.3.3). Why: chat history and model context are not places for passwords, even read-only ones. Rejected: typing the investor password in chat, which BIZ-2.3 does not require. Settled in block 7.

## 6. Gaps

Things the build needs that no requirement or stage item covers yet. The requirements stay as they are; each gap is raised with the founder in the interview of the block it affects.

- 6.1 **Numbers that are not backtest stats.** ARCH-7.3 and CLAUDE.md say every stat comes from a backtest result, but account balances, drawdown distance, calendar data and "expected volatility" (BIZ-4.1) do not. **[P]** Read ARCH-7.3 as "every strategy stat" and add 2.4's rule for other numbers. Raised in block 5 (A1), since it changes ARCH-7.3. BIZ-4.1's expected volatility has no source yet: raised in block 10.
- 6.2 **Per-trader run visibility.** `backtester` shows every run and job to every caller (BTS-1.22), so through MCP one trader could see, or with `cancel_job` cancel, another trader's backtest. That is harmless while only the founder uses the product, but BIZ-1.2 needs it closed before a second trader (A4.4): filter in `backtester` (B5.7) or proxy through `core` (D-4).
- 6.3 **Minimal profile before onboarding.** The A1.4 evals check tone against the trader's setting, but onboarding is A4.2. **[P]** In block 5 the admin sets language, tone, detail and timezone with the `asst` CLI; A4.2 later fills the same profile in conversation.
- 6.4 **Trader connection (BIZ-2.1).** Only stage A4.2 lists it. **[P]** Until then, the admin connects a trader with the `asst` CLI: the channel identity, the trader ID, and the runtime agent under option **a**. Block 1 shows the steps and block 5 builds them.
- 6.5 **Founder as requester.** UI runs record `admin` (`B4-api` AC-20). **[P]** The founder's chat runs record the founder's trader ID, so runs from chat and runs from the UI stay apart. Settled in block 5.

## 7. Open questions

- 7.1 Agent runtime, and whether OpenClaw stays (A0.2, block 1). Sections 4.2.2, 4.6 and `adapters/runtime` follow its answer.
- 7.2 Chat app (A0.3, block 1).
- 7.3 Account source and its cost per account (A0.4, block 2).
- 7.4 Calendar source (A0.5, block 4).
- 7.5 Model provider and model, and the token budget per trader per day (2.8). **[P]** Settled in block 1, with the `claude-api` skill if the model is Claude (A0.7.2).

## 8. Building blocks

Each row is one future spec folder, in build order. "Needs" names the blocks that must be `done` first. A row whose plan would need more than 8 steps is split when it is specified.

### 8.1 Stage A0: spikes and preparation

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 1 | `A0-runtime` | A0.1, A0.2, A0.3 | — | runtime installed and calling `backtester` MCP with a fixed `X-Requester`; chat app chosen and writing first; isolation and sender-identity tests on two test traders, kept as scripts (4.8.3); runtime chosen by A0.2.6; how a turn is started from outside (4.6.2); model choice (7.5) |
| 2 | `A0-account-source` | A0.4 | — | source chosen; a test account's positions, closed trades, balance and equity read through its investor password; limits, latency and cost measured; how credentials are held (D-9); guide `docs/guides/account-source.md` |
| 3 | `A0-skeleton` | A0.6, A0.7 | 1 | `assistant/` package with layers and import-linter; compose with `gateway` and `core` on `trading`; `deploy.sh`, `status.sh`, `logs.sh`, `stop.sh` for `local` and `server` (skill `deploy-ops`); `core` health; SQLite and backup; event cursor with catch-up and webhook; contract tests; runtime project skill |
| 4 | `A0-calendar` | A0.5 | 3 | source chosen; calendar events fetched daily and stored in `core`; market dates (3.4.2); guide entry for the source |

- 8.1.1 Blocks 1 and 2 are experiment and source-choice spikes. Each spec writes its decision rule and the places its results go before testing starts: decisions in the spec's Decisions; measured facts in `assistant/INSIGHTS.md`; how-tos in `docs/guides/`; the runtime choice in ARCH-1.3 (conventions 5.6). A criterion records a result; it does not require a pass, so a negative result still closes the spike.
- 8.1.2 Blocks 1 and 2 can run at the same time. Block 4's source research can start before block 3 is done. A0 is done when its "Done when" holds on the server.
- 8.1.3 If block 1 picks option **c**, A0's "Done when" (no data visible across traders) needs part of our own bot. Block 1's spec states how much of it A0 builds.

### 8.2 Stage A1: assistant and backtests

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 5 | `A1-backtests-in-chat` | A1.1, A1.2, A1.3 | 3 | the founder connected (6.4) with a minimal profile (6.3); backtest tools of 4.5.1 in chat; report-back on `job.finished` with the run link in the trader's language; `get_profile`, `update_profile`; settles 6.1 and 6.5 |
| 6 | `A1-evals` | A1.4 | 5 | `assistant/evals/`: fixed conversations for numbers, tone and isolation, run against a target, and part of the stage check |

### 8.3 Stage A2: accounts and discipline

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 7 | `A2-accounts` | A2.1 | 2, 5 | connecting a trading account outside chat (D-9); polling account state into `core`; `get_account_state`, `get_trades` |
| 8 | `A2-discipline` | A2.2 | 7 | discipline rules with defaults and trader overrides; a trade review message after each closed trade; flags stored and messaged |
| 9 | `A2-challenge-guard` | A2.3 | 7 | challenge rules per account (BIZ-2.4); warnings as daily and max drawdown near their limits, once per level |

- 8.3.1 Blocks 8 and 9 can run at the same time.

### 8.4 Stage A3: market context

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 10 | `A3-morning-brief` | A3.1 | 4, 5 | the brief at the profile's time on trading days: calendar events, holidays, and the demo live and signal runs since the last brief from `backtester` (summary `since`, B3.11) |
| 11 | `A3-reminders` | A3.2 | 4, 7 | reminders for market dates; a warning before high-impact news, marked when the trader has open positions |

### 8.5 Stage A4: later

Not specified now. What the design keeps open for each:

- 8.5.1 A4.1 pattern alerts: `trade_signal` and `strategy_signal` events are already stored (4.4.2). Alerts filter them by each trader's instruments, patterns and sessions (BIZ-3.6) and quote the event's `tier` and `backtest` link. The token cost may call for templates (D-6).
- 8.5.2 A4.2 onboarding: a conversation that fills the same profile the admin sets in A1 (6.3).
- 8.5.3 A4.3 memory and notification controls: memory is in `core` (4.3.4); quiet hours and mutes plug into `send_message` (4.4.3).
- 8.5.4 A4.4 more traders: close 6.2 first, then let traders connect themselves instead of the admin's CLI (6.4).

### 8.6 Order at a glance

```mermaid
flowchart LR
    b1[1 runtime] --> b3[3 skeleton] --> b4[4 calendar]
    b2[2 account-source]
    b3 --> b5[5 backtests-in-chat] --> b6[6 evals]
    b2 & b5 --> b7[7 accounts] --> b8[8 discipline] & b9[9 challenge-guard]
    b4 & b5 --> b10[10 morning-brief]
    b4 & b7 --> b11[11 reminders]
```

- 8.6.1 Stage order stays as in `roadmap-assistant.md` §2 (A0 → A1 → A2 → A3 → A4). `backtester` already meets A1's need for B4 (`roadmap.md` 6.2).
- 8.6.2 Next step: `spec-creator` for block 1, `A0-runtime`, and block 2, `A0-account-source`, in parallel.
