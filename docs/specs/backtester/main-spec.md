# Backtester main spec: how `backtester` is built

- Status: draft
- Scope: project `backtester`, stages B0–B6 (`roadmap-backtester.md`)
- Kind: global plan, not a feature spec. It has no acceptance criteria and is never implemented directly. Each building block in §8 becomes one feature spec through `spec-creator`, which cites this file (`backtester/main-spec D-2`, `backtester/main-spec 4.3`).

## 1. Use

- 1.1 What and why stay where they are: requirements in `product-backtester.md` (BTS), stage items and "Done when" in `roadmap-backtester.md`, cross-project structure in `architecture.md` (ARCH). This file says how they are built and in what order. It cites those IDs and never restates them.
- 1.2 Each block in §8 owns the stage items listed for it. Its spec covers exactly those items. A block that only starts an item (the walking skeleton, the minimal chart) names it in its Goals and leaves it to the owner block, so `check-spec.py --stage` never shows an item as covered while it is only half done.
- 1.3 A block's spec may refine the decisions here, never silently contradict them. A spec that needs a different decision says so in its own `D-n` and names the one here it replaces; this file is then updated to match.
- 1.4 Items marked **[P]** are Claude's proposals. Each one is settled at the latest in the interview of the block that first depends on it.

## 2. Principles

- 2.1 **One engine, three modes.** The same event loop, strategy class and config run historical, live and signal runs. Only the feed of events and the broker change (ARCH-4.4, B1.13, B3.1).
- 2.2 **Causality by construction.** A strategy sees the world only through its context: closed bars and reference data as of the current time. It never holds an array it could index into the future (ARCH-7.5, B1.11, B1.15).
- 2.3 **Determinism.** The core reads no clock, file, network or global random state. Time comes from events; randomness from a seed stored with the run (ARCH-7.4, B1.25).
- 2.4 **Immutable inputs and outputs.** Data snapshots, dataset versions and finished runs are never rewritten. A change makes a new version (B1.6, B1.9, B1.27). A run is deleted only whole (B2.14; `B2-run-panels` D-5). A run saved as a config is renamed: its `record.json` is replaced with the new name, its config's period and their hashes, nothing else (run-origin-2026-12-13 D-3).
- 2.5 **Walking skeleton, then widen.** A thin end-to-end path runs and is deployed first, then each part is widened (D-3).
- 2.6 **Minimal first.** A shared part is built when the first strategy type needs it, in shared code from day one (BTS-1.44), and generalised when a second type needs more.
- 2.7 **Deep modules, few seams.** Few modules with small interfaces (skill `codebase-design`). A port exists only where two real adapters exist; an in-memory test fake counts (skill `onion-architecture`).
- 2.8 **One terminal.** All MT5 access goes through one gateway. Everything else reads the local cache (ARCH-3.1, ARCH-3.6).
- 2.9 **The UI shows, never computes.** Every number on screen and in MCP comes from stored run results through the API (ARCH-7.3, skill `react-spa` rule 2).
- 2.10 **One action, one paint.** An action changes the screen once: the UI never paints an intermediate state, such as bars of another range or timeframe under the target view or a placeholder of another size than what it replaces. One rule decides each thing shown, whatever path led there; tests check the path to the end state, not only the end state (`B6-one-paint` D-1, D-3).

## 3. Core concepts

The terms code uses. Terms already in `docs/glossary.md` keep their meaning. A term marked *new* goes into the glossary in the spec that introduces it (skill `onion-architecture` rule 9).

### 3.1 Market

- 3.1.1 **Instrument**: a plain symbol (`EURUSD`) with digits, tick size, base, quote and profit currencies. The symbol map gives its broker name (B1.3). Contract size, margin, swaps and commission come from the instrument specs dataset as of a date (B1.8). Digits, contract size and profit currency come from the same dataset (`B1-reference-data` D-9).
- 3.1.2 **Timeframe** *(new)*: M1 … D1. Bar boundaries for H4 and D1 follow broker server time, not UTC, because the broker builds its bars that way; the gateway converts them (B1.2).
- 3.1.3 **Bar**: open time (UTC), OHLC on bid, tick volume, spread in points. Its **known time** *(new)* is its close time: a strategy receives a bar only once it is complete (margin_zone_e50 source §2).
- 3.1.4 **Price series** *(new)*: the bars of one instrument and timeframe inside one data snapshot (B1.6).
- 3.1.5 **Trading calendar** *(new)*: per instrument, the expected sessions, the daily break and holidays. It is an effective-dated reference dataset (B1.7.1). It tells a gap from a closure (BTS-1.41), defines the daily close at the break (margin_zone_e50 README 1.3) and the triple-swap day (B1.21). *Changed by B1-costs-margin D-4, 2026-12-09: the triple-swap day comes from `instrument_specs` (`swap_rollover3days`), not the trading calendar.* *Changed by B1-mz-e50-core D-2, 2026-12-10: the daily close comes from the broker profile's `daily_close` (17:00 New York for `MetaQuotes-Demo`), not from the trading calendar.*
- 3.1.6 **First instruments**: EURUSD, GBPUSD, XAUUSD (founder, 2026-12-06). More are added through the symbol map (B1.3) and need no code change.
- 3.1.7 **Broker profile**: as in the glossary (`B0-mt5-bridge` D-3). Every run is tied to one; the price cache is already kept per broker (4.3.1). SQLite maps each MT5 account (login, server) to its profile, so `bt run` finds it without the terminal and checks the logged-in account before any bridge request (`B1-walking-skeleton` D-3).

### 3.2 Reference data

- 3.2.1 **Reference dataset** and its three kinds: effective-dated, events, series (B1.7). Each import is an immutable **dataset version** (B1.9).
- 3.2.2 **As-of view** *(new)*: what a dataset says at time `t`, using only values available by `t` (B1.11). It is the only way strategies and the cost model read reference data.

### 3.3 Strategies

