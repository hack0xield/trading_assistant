"""`run_backtest`: cached bars to a stored run (B1-walking-skeleton AC-5–AC-22, AC-31–AC-35;
B1-market-data AC-1, AC-17, AC-19–AC-25, AC-32, AC-43).

Order of work (B1-market-data plan 1.6): broker profile, symbol, listed datasets, the
`trading_calendar` version, instrument specs, M1 months, built bars, instrument as of the first
bar, engine, metrics, record, run folder. The short-history stop comes before anything that may
reach the terminal (AC-22). The terminal is reached only when the profile has no
instrument specs row for the symbol or an M1 month is missing or not ended, and its account is
checked first (D-3, plan 1.3; B1-reference-data AC-35, AC-36). M1 months are read oldest first,
one at a time, and each is dropped once its bars are built (B1-market-data plan 1.5); the
engine fills orders on their M1 bars, kept as columns, so a run needs no other bars
(B1-execution AC-7, plan 1.2, 1.3).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime

from backtester.app.datasets import (
    CALENDAR,
    DatasetUnavailable,
    ProfileNotFound,
    ResolvedDataset,
    account_profile,
    coverage_notes,
    resolve,
    resolve_datasets,
)
from backtester.app.engine import ENGINE_VERSION, StrategyFailed, run_engine
from backtester.app.market_data import current_month, ended_month, is_ended
from backtester.app.ports import Catalog, DatasetStore, PriceCache, RunStore, Terminal
from backtester.app.specs import SPECS, AccountMismatch, check_account, snapshot_specs, terms
from backtester.app.specs import instrument as specs_instrument
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.execution.costs import unsupported
from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import (
    Bar,
    BrokerProfile,
    bars_sha256,
    iso_utc,
    run_range,
)
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.quality import QualityCheck
from backtester.domain.market.steps import lowest_first, steps
from backtester.domain.market.timeframe import Timeframe, period_bounds, touched_periods
from backtester.domain.metrics.metrics import Metrics, metrics
from backtester.domain.refdata.calendar import calendar_last_day, history_start
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row
from backtester.domain.strategy.base import Rng, Strategy
from backtester.domain.strategy.config import RunConfig, config_dict
from backtester.domain.strategy.elements import ChartElement, declared_problems
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.signals import Signal

PROFIT_CURRENCY = "USD"  # D-5
# How orders fill (B1-execution AC-32, D-1, D-2); `version` rises when fills change.
FILL_MODEL = {"timeframe": "M1", "same_bar": "worst_case", "version": 1}
M1 = Timeframe.M1
_END_OF_TIME = datetime.max.replace(tzinfo=UTC)


class RunError(Exception):
    """The run can't go on; the text is the spec's, one line."""


class ShortHistory(RunError):
    """The run starts before the symbol's history and short history was not accepted
    (B1-market-data AC-22, plan 1.7); `bt run` exits 3."""


@dataclass(frozen=True)
class ProfileFile:
    """A broker profile and the SHA-256 of its file (AC-35)."""

    profile: BrokerProfile
    sha256: str


@dataclass(frozen=True)
class RunRequest:
    config: RunConfig
    params: StrategyParams
    strategy: type[Strategy]
    from_day: date
    to_day: date
    seed: int
    login: int
    server: str
    accept_short_history: bool = False  # B1-market-data AC-23


@dataclass(frozen=True)
class RunCounts:
    """Order events by kind, counting only rows with an order ID, signals and ambiguous trades
    (B1-execution AC-57, plan 1.10)."""

    placed: int
    filled: int
    cancelled: int
    expired: int
    rejected: int
    signals: int
    ambiguous: int


def run_counts(orders: list[OrderEvent], signals: list[Signal], trades: list[Trade]) -> RunCounts:
    events = [e.event for e in orders if e.order_id is not None]
    return RunCounts(
        placed=events.count("placed"),
        filled=events.count("filled"),
        cancelled=events.count("cancelled"),
        expired=events.count("expired"),
        rejected=events.count("rejected"),
        signals=len(signals),
        ambiguous=sum(1 for t in trades if t.ambiguous),
    )


@dataclass(frozen=True)
class RunResult:
    run_id: str
    folder: str
    strategy_type: str
    strategy_version: int
    symbol: str
    timeframe: str  # the lowest
    timeframes: tuple[str, ...]  # lowest first (B1-strategy-sdk AC-26)
    from_day: date
    to_day: date
    start_utc: datetime
    end_utc: datetime
    bar_count: int
    first_bar_utc: datetime
    last_bar_utc: datetime
    metrics: Metrics
    quality: dict  # B1-market-data AC-30
    counts: RunCounts


def _profile(
    request: RunRequest, profiles: list[ProfileFile], catalog: Catalog, now: datetime
) -> ProfileFile:
    """The account's stored profile, or the one for its server, stored now (AC-10–AC-12)."""
    try:
        profile = account_profile(
            request.login, request.server, [p.profile for p in profiles], catalog, now
        )
    except ProfileNotFound as e:
        raise RunError(str(e)) from e
    return next(p for p in profiles if p.profile.id == profile.id)


