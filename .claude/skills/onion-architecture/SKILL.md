---
name: onion-architecture
description: Onion Architecture rules for this repo — layers, dependency direction, where code goes, when to add an interface. Use when adding or moving code in backtester/ or assistant/, designing a module or feature, deciding where a class or function belongs, adding an external dependency (MT5 bridge, Parquet, SQLite, FastAPI, MCP, files), wiring dependencies, writing tests for core logic, or reviewing structure. Overrides any generic "API → service → repository" layering advice.
---

# Onion Architecture

Dependencies point inward. The core does not know MT5, files, HTTP or MCP exist. Decision: `docs/architecture.md` ARCH-4.1–4.3. The layer table below is `backtester`'s; `assistant`'s is in its own section. Rules and Testing apply to both.

## Layers (`backtester/src/backtester/`)

| Layer | Holds | May import |
|---|---|---|
| `domain/` | Bars, orders, trades, positions, strategy types and their config schemas, fill simulation, metrics. Pure computation. | stdlib, pydantic, numeric libs |
| `app/` | Use cases (run backtest, run live demo, build report) and the ports they need (`MarketData`, `Broker`, `ReportStore`, ...) as `Protocol`s. | `domain` |
| `adapters/` | Port implementations: MT5 bridge client, Parquet cache, HTML renderer, SQLite run index, run files under `runs/`. | `app`, `domain`, any library |
| `entrypoints/` | FastAPI, MCP server, `bt` CLI. Composition root: build adapters, pass them into use cases. | everything |

Enforced by an import-linter `layers` contract (`entrypoints > adapters > app > domain`) run with lint. A failing contract means the code moves, not the contract.

## Rules

1. Ports live in `app/`, are owned by the use case that calls them, and are shaped by what it needs, not by the MT5 API.
2. Add a port only when two real implementations exist (e.g. MT5 + test fake, simulated + demo broker). One implementation → plain function or class, no `Protocol`.
3. No I/O below `adapters/`: no file, network, env vars, clock or randomness. Pass time and seeds in.
4. Wiring happens only in `entrypoints/`. No service locators, globals or DI frameworks; constructor arguments are enough.
5. Pydantic in `domain/` is for value types and config validation only. HTTP request/response models live in `entrypoints/` and map to domain types.
6. Safety rules live in the core so no wiring can skip them: live mode refuses a non-demo account via the `Broker` port; stats come only from backtest results.
7. A pure implementation of a port (e.g. the simulated broker) may live in `domain/` or `app/`; an implementation that does I/O always lives in `adapters/`.
8. Adapters stay thin: translate and call. Logic found in an adapter moves inward.
9. Names in `domain/` and `app/` use the terms in `docs/glossary.md` (run, signal run, run record, tier…). A new domain term goes into the glossary first.

## Testing

- Core (`domain/`, `app/`): fast unit tests with in-memory fakes at the ports. No MT5, no Wine, no `mock.patch` of internals.
- Adapters: few integration tests against the real dependency, marked and skippable off-server.
- Golden-result tests run the real use case with a fake `MarketData` over fixed bars.
- Levels, lowest that proves the behaviour first: domain and app unit tests with fakes; adapter integration tests; a thin end-to-end layer per entrypoint (CLI, API, deploy scripts included), only for what the entrypoint itself does.
- A test that asserts what another kept test at the same or a lower level asserts (a second entrypoint case of a result a lower test pins, a parametrize case of an input class already covered beyond its named boundaries) is not added.
- A test whose assertions hold whatever the product code does (it checks only a test helper or fake, library or framework behaviour, a value the test itself set, or a constant no spec or founder sets) is not added.
- A test is `slow` when it starts a process or server, opens a socket, waits on a real timeout or computes over 0.2 s on inputs it cannot shrink. No test phase (setup, call, teardown) takes over 0.2 s unmarked.
- Tests may share a read-only app per module (`tmp_path_factory`, wrapped in `api_server.unchanged`); a test that writes gets its own. The module fixture pins every env var the app reads at build (`BT_TIER_N`, `WEB_BASE_URL`, `PUBLIC_HOST`, `BT_*_DIR`, `MT5_BRIDGE_URL`) in `pytest.MonkeyPatch.context()`: it is set up before any function-scoped `monkeypatch`.
- Tiers: `./check.sh` is the fast tier (no `slow`, 50 s budget); `./check.sh --full` adds `slow`, then the whole web e2e suite (500 s budget).

## Shape

```python
# app/ports.py
class MarketData(Protocol):
    def bars(self, symbol: str, tf: Timeframe, start: date, end: date) -> list[Bar]: ...

# app/backtest.py
def run_backtest(strategy: Strategy, data: MarketData, period: Period) -> RunResult: ...

# adapters/parquet_cache.py
class ParquetCache:  # satisfies MarketData; falls back to an inner MarketData for missing ranges
    def __init__(self, root: Path, source: MarketData) -> None: ...

# entrypoints/cli.py
run_backtest(strategy, ParquetCache(data_dir, Mt5Bridge(url)), period)
```

## `assistant`

Layers in `assistant/src/assistant/`, with no module beside them (`assistant/main-spec` 4.1.1, D-7):

| Layer | Holds | May import |
|---|---|---|
| `domain/` | Traders and profiles, discipline rules, drawdown guard, calendar context, messages and fact bundles, usage and cost. Pure computation. | stdlib, pydantic |
| `app/` | Use cases and the ports they need (`Model`, `Backtester`, `AccountSource`, `CalendarSource`, `Store`). | `domain` |
| `adapters/` | Model providers and the scripted fake, `backtester` REST and MCP clients, account source, calendar source, SQLite. | `app`, `domain`, any library |
| `entrypoints/` | Chat API and the served chat app, webhook receiver, scheduler, `asst` CLI, composition root. | everything |

- Enforced by the import-linter `layers` contract in `assistant/pyproject.toml` (`entrypoints > adapters > app > domain`, `exhaustive = true`). `uv run lint-imports` fails on an outward import and names it.
- Module map: `assistant/main-spec` 4.1.2 says which module owns what; each block's plan sets the final names.
- `assistant` never imports `backtester` code (ARCH-1.6).
- Tiers: `./check.sh` is the fast tier (no `slow`, 30 s budget); `./check.sh --full` adds `slow`. Tests marked `docker` run in neither.