- 3.3.1 **Strategy type**, **strategy** and **parameter schema**: as in the glossary (B1.13, B1.16, B1.17). The schema is a pydantic model per type, exported as JSON Schema (B1.17).
- 3.3.2 **Indicator** *(new)*: an incremental calculation updated once per closed bar, in shared code (B1.14, BTS-1.44). It reports the value used at decision time and, where the value later changes (a ZigZag candidate), the final value (B1.35).
- 3.3.3 **Chart element**: as in the glossary (B1.34). Declared by the type; recorded per bar by the run (B1.35).
- 3.3.4 **Strategy context** *(new)*: the strategy's only window on the world: closed-bar history, its indicators, as-of datasets, account and positions, order calls, chart-element recording, its log.

### 3.4 Execution

- 3.4.1 **Order**: market, limit, stop; expiry; one-cancels-other group; attached stop loss and take profit; partial close; scale-in (B1.20). Each order carries its strategy's ID (B3.3).
- 3.4.2 **Fill**, **position**, **trade** (a closed round trip, possibly in parts) and **account** (balance, equity, used and free margin, account currency) *(new terms)*. Default account: USD with a starting balance of 100,000, the most common prop-challenge size; a config may set others (B1.16).
- 3.4.3 **Broker** *(new)*: takes orders, returns fills and order updates. Three adapters (D-5): simulated, MT5 demo, signal-only.
- 3.4.4 **Fill model** *(new)*: how the simulated broker fills against bars: ask is bid plus the bar's spread, slippage, the same-bar rule (B1.24), no fill before the first price after the order is placed. Settled by `B1-execution` D-1, D-2, D-6.
- 3.4.5 **Cost model** *(new)*: spread, commission, slippage and swaps as of the trade date, converted to the account currency (B1.21, B1.23). *Changed by B1-costs-margin D-7, 2026-12-09: conversion (B1.23) moved to B5.9; costs are in USD.*

### 3.5 Runs

- 3.5.1 **Run**, its kinds (historical, live, signal), **run record**: as in the glossary (B1.27).
- 3.5.2 **Run status** *(new)*: historical `queued → running → done | failed | cancelled`; live and signal `starting → running → stopping → stopped | error`. *Changed by B4-jobs D-1, 2026-12-12: the historical statuses belong to the job (3.5.5); a historical run exists only once stored.*
- 3.5.3 **Run artifacts** *(new)*: trades, orders, signals, event log, equity curve, chart-element series, data quality summary, warnings, metrics (B1.26, B1.35, B1.36, B1.4).
- 3.5.4 **Metrics** are computed only from a run's trades and equity curve (B1.26), in points and in the account currency (`B1-walking-skeleton` D-5). **Tier** is computed only from stored runs (B1.29).
- 3.5.5 **Job** *(new)*: a request to compute a historical run, queued with limits (B4.6, B4.9). Status `queued → running → done | failed | cancelled`; a `done` job names the run it stored or reused (`B4-jobs` D-1, D-4).
- 3.5.6 **Signal** and **requester**: as in the glossary (B3.8, B4.7).
- 3.5.7 **Run period** *(new)*: a range of broker trading days in broker server time, so the same request picks the same bars whoever sends it (`B1-walking-skeleton` D-2).

## 4. Architecture

### 4.1 Layers and modules

- 4.1.1 Onion layers as in ARCH-4.1, enforced by the B0-onion-layout contract (D-1).
- 4.1.2 Module map **[P]**: final names are set by each block's plan.

| Module | Layer | Owns | Interface (small) |
|---|---|---|---|
| `domain/market` | domain | instrument, timeframe, bar, trading calendar rules | value types; `is_expected_session(instrument, t)` |
| `domain/refdata` | domain | dataset kinds, as-of lookup | `AsOf.value(name, key, t)` |
| `domain/strategy` | domain | strategy base class, context protocol, parameter schema base, chart-element declarations, type registry | `Strategy`, `Context` |
| `domain/indicators` | domain | shared indicators: SMA, ATR, ZigZag (B1.14) | one class per indicator, `update(...) -> value` |
| `domain/strategy/parts` | domain | shared parameter mixins, entry filters, sizing, exits (B1.14) | `EntryFilters`, `size(...)`, `Exits`, called by a type on each step |
| `domain/execution` | domain | orders, fill model, cost model, margin, account, simulated broker | `SimulatedBroker` (a pure adapter of `Broker`) |
| `domain/metrics` | domain | metrics, tier rule | `metrics(trades, equity)`, `tier(count, n)` |
| `app/engine` | app | the event loop; ports `Feed`, `Broker`, `Recorder` | `run_engine(strategy, feed, broker, recorder)` |
| `app/usecases` | app | sync bars, import dataset, run backtest, jobs, live control, queries; ports `MarketDataSource`, `PriceStore`, `DatasetStore`, `RunStore`, `Notifier` | one function per use case (4.4) |
| `adapters/mt5` | adapters | client of the MT5 bridge; UTC conversion and broker names through the broker profile | satisfies `MarketDataSource`, `Broker`, live `Feed` |
| `adapters/storage` | adapters | Parquet price cache, dataset store, run files, SQLite | satisfies the store ports |
| `adapters/notify` | adapters | webhook to `agents` (B4.12) | satisfies `Notifier` |
| `entrypoints/*` | entrypoints | `bt` CLI, FastAPI (REST, SSE, SPA), MCP, worker, live runner; composition root | processes (4.2) |

- 4.1.3 Outside the Python package **[P]**: `backtester/web/` (React SPA, skill `react-spa`) and `backtester/mt5bridge/` (the Windows-side bridge server that runs in Wine Python and is the only code importing `MetaTrader5`, ARCH-3.5). The bridge has its own minimal dependencies and image.

### 4.2 Runtime processes

```mermaid
flowchart LR
    subgraph mt5c["container mt5"]
        TERM["MT5 terminal<br/>demo account"] --- BR["bridge server<br/>Wine Python"]
    end
    subgraph apic["container api"]
        API["FastAPI: REST /api/v1, SSE, SPA"] --- MCP["MCP /mcp<br/>calls REST"]
    end
    CLI["container app<br/>bt commands on demand"]
    RD["container refdata<br/>daily specs snapshot"]
    WK["container worker<br/>historical jobs"]
    LV["container live<br/>live and signal runs"]
    BR <-- RPC --> GW1["mt5 adapter"]
    GW1 --- CLI
    GW1 --- RD
    GW1 --- WK
    GW1 --- LV
    GW1 --- API
    VOL[("volumes: price cache, datasets,<br/>runs, SQLite")]
    API --- VOL
    CLI --- VOL
    RD --- VOL
    WK --- VOL
    LV --- VOL
    UI["browser: web UI"] --> API
    AG["agents"] --> MCP
    AG --> API
```