def _has_row(specs: ResolvedDataset, symbol: str) -> bool:
    """Whether the version has any row for the symbol; a read at the end of time finds its
    latest one and never sets `earliest_used`."""
    return specs.data.row((symbol,), _END_OF_TIME) is not None


def _specs(
    listed: list[ResolvedDataset],
    symbol: str,
    profile: BrokerProfile,
    definitions: Mapping[str, DatasetDefinition],
    store: DatasetStore,
    terminal: Callable[[], Terminal],
    now: datetime,
) -> ResolvedDataset:
    """The `instrument_specs` version the run reads: the listed one, else the latest, taking a
    snapshot first when the profile has no row for the symbol (AC-29, AC-36)."""
    for r in listed:
        if r.info.name == SPECS:
            if not _has_row(r, symbol):
                raise RunError(f"dataset {SPECS} v{r.info.number} has no row for {symbol}")
            return r
    d = definitions.get(SPECS)
    if d is None:
        raise RunError(f"unknown dataset: {SPECS}")
    try:
        found = resolve(SPECS, None, definitions, store, profile.id, profile.server_time)
    except DatasetUnavailable:
        found = None
    if found is None or not _has_row(found, symbol):
        snapshot_specs(profile, terminal(), store, d, now)
        found = resolve(SPECS, None, definitions, store, profile.id, profile.server_time)
    return found


def _calendar(
    listed: list[ResolvedDataset],
    symbol: str,
    profile: BrokerProfile,
    definitions: Mapping[str, DatasetDefinition],
    store: DatasetStore,
) -> tuple[ResolvedDataset, list[Row]]:
    """The `trading_calendar` version the run reads, the listed one, else the latest, and its rows
    for the symbol; needed even when the config does not list it (B1-market-data AC-19, AC-43)."""
    found = next((r for r in listed if r.info.name == CALENDAR), None)
    if found is None:
        try:
            found = resolve(CALENDAR, None, definitions, store, profile.id, profile.server_time)
        except DatasetUnavailable as e:
            raise RunError(str(e)) from e
    rows = [r for r in store.rows(found.info) if r["symbol"] == symbol]
    if not rows:
        raise RunError(
            f"dataset {CALENDAR} has no rows for {symbol} in broker profile {profile.id}; "
            "run bt data infer-calendar"
        )
    return found, rows


def _history(
    request: RunRequest,
    calendar_rows: list[Row],
    profile: BrokerProfile,
    progress: Callable[[str], None],
) -> tuple[RunRequest, dict | None]:
    """The request to run, from the history start when short history is accepted, and the
    `short_history` entry of `quality.json` (B1-market-data AC-21–AC-24, D-7)."""
    tf, rule = request.config.lowest, profile.server_time
    first = history_start(calendar_rows, tf)
    start = run_range(rule, request.from_day, request.to_day)[0]
    if first is None or start >= first:
        return request, None
    day = rule.to_server(first).date()
    if not request.accept_short_history:
        raise ShortHistory(
            f"short history: {request.config.symbol} {tf} starts {day.isoformat()}, after the "
            f"run's start {request.from_day.isoformat()}; available from {day.isoformat()}. "
            f"Add --accept-short-history to run from {day.isoformat()}"
        )
    progress(f"warning: short history accepted: running from {day.isoformat()}")
    accepted = replace(request, from_day=day)
    entry = {
        "requested_start_utc": iso_utc(start),
        "history_start_utc": iso_utc(first),
        "accepted": True,
    }
    return accepted, entry