- 4.2.1 **[P]** Services in one compose project: `mt5` (terminal and bridge), `api` (REST, UI, MCP; `B0-deploy-skeleton` D-1), `app` (`bt` commands on demand, ARCH-6.9), `refdata` (the daily instrument specs snapshot, from B1, `B1-reference-data` D-7; then the `trading_calendar` rebuild once the last ended month is not covered, `B1-market-data` D-10), `worker` (historical jobs, one child process each, from B4, `B4-jobs` D-1), `live` (live and signal runs, from B3). Until B4, `bt run` and the UI read path run without `worker` (D-7).
- 4.2.2 Only the bridge talks to the terminal, and it passes calls to it one at a time (`B0-mt5-bridge` D-9). Clients use timeouts; live-run requests get priority over history downloads, which go in chunks **[P]** (ARCH-3.1).
- 4.2.3 SQLite in WAL mode is shared by `api`, `app`, `refdata`, `worker` and `live` for small writes; bulk data goes to files (4.3).
- 4.2.4 The image records the code commit at build time, so a run record can name it (B1.27).

### 4.3 Storage

B1.28 left the run storage layout to B1 planning; `B1-run-store` D-1 and D-2 settle it (D-6): run folders are the source of truth, the SQLite run index is rebuilt from them, and each run keeps its own bars.

- 4.3.1 **Price cache** (B1.1, B1.6): Parquet, M1 bars only, one immutable file per broker profile, plain symbol, ended UTC month and version (`v1`, `v2`, …). Higher timeframes are built from M1 on each run and not stored. A re-download (`bt data refetch`) that changes a month's bars stores its next version; old versions stay. A run's **data snapshot** is the list of month versions it read with their hashes, kept in its `record.json`; its ID is the hash of that list. There is no snapshot catalogue (`B1-market-data` D-1, D-3, D-4, D-5).
- 4.3.2 **Reference datasets** (B1.9): each import is an immutable version folder: Parquet data plus metadata (schema, source, import time, hash).
- 4.3.3 **Run artifacts**: `runs/<run_id>/`, written once when a historical run finishes (a rename replaces only `record.json`, run-origin-2026-12-13 D-3): `record.json`, `metrics.json`, `quality.json`, and Parquet tables for trades, orders, signals, events, equity and chart-element series. Live and signal runs append in chunks while they run and are sealed when they stop.
- 4.3.4 **SQLite**: what is queried or changes: MT5 accounts with their broker profiles (`B1-walking-skeleton` D-3), the run index (strategy, type, instruments, period, requester, record hash, metric summary; stored runs only, `B4-jobs` D-1), jobs and idempotency keys, memory holds of running runs (`B4-jobs` D-3), live run state, the event feed (signals are its `trade_signal` and `strategy_signal` events, kept 24 h; `B3-live-events` D-3), the dataset catalogue, and the last instrument specs snapshot (`B1-reference-data` D-7, D-9).
- 4.3.5 **Run ID**: a ULID, sortable by time and hard to guess; the run link is `<base>/runs/<run_id>` (ARCH-5.4, BIZ-7.4).
- 4.3.6 Backups and disk watch cover the run folders, SQLite, the cache, datasets and saved strategy configs (B1.30, `B4-launcher` D-1); on the server's own disk until an off-server destination is chosen (`B1-run-store` D-7).
- 4.3.7 **Saved strategy configs** (B4.17): configs saved from the UI live in their own volume, `data/saved-strategies/<type>/<name>.json`, apart from the configs copied into the image; the API lists and reads both as one, never overwrites, and the image's file wins a name clash (`B4-launcher` D-1).

### 4.4 Data flow

```mermaid
flowchart LR
    MT5["MT5 via bridge"] -- missing bars only --> SYNC["sync bars"]
    SYNC --> CACHE["price cache<br/>snapshots"]
    FILES["import files"] --> DS["dataset versions"]
    CFG["strategy config<br/>+ overrides"] --> RB["run backtest"]
    CACHE --> RB
    DS --> RB
    RB --> Q["data quality<br/>short history check"]
    Q --> ENG["engine<br/>historical feed + simulated broker"]
    ENG --> RS["run store"]
    RS --> API["REST API"] --> UI["web UI"]
    API --> MCPX["MCP"]
    MT5 -- new bars --> LENG["engine<br/>live feed + MT5 demo or signal-only broker"]
    LENG --> RS
    LENG -- signals --> HOOK["webhook to agents"]
    RS -- SSE --> UI
```

- 4.4.1 Use cases, one function each **[P]**: `sync_bars`, `import_dataset`, `snapshot_specs`, `infer_calendar`, `run_backtest`, `submit_job`, `cancel_job`, `start_live`, `stop_live`, and the queries `find_runs`, `get_run`, `chart_slice`, `data_coverage`, `strategy_types`.
- 4.4.2 `run_backtest` order: resolve config and overrides against the schema (B4.3) → find or sync the snapshot → short-history check (B1.5) → quality check (B1.4) → run record → reuse check (B4.8) → engine → store.

### 4.5 Engine

- 4.5.1 One loop per run: the `Feed` yields events in known-time order; the loop lets the broker process prices up to that time, then hands the closed bars to the strategy, then sends its orders to the broker and records what happened.
- 4.5.2 Events at the same time are handled in one fixed, documented order (broker first, then bars from the lowest timeframe up). A strategy that needs its own order inside a step (margin_zone_e50 source §8) gets all bars that closed at that time in one call.
- 4.5.3 The simulated broker fills on the run's execution timeframe, M1 by default, and never before the first price after the order was placed (margin_zone_e50 source §5, §7).
- 4.5.4 Multi-timeframe runs merge all feeds into one stream (B1.15); multi-symbol runs will do the same on one account (B5.8, 8.6.8).
- 4.5.5 Live: the live feed emits a closed bar when MT5 shows the next one. After a restart it replays missed bars to rebuild state, with orders suppressed for past signals (B3.5).
- 4.5.6 Performance: no run time target (founder, 2026-12-09, `B1-execution` D-7). `bt run` shows progress so a stuck run is visible; `B1-execution` measures a 5-year M1 run on the server, and the measured time sets the job timeout of B4.9. Indicators update in constant time per bar; the loop reads a run's M1 bars as stdlib `array` columns (`'q'` times, `'d'` prices), not `Bar` objects, NumPy or pandas (founder, `B1-execution` planning, 2026-12-09); sweeps (B5.1) run several engines in parallel processes.

Shape **[P]**, final in `B1-strategy-sdk`:

```python
# domain/strategy
class Strategy(Generic[P]):
    type_id: ClassVar[str]            # "margin_zone_e50"
    version: ClassVar[str]            # bumped when logic changes (B1.18)
    params: ClassVar[type[P]]         # pydantic schema (B1.17)
    chart_elements: ClassVar[list[ChartElement]]   # (B1.34)
    def setup(self, ctx: SetupContext) -> None: ...  # feeds, indicators, datasets
    def on_step(self, ctx: Context, closed: list[ClosedBar]) -> None: ...

# app/engine
def run_engine(strategy: Strategy, feed: Feed, broker: Broker, recorder: Recorder) -> None: ...
```

### 4.6 MT5 bridge

- 4.6.1 The bridge is a small JSON-over-HTTP server of our own around `MetaTrader5` in Wine Python, with a fixed list of operations (`B0-mt5-bridge` D-1).
- 4.6.2 The Linux client converts MT5 server time to UTC in one place, using the broker profile's rule (ARCH-7.6, `B0-mt5-bridge` D-2, D-3).
- 4.6.3 The live broker adapter checks the account type on start and refuses a non-demo account; the check lives in the core use case, so no wiring can skip it (B3.2, ARCH-4.3).

### 4.7 API, MCP and web UI

- 4.7.1 REST under `/api/v1`, OpenAPI generated by FastAPI, versioned and contract-tested (B4.15, ARCH-5.1). Resources **[P]**: `strategy-types`, `strategies`, `runs` (with `trades`, `orders`, `signals`, `summary`, `chart`; live runs too, `B4-api` D-3), `runs/compare`, `jobs`, `events` (`B4-api` D-2), `data`, `health`. SSE at `runs/{id}/events` (B3.9).
- 4.7.2 Chart data is served by time range and element, so a 5-year M1 run never loads whole (B2.4). *Settled by `B2-run-viewer` D-1, 2026-12-11: by range, at a timeframe the server picks.*
- 4.7.3 MCP is mounted in `app` and calls the REST API through its HTTP client, never the use cases directly, so UI and assistant share one path (ARCH-4.7, D-11). Few task-shaped tools with compact answers (skill `mcp-builder`) **[P]**: `list_strategy_types`, `get_strategy_schema`, `run_backtest`, `get_job`, `find_runs`, `get_run_summary`, `get_trades`, `list_live_runs`. No tool starts or stops a live or signal run (ARCH-5.2).
- 4.7.4 Web UI per skills `react-spa` and `ui-design`: Vite, TanStack Query, client generated from OpenAPI, Lightweight Charts, shadcn. Routes **[P]**: `/runs/:runId`, `/strategies/:type`, `/launch`, `/data`.
- 4.7.5 Times for people are shown in the person's local time zone with their UTC offset; storage and the API stay UTC (`B1-walking-skeleton` D-1, ARCH-7.6). The UI takes the zone from the browser and always shows which zone it uses; `bt` takes it from `BT_TIMEZONE`, which `./bt.sh` sets from the caller's machine. Wherever a person sets or reads a run period (3.5.7), the UI and CLI show it in broker time and local time together, and the UI converts as it is typed (`B1-walking-skeleton` D-2).
- 4.7.6 **[P]** Interface languages (BTS-1.45): the interface's texts live in one dictionary per language in `web/`, with English as the source. The Russian dictionary is typed against the English one, so a missing key fails the type check. The language comes from `?lang=` on the link first, then the choice saved in the browser, then the browser's language. API texts and data are shown as they come, untranslated.

### 4.8 Cross-cutting