def _sha256_json(obj: object) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def run_backtest(
    request: RunRequest,
    *,
    profiles: list[ProfileFile],
    catalog: Catalog,
    cache: PriceCache,
    terminal_for: Callable[[BrokerProfile], Terminal],
    runs: RunStore,
    now: datetime,
    run_id: str,
    make_rng: Callable[[int], Rng],
    app_version: str,
    progress: Callable[[str], None],
    definitions: Mapping[str, DatasetDefinition],
    datasets: DatasetStore,
    show_time: Callable[[datetime], str] = iso_utc,
) -> RunResult:
    config = request.config
    symbol, tf = config.symbol, config.lowest
    found = _profile(request, profiles, catalog, now)
    profile = found.profile
    if symbol not in profile.symbols:
        raise RunError(f"{symbol} is not in broker profile {profile.id}")
    try:
        listed = resolve_datasets(
            config.datasets, definitions, datasets, profile.id, profile.server_time
        )
    except DatasetUnavailable as e:
        raise RunError(str(e)) from e
    calendar, calendar_rows = _calendar(listed, symbol, profile, definitions, datasets)
    asked = request
    request, short = _history(request, calendar_rows, profile, progress)
    start, end = run_range(profile.server_time, request.from_day, request.to_day)
    for line in coverage_notes(listed, start, end, show_time):
        progress(line)

    checked: list[Terminal] = []

    def terminal() -> Terminal:
        """Built on first need; its account must be the one of MT5_LOGIN and MT5_SERVER."""
        if not checked:
            candidate = terminal_for(profile)
            try:
                check_account(candidate, request.login, request.server)
            except AccountMismatch as e:
                raise RunError(str(e)) from e
            checked.append(candidate)
        return checked[0]

    specs = _specs(listed, symbol, profile, definitions, datasets, terminal, now)
    own = [r for r in datasets.rows(specs.info) if r["symbol"] == symbol]
    refused = unsupported(symbol, own, start, end)  # before any bars are requested
    if refused is not None:
        raise RunError(refused)

    # One builder per timeframe, all fed from the same M1 months (B1-strategy-sdk AC-14).
    tfs = lowest_first(config.timeframes)
    builders = {t: BarBuilder(t, profile.server_time) for t in tfs}
    last_day = calendar_last_day(calendar.info.last_utc, profile.server_time)
    quality = QualityCheck(profile.server_time, calendar_rows, last_day, start, end)
    m1 = M1Columns(profile.server_time)
    months: list[dict] = []
    for month in touched_periods(M1, start, end):
        if period_bounds(M1, month)[0] > now:  # not started (6.1)
            continue
        if is_ended(M1, month, now):
            read = ended_month(profile.id, symbol, month, cache, terminal, progress)
        else:  # fetched on every run, never stored
            read = current_month(symbol, month, terminal(), progress)
        months.append(read.entry())
        inside = [b for b in read.bars if start <= b.time_utc < end]
        for builder in builders.values():
            builder.add(inside)
        quality.add(inside)
        m1.add(b for b in inside if b.time_utc + M1.bar <= now)
    c = config.costs
    if c.spread_points == "bar" and c.min_spread_points == 0:
        zero = sum(1 for x in m1.spreads if x == 0)
        if zero:
            progress(
                f"warning: {zero} of {len(m1.spreads)} M1 bars have spread 0; "
                "set costs.min_spread_points"
            )
    # A bar closing after `now` is still forming: dropped (AC-17).
    kept, run_steps = steps({t: b.closed() for t, b in builders.items()}, now)
    del builders
    by_tf = {t: [c.bar for c in kept[t]] for t in tfs}
    bars = by_tf[tf]
    if not bars:  # 6.1: also a period that ends before an accepted history start
        raise RunError(
            f"no bars for {symbol} {tf} from {asked.from_day.isoformat()} "
            f"to {asked.to_day.isoformat()}"
        )
    checked_quality = quality.result(short) | {
        "trading_calendar": {"profile": calendar.info.scope, "version": calendar.info.number}
    }

    row = specs.data.row((symbol,), bars[0].time_utc + tf.bar)  # AC-35
    if row is None:
        raise RunError(f"dataset {SPECS} has no row for {symbol} at the first bar")
    instrument = specs_instrument(symbol, row)
    if instrument.currency_profit != PROFIT_CURRENCY:
        raise RunError(
            f"{symbol} pays profit in {instrument.currency_profit}; only USD is supported yet"
        )

    strategy_type = request.strategy
    declared = _declared(strategy_type, request.params)
    strategy = strategy_type(request.params)
    engine = run_engine(
        strategy,
        kept,
        run_steps,
        instrument,
        config.risk.volume,
        config.cost_settings(),
        request.seed,
        make_rng,
        datasets={r.info.name: r.data for r in listed},
        elements=declared,
        m1=m1,
        period_end=end,
        progress=progress,
        terms_at=lambda t: terms(specs.data.row((symbol,), t)),
        rule=profile.server_time,
        account=config.account_settings(),
    )
    del m1
    result = metrics(engine.trades, config.account_settings().balance)
    record = _record(
        request, run_id, now, app_version, strategy_type, found, instrument, (start, end), bars
    )
    record["chart_elements"] = [{"name": e.name, "kind": e.kind} for e in declared]  # AC-33
    record["fill_model"] = dict(FILL_MODEL)
    record["timeframes"] = [_bars_info(by_tf[t]) | {"timeframe": str(t)} for t in tfs]  # AC-24
    record["data_snapshot"] = {"id": _sha256_json(months), "months": months}  # AC-17
    used = {r.info.name: r for r in listed} | {SPECS: specs, CALENDAR: calendar}
    record["datasets"] = [used[name].record() for name in sorted(used)]  # AC-29, AC-20
    folder = runs.write(
        run_id,
        record,
        result.as_dict(),
        engine.trades,
        by_tf,
        engine.elements,
        checked_quality,
        engine.orders,
        engine.signals,
    )
    return RunResult(
        run_id=run_id,
        folder=folder,
        strategy_type=strategy_type.type_id,
        strategy_version=strategy_type.version,
        symbol=symbol,
        timeframe=str(tf),
        timeframes=tuple(str(t) for t in tfs),
        from_day=request.from_day,
        to_day=request.to_day,
        start_utc=start,
        end_utc=end,
        bar_count=len(bars),
        first_bar_utc=bars[0].time_utc,
        last_bar_utc=bars[-1].time_utc,
        metrics=result,
        quality=checked_quality,
        counts=run_counts(engine.orders, engine.signals, engine.trades),
    )