- 4.8.1 **Logs**: structured JSON lines from every service, with run ID and job ID. `health` reports the bridge, the account type and the last bar time. Alerting is B5.4.
- 4.8.2 **Untrusted inputs**: strategy configs and overrides (validated against the type's schema and ranges), imported files (validated against the dataset schema), broker strings (symbol names, error texts: data, shown escaped), MCP arguments (same validation as the API). No input is ever run as code.
- 4.8.3 **Tests**:
  - core: unit tests with in-memory fakes at the ports; property tests for simulator invariants (B1.33);
  - golden result per strategy type on small fixed bar files in the repo (B1.33);
  - **[P]** look-ahead test: a run cut at time `t` makes the same decisions up to `t` as the full run;
  - **[P]** parity test: a historical feed and a replayed live feed give the same trades through the same engine (supports B3.10);
  - adapters: integration tests marked `mt5`, run on the server only (B0-onion-layout D-2);
  - API contract tests (B4.15); UI tests per skill `react-spa`.

## 5. Decisions

- **D-1** Keep the onion layout and the `B0-onion-layout` spec. Why: it is done, costs nothing to keep, and gives what this design needs: a core testable without MT5, and one engine for three modes (ARCH-4.1). Rejected: dropping it and starting over — no problem found that a restart would fix.
- **D-2** One event-driven loop runs every mode, with incremental indicators (founder, 2026-12-06). Why: live parity and no look-ahead by construction; strategy code stays simple. Rejected: vectorised backtests plus a separate live path — two code paths per strategy to keep in sync, and look-ahead guarded only by tests.
- **D-3** Build a walking skeleton first, then widen each part; a minimal run chart comes right after the skeleton (founder, 2026-12-06). Why: integration problems (bridge, storage, deploy, UI serving) show up in the first weeks, and the founder can check the ZigZag and zones against their own charts (B1.37). Rejected: layer by layer — nothing runs end to end until late in B1; strategy-driven only — generic parts would be rebuilt later.
- **D-4** A strategy reads data only through its context (3.3.4). Why: makes ARCH-7.5 a property of the interface, not of each strategy's care. Rejected: handing strategies dataframes with a cursor — any slice can reach the future.
- **D-5** `Broker` is a port with three adapters: simulated, MT5 demo, signal-only. A signal run's broker turns each order into a signal (entry, stop, target from the order) and places nothing. Why: signal mode then needs no strategy code of its own (B3.1, B3.8). Rejected: a separate `emit_signal` call in strategies — a second decision path that can drift from the trading one.
- **D-6** SQLite holds the index and changing state; immutable Parquet and JSON files hold prices, datasets and run artifacts (4.3). Why: runs are found by query (BTS-1.9) while bulky series are read by time range. Rejected: everything in SQLite — large series, slow range reads; everything in files — no job queue or run search. *Settled by B1-run-store D-1, 2026-12-09.*
- **D-7** **[P]** Separate processes for API, historical jobs and live runs, plus the MT5 container (4.2). Why: a long backtest must not stall the API or a live run, and a crash in one must not stop the others. Rejected: one process with threads — CPU-bound backtests block it.
- **D-8** **[P]** All MT5 access goes through the bridge, which serialises it; its one Linux client converts time to UTC; nothing else calls the terminal (2.8). Refined by `B0-mt5-bridge` D-9, which moved serialising from the client into the bridge. Why: one terminal (ARCH-3.1) and one place for time zones (ARCH-7.6).
- **D-9** **[P]** Run IDs are ULIDs (4.3.5). Why: time-sortable for lists and hard to guess for open links (BIZ-7.4). Rejected: sequential integers — guessable; UUID4 — not sortable.
- **D-10** **[P]** A test-only sample strategy type (e.g. a moving-average cross) drives the walking skeleton and engine tests, and serves as the template for `bt new-type` (B1.19). It is never shown in the UI. Why: the skeleton must not wait for the ZigZag spike. *"Never shown in the UI" replaced by B1-walking-skeleton D-6, 2026-12-07: the sample type is shown as an example.*
- **D-11** **[P]** MCP calls the REST API, not the use cases (4.7.3). Why: ARCH-4.7 says MCP goes through the same API; contract tests then cover MCP too.
- **D-12** People see Kyiv time; machines exchange UTC (founder, 2026-12-06). The UI and CLI convert at display time; stored data and API responses are UTC. Why: the founder trades on Kyiv time, and the current broker's daily break is 00:00 Kyiv (strategy README 1.3). Rejected: storing Kyiv time — DST shifts make stored times ambiguous once a year. *Replaced by B1-walking-skeleton D-1, 2026-12-07.*
- **D-13** Take all the history MT5 offers, for every timeframe a strategy needs, and run on what exists (founder, 2026-12-06). M1 is the base: higher timeframes are built from M1, aligned to broker server time, wherever M1 covers the period, so all timeframes agree; where M1 is shorter, the broker's own bars for that timeframe fill the rest, and the snapshot records which source each range came from. Missing ranges are shown, not hidden: in the data view (B2.9) and in the run's quality summary (B1.4). Why: broker M1 history is usually shorter than H4 or D1, and the founder wants the longest tests possible. Rejected: M1 only — cuts tests to the M1 depth; broker bars only — timeframes can disagree with each other and with M1 fills. Settled in detail by `B1-market-data` after B0.5. *The broker-bar fallback replaced by B1-market-data D-1, 2026-12-08: every timeframe above M1 is built from M1; the fallback moved to 8.6.7.*

## 6. Gaps

Things the build needs that no requirement or stage item covers yet. The requirements stay as they are; each gap is raised with the founder in the interview of the block it affects.

- 6.1 *Moved to block 4 `B0-data-sources` (8.1.2), 2026-12-06.*
- 6.2 *Moved to block 4 `B0-data-sources` (8.1.2), 2026-12-06.*
- 6.3 *Moved: the data to block 4 `B0-data-sources` (8.1.2); the contract rule and the XAUUSD formula to the `B1-mz-e50-core` interview, 2026-12-06.*
- 6.4 *Moved to block 4 `B0-data-sources` (8.1.2), 2026-12-06.* Until tick-level backtests (B5.3), fills use M1 bars with the bar spread, which limits limit-order accuracy.
- 6.5 *Closed by `B1-execution` D-7, 2026-12-09: no run time target; the measured time sets the B4.9 job timeout.*
- 6.6 **Minimal chart and walking skeleton.** Not stage items; they deliver parts of items owned by later blocks (D-3, 1.2).
- 6.7 *Closed by `B2-run-viewer` D-2, 2026-12-11: a public read-only proxy on `PUBLIC_HOST`; writes and MCP stay behind the tunnel.* **Access without the SSH tunnel.** The server's API and web UI are reached only through the tunnel, and run links use `WEB_BASE_URL` (ARCH-6.10, `B1-minimal-chart` D-5). B2's "Done when" needs links that open on a phone, and traders open links from chat (ARCH-5.4, BTS-1.43), but no stage item says how. `B2-run-viewer` decides it: opening the port to the public, Tailscale, or a public read-only run viewer in front of a private API. The founder judges opening it to the public low-risk (2026-12-08). Whatever is chosen, the spec decides again what stays private before B3 adds live and signal run controls.

## 7. Open questions

_None._ Server size is not a design factor at this scale: the worker pool size and the number of live runs are settings.

## 8. Building blocks

Each row is one future spec folder, in build order. "Needs" names the blocks that must be `done` first. One spec per row. A row numbered `a+b` merges two blocks into one spec (founder, 2026-12-06), and other text cites it by that number. A row whose plan would need more than 8 steps is split when it is specified (`docs/README.md` 8.2); a merged row splits back along its original blocks.

### 8.1 Stage B0: spikes and preparation

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 0 | `B0-onion-layout` | B0.8 | — | done: layer packages and contract |
| 1 | `B0-mt5-terminal` | B0.1, B0.2 | — | done: MT5 headless under Wine in Docker, logging in to demo from a script |
| 2+3 | `B0-mt5-bridge` | B0.3, B0.4, B0.9 | 1 | bridge chosen and built; Python reads bars, ticks and account, opens and closes a demo order; demo expiry rules, symbol names, server time zone and DST rule (8.1.3) |
| 4 | `B0-data-sources` | B0.5, B0.10 | 2+3 | for each data kind in 8.1.2: the source, how it is fetched, how complete it is; recorded as decisions |
| 5 | `B0-deploy-skeleton` | B0.7, B0.6 | 2+3 | compose with `mt5` and `app`; `deploy.sh`, `status.sh`, `logs.sh`, `stop.sh` for `local` and `server`; health endpoint; minimal MCP with 2 tools |

- 8.1.1 Blocks 4 and 5 can run at the same time after 2+3; the web and manual research of block 4 can start before 2+3 is done. B0 is done when its "Done when" holds on the server.
- 8.1.2 `B0-data-sources` is a research spike (`docs/README.md` 6.2, 5.6). For each data kind below it looks at every way to get the history: MT5, web sources, manual downloads, online docs. It fetches a sample, measures how complete it is for EURUSD, GBPUSD and XAUUSD (range, holes, how far back), and records the chosen source and fetch method as a decision. A web or manual source ends as a file `bt data import` can read (B1.9).
  - 8.1.2.1 Price history depth per timeframe: M1, M5, H1, H4, D1 (B0.5, D-13).
  - 8.1.2.2 Ticks with bid and ask: how far back, and size per month (strategy source §2, §14.3).
  - 8.1.2.3 Trading sessions, daily break times and holidays in history (B1.7.1, strategy README 4.4). Candidates: inferred from M1 bars (the daily run of missing bars, days with no bars), checked across symbols to tell a closure from a data hole; the current schedule from an MQL5 script in the terminal as a cross-check; the broker's holiday notices.
  - 8.1.2.4 CME maintenance margin history (strategy README 4.3). Candidate: CME's historical margins page.
  - 8.1.2.5 Futures contract calendar: expiry and roll dates of the contracts behind EURUSD, GBPUSD and XAUUSD, so the founder can set the contract rule (strategy README 5.1); and the data the XAUUSD zone formula needs (strategy README 5.2).
  - 8.1.2.6 Instrument specs history: none; MT5's current values for every period (`B0-data-sources` D-2, B0.10).
- 8.1.3 Brokers often shift server time with US daylight saving while Kyiv follows EU dates, so for 2–3 weeks each spring and autumn they can differ by an hour. `B0-mt5-bridge` (2+3) confirms whether the daily break follows server midnight or Kyiv midnight in those weeks; block 4 uses the answer for 8.1.2.3.

### 8.2 Stage B1: core engine

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 6 | `B1-walking-skeleton` | B1.25 | 5 | thin path, deployed: bars for one symbol fetched and cached → sample type (D-10) → engine with market orders and fixed spread → trades and basic metrics → `runs/<run_id>/` → `bt run` prints them; starts B1.1, B1.13, B1.20, B1.26, B1.31 |
| 7 | `B1-minimal-chart` | B2.7, B2.11 | 6 | read endpoints for one run; SPA shell served by FastAPI (multi-stage Docker build); `/runs/:runId` with price, entries, exits and one indicator line; CLI prints the run link; default theme until `DESIGN.md` exists |
| 9+13 | `B1-reference-data` | B1.7, B1.8, B1.9, B1.10, B1.11 | 4, 6 | dataset kinds and versions, `bt data import`, as-of access in the context; trading calendar from the source block 4 chose; instrument specs from MT5's current values (`B0-data-sources` D-2); daily MT5 specs snapshot |
| 8+10 | `B1-market-data` | B1.1, B1.2, B1.3, B1.4, B1.5, B1.6, B1.31 | 4, 6, 9+13 | missing-range sync, UTC conversion, symbol map, snapshots; the M1-first rule of D-13; gaps against the trading calendar, outliers, summary stored with the run; short-history stop and `--accept-short-history`; CLI warnings |
| 11 | `B1-strategy-sdk` | B1.13, B1.15, B1.16, B1.17, B1.18, B1.34, B1.35 | 6 | final strategy interface and context, multi-timeframe alignment, configs and JSON Schema export, type versions, chart-element declaration and used/final recording |
| 12 | `B1-execution` | B1.20, B1.24, B1.33, B1.36 | 11 | all order types, same-bar rule including `lower_timeframe`, order and signal records, property tests, golden-test harness, run time measured (4.5.6) |
| 14 | `B1-costs-margin` | B1.21, B1.22 *(B1.23 moved to B5.9, 2026-12-09)* | 12, 9+13 | costs and margin as of the trade date, swaps with triple day, conversion to account currency |
| 15 | `B1-run-store` | B1.26, B1.27, B1.29, B1.30 | 8+10, 14 | full metrics, complete run record and a rerun check, final storage layout (D-6), find by strategy, instrument, period and requester, tiers, backups and disk watch |
| 16 | `B1-mz-e50-core` | B1.32 (runs A–C), B1.37 | 4, 15 | ZigZag spike and shared indicator, margin zones, E50 entry, TP/SL, two-close exit, CME margins dataset, golden test; the contract rule and the XAUUSD formula (6.3) |
| 17 | `B1-mz-e50-chain` | B1.32 (run D) | 16 | chain after TP with limit retest, run D vs C comparison |
| 18 | `B1-shared-parts` | B1.14, B1.19 | 17 | shared filters, sizing and exits the first type did not need; `bt new-type` scaffold and the project skill for adding a type |
| 39 | `B1-independent-positions` | B1.39 | 18, 28, 32 | `account.mode` `hedging`: each entry fill its own position with its own stops, tag, costs and trade, longs and shorts together; `positions` in the context, exits per position; max open positions and peak open risk; one MT5 position per position in live runs; netting unchanged; `sample_ma_cross` hedging config, server and live demo checks |

- 8.2.1 After block 6, blocks 9+13 and 11 can run at the same time; 8+10 follows 9+13, which gives it the trading calendar; 7 can run beside any of them.
- 8.2.2 Blocks 16 and 17 split B1.32 as the strategy README 6.1 already plans. Both list B1.32; `B1-mz-e50-chain` is its owner for `--stage`.
- 8.2.3 B1 is done when its "Done when" holds on the server, after block 17. Block 18 may follow B1's "Done when" without blocking B2.
- 8.2.4 Rows 9+13 and 8+10 are the largest merges; their planner checks the 8-step limit first.

### 8.3 Stage B2: web UI

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| — | design (activity, not a spec) | — | 7 | Design artifact and `backtester/web/DESIGN.md` for the run viewer (desktop, phone, live), control panel and data view (skill `ui-design`) |
| 19 | `B2-run-viewer` | B2.1, B2.2, B2.4, B2.6, B2.12 | design, 15 | strategy-type list → run list → run; full chart with every element kind and pending orders; legend; range loading for long runs; English and Russian, light and dark; public read-only access (6.7) |
| 20 | `B2-run-panels` | B2.5, B2.8, B2.10, B2.13, B2.14 | 19, 8+10 | key stats, warning strip and Run details with versions and data quality; trades, orders and signals tables with row → chart; run log and Log tab (B2.13); phone layout; delete a run |
| 21 | `B2-data-view` | B2.9 | 19, 8+10 | Data page: price coverage, gaps, outliers and closed weekdays per symbol and month; reference datasets with their versions and ranges |

- 8.3.1 The design can start once block 7 shows a real chart.

### 8.4 Stage B4: API and MCP

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 22+27 | `B4-jobs` | B4.6, B4.8, B4.9, B4.10, B4.12 | 15 | `worker` service, job queue in SQLite, limits, timeout and cancel, idempotency key, run reuse; job-finished webhook to `agents` (the signal webhook joins in 29+30) |
| 23 | `B4-api` | B4.1, B4.3, B4.7, B4.11, B4.13, B4.15, B4.18, B4.19 | 22+27 | public versioned API: configs and tiers, run search, run summary and comparison, job list, overrides within ranges, `X-Requester`, short-history handshake, event feed, v1 contract (`B4-api` D-1) |
| 24+25 | `B4-mcp` | B4.5, B4.14 | 23 | MCP tools of 4.7.3 over the API, with schemas and ranges; reference data reads; no live control |
| 26 | `B4-launcher` | B4.16, B4.17 | 23, 20, 21 | control panel: pick a type, parameters by category with defaults, run, open the result; save as config; rerun |

- 8.4.1 Blocks 24+25 and 26 can run at the same time. Block 24+25 unblocks `agents` stage A1 (`roadmap.md` 6.2).

### 8.5 Stage B3: live modes

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 28 | `B3-live-runner` | B3.1, B3.2, B3.3, B3.5 | 23 | `live` service, live feed, MT5 demo and signal-only brokers, demo-only refusal, strategy IDs on orders, state in SQLite, catch-up after restart |
| 29+30 | `B3-live-events` | B3.6, B3.7, B3.8 | 28, 22+27 | rejects, requotes and reconnects handled and logged; live run log; signal records, push to subscribers through the webhook |
| 31a | `B3-live-view` | B3.9 | 28, 26 | SSE updates of chart, tables and stats; live states in the header; open position in key stats and the API; Live now on Runs, Kind and Status in History |
| 31b | `B3-live-launcher` | B3.4, B3.11 | 31a, 29+30 | start and stop from UI and API, never MCP; Live and Signal on Launch; Stop dialog; summary `since`; read-only live endpoints in MCP; live controls under `PUBLIC_ACCESS` |
| 32 | `B3-drift-check` | B3.10 | 31a | replay of the live period through the backtester, trade-by-trade comparison in the live view |

- 8.5.1 Blocks 29+30 and 31a can run at the same time after 28.
- 8.5.2 Row 31 was split into 31a and 31b, since one plan for B3.4, B3.9 and B3.11 would need more than 8 steps (founder, 2026-12-14).

### 8.8 Stage B6: refinements

Improvements to finished stages, found in use; it comes before B5 (`roadmap-backtester.md` §2).

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 33 | `B6-crowded-markers` | B6.1 | 19, 20 | entries of one side on a chart bar merged into one marker with a count, one exit label per bar, a tooltip listing the bar's trades; refused-order counts on the run endpoint and a strip under the run header |
| 34 | `B6-chart-jumps` | B6.2 | 19, 20 | table rows and ‹ › move the chart once, padded by 10 bars of the run's highest timeframe, counted along the bars so a closed market beside the target takes no space; the chart component owns the waiting jump |
| 35 | `B6-table-navigation` | B6.3, B6.4, B6.5 | 33, 34 | the range and ‹ › above each table too; the # header flips oldest-first and newest-first, with the API paging in either order; a click on a trade or order marker selects its row (tab, page in the current order, highlight), and on a crowded bar the bar's first trade or order |
| 36 | `B6-one-paint` | B6.6, B6.7 | 34, 35 | one load rule for every view the chart moves to by itself, so a row click, ‹ ›, Whole run, − or + lands once on the bars of its view, the same from any start; a dropped jump never draws its bars; tables load both orders' first page and keep their height while a flip loads; per-frame tests of the path, not only the end state |
| 37 | `B6-open-access` | B6.8, B6.9 | 19, 20, 24+25, 26 | `PUBLIC_ACCESS` in the target file: `open` makes the public address answer every request as the API does locally, MCP included; `read-only` (the default) keeps the allowlist; deploy and status print the mode; a config saved from the UI is deleted from Launch with the runs under its name, the dialog saying how many, through `DELETE /api/v1/strategies/{type}/{name}`; repo configs refused |
| 41 | `B6-test-speed` | — (no stage item, D-1) | — | fast tier within its 50 s budget and full tier within 400 s, the full tier passing twice in a row; duplicate tests and tests that check nothing the code could break removed from both tiers, slow tests marked `slow` and fast ones unmarked, with every cited criterion, golden result and contract kept; the two removal rules in `onion-architecture` Testing |

### 8.9 Bug fixes

Bugs found in use are listed in `specs/backtester/bugs/bugs_<date>.md`. A fix spec is a folder directly under the project, `specs/backtester/<slug>-<date>/`, where the checks and skills find specs; its `Stage:` line names the bug list. It has no stage item and no roadmap row (`Stage: —`), and it changes the done specs it touches through `docs/README.md` 5.4 notes. A listed bug that needs a new feature gets its own spec (founder, 2026-12-13).

| Spec folder | Fixes | Needs | Delivers |
|---|---|---|---|
| `fixes-2026-12-13` | `bugs_2026-12-13.md` 1.1, 1.2, 1.3, 2.2, 5.1 | 19, 20, 21, 26 | Launch from a type's defaults runs (fixed timeframes filled, empty required fields block Run); rows name the type's default (`<type> default: …`), Reset splits into Undo edit and Set to default, switching risk mode back keeps the opened values; Run details shows only the run's period; equity panes span every loaded bar; Data page rows open on a click; canvas and `DESIGN.md` first |
| `run-origin-2026-12-13` | `bugs_2026-12-13.md` 3.1, 3.2 | `fixes-2026-12-13`, 20, 26 | the record keeps the base a run was compared with, as it was at launch; Run details opens with what the run changed from its config ("Edited from …", type defaults named as in Launch) and lists every parameter on its own line; Save as config… renames the run to the new config (listed, counted and reused under it); canvas and `DESIGN.md` first |
| `live-start-2026-12-15` | `bugs_2026-12-15.md` 1.1, 1.2, 1.3, 1.4 | 28, 31a, 31b | a start's link always opens (201 once the run's page exists, 202 "still starting" after 60 s); a run refused while starting shows in History as failed; a running run with no bar opens in the API and the viewer, waiting for its first bar; no step at or before the start trades or is stored; the Stop… dialog fits its box |

### 8.10 Strategy types

More of the founder's strategies as reference types (B1.32), each from its `docs/strategies/<type>/` folder, after the B1 blocks they build on. A type's spec may add shared parts (B1.14) it needs first.

| # | Block (spec folder) | Owns | Needs | Delivers |
|---|---|---|---|---|
| 38 | `B1-atr-zone-e50` | B1.32 (`atr_zone_e50`) | 18 | shared Wilder ATR and ATR ZigZag; type `atr_zone_e50` v1: ATR zones on H4, two-close E50 signal on H1, E50 limit entry with stops, MZ0 and new-zone cancels, short and long, v1/v2 as parameters; three XAUUSD configs, golden case, replay of the founder's CSVs (163 signals exact); server run and rerun |
| 40 | `B1-atr-zone-e50-variant-d` | B1.32 (`atr_zone_e50` revision 2) | 38, 39 | `atr_zone_e50` v2: `max_positions` (0 = no limit) in `hedging` mode, `skip_anchor_updates` filter, anchor update number in signals, the Anchor marker and order tags; D, D without updates 1–4 and B configs; replay of the founder's Variant D CSVs (163 signals and update numbers, 96 blocked, exact); server run with overlapping positions and rerun |

- 8.10.1 `B1-mz-e50-chain` stays B1.32's owner for `check-spec.py --stage`; a type block lists B1.32 for its own type only.