def _declared(strategy_type: type[Strategy], params: StrategyParams) -> list[ChartElement]:
    """The chart elements the type declares for the run's parameters; a broken list fails the run
    as a setup error (B1-strategy-sdk AC-46)."""
    try:
        declared = list(strategy_type.chart_elements(params))
    except Exception as e:
        raise StrategyFailed(strategy_type.type_id, None, f"{type(e).__name__}: {e}") from e
    problems = declared_problems(declared)
    if problems:
        raise StrategyFailed(strategy_type.type_id, None, problems[0])
    return declared


def _record(
    request: RunRequest,
    run_id: str,
    now: datetime,
    app_version: str,
    strategy_type: type[Strategy],
    found: ProfileFile,
    instrument: Instrument,
    period: tuple[datetime, datetime],
    bars: list[Bar],
) -> dict:
    """Every version the run ran on (AC-35)."""
    config = config_dict(request.config)
    start, end = period
    return {
        "run_id": run_id,
        "created_utc": iso_utc(now),
        "strategy": {"type": strategy_type.type_id, "version": strategy_type.version},
        "engine_version": ENGINE_VERSION,
        "app_version": app_version,
        "account": {"login": request.login, "server": request.server},
        "broker_profile": {"id": found.profile.id, "sha256": found.sha256},
        "instrument": {
            "symbol": instrument.symbol,
            "digits": instrument.digits,
            "contract_size": instrument.contract_size,
            "currency_profit": instrument.currency_profit,
        },
        "timeframe": str(request.config.lowest),
        "period": {
            "from": request.from_day.isoformat(),
            "to": request.to_day.isoformat(),
            "start_utc": iso_utc(start),
            "end_utc": iso_utc(end),
        },
        "config": config,
        "config_sha256": _sha256_json(config),
        "seed": request.seed,
        "bars": _bars_info(bars),
    }


def _bars_info(bars: list[Bar]) -> dict:
    """Count, first and last open time (UTC) and SHA-256 of one timeframe's bars (AC-35;
    B1-strategy-sdk AC-24)."""
    return {
        "count": len(bars),
        "first_utc": iso_utc(bars[0].time_utc) if bars else None,
        "last_utc": iso_utc(bars[-1].time_utc) if bars else None,
        "sha256": bars_sha256(bars),
    }