### 8.6 Stage B5: later

Not specified now. What the design keeps open for each:

- 8.6.1 B5.1 sweeps and B5.2 walk-forward: many engine runs in the worker pool, grouped under a parent run.
- 8.6.2 B5.3 tick-level: a tick `Feed` and a tick fill model behind the same ports.
- 8.6.3 B5.4 monitoring: built on the `health` endpoint and structured logs (4.8.1).
- 8.6.4 B5.5 extended analysis: computed from stored run artifacts only.
- 8.6.5 B5.6 prop-challenge check: reads run equity and trades; no engine change.
- 8.6.6 B5.7 login and per-user limits: the requester is already on every run and job (B4.7).
- 8.6.7 Broker-bar fallback (D-13): where a broker's M1 history is shorter than a timeframe's own bars, use the broker's bars before the symbol's first M1 bar, with a per-timeframe history start and the source of each range in the run's data snapshot. Not needed while M1 reaches as far back as D1 (`docs/guides/data-sources.md` 1.4); deferred by `B1-market-data` D-1 (founder, 2026-12-08).
- 8.6.8 B5.8 multi-symbol: configs already take an `instruments` list and strategies read bars through their context, so neither changes; the run record, trades, quality summary, metrics in points, spreads and the run viewer gain a symbol (`B1-strategy-sdk` D-1).
- 8.6.9 Config removal: delete a config saved with Save as config… from the web UI, through the REST API. **[P]** Only saved configs (the `saved-strategies` volume); repo configs in `backtester/strategies/` change through git. Its runs stay: each keeps its own config, and Run details already shows a deleted base as "no longer exists" (`run-origin-2026-12-13`) (founder, 2026-12-14). *Moved to B6.9 (`B6-open-access`), founder, 2026-12-14; its runs are deleted with it (`B6-open-access` D-2).*

### 8.7 Order at a glance

```mermaid
flowchart LR
    b1[1 mt5-terminal] --> b2_3[2+3 mt5-bridge] --> b4[4 data-sources] & b5[5 deploy-skeleton]
    b5 --> b6[6 walking-skeleton]
    b6 --> b7[7 minimal-chart] & b9_13[9+13 reference-data] & b11[11 strategy-sdk]
    b4 --> b9_13 & b8_10[8+10 market-data] & b16
    b6 & b9_13 --> b8_10
    b11 --> b12[12 execution]
    b12 & b9_13 --> b14[14 costs-margin]
    b8_10 & b14 --> b15[15 run-store] --> b16[16 mz-e50-core] --> b17[17 mz-e50-chain] --> b18[18 shared-parts]
    b7 --> D[design] --> b19[19 run-viewer] --> b20[20 run-panels] & b21[21 data-view]
    b15 --> b19
    b8_10 --> b20 & b21
    b15 --> b22_27[22+27 jobs] --> b23[23 api] --> b24_25[24+25 mcp]
    b23 & b20 & b21 --> b26[26 launcher]
    b23 --> b28[28 live-runner] --> b29_30[29+30 live-events] & b31[31 live-view]
    b22_27 --> b29_30
    b26 --> b31 --> b32[32 drift-check]
    b19 & b20 --> b33[33 crowded-markers]
    b19 & b20 --> b34[34 chart-jumps]
    b33 & b34 --> b35[35 table-navigation]
```

- 8.7.1 Stage order stays as in `roadmap-backtester.md` §2 (B0 → B1 → B2 → B4 → B3 → B6 → B5); a B6 block may start once the blocks it refines are `done` (`roadmap-backtester.md` 2.3). Inside B1, block 7 brings two B2 items forward (D-3).
- 8.7.2 Next step: `spec-creator` for block 2+3, `B0-mt5-bridge`.
