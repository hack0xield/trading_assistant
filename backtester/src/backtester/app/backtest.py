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

from bisect import bisect_left
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time

from backtester.app.datasets import (
    CALENDAR,
    GLOBAL,
    DatasetUnavailable,
    ProfileNotFound,
    ResolvedDataset,
    account_profile,
    coverage_notes,
    resolve,
)
from backtester.app.engine import ENGINE_VERSION, StrategyFailed, run_engine
from backtester.app.market_data import current_month, ended_month, is_ended
from backtester.app.ports import Catalog, DatasetStore, PriceCache, RunStore, Terminal
from backtester.app.specs import SPECS, AccountMismatch, check_account, snapshot_specs, terms
from backtester.app.specs import instrument as specs_instrument
from backtester.app.specs import volume_rules as specs_volume_rules
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.execution.costs import unsupported
from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import (
    Bar,
    BrokerProfile,
    bars_sha256,
    from_ms,
    iso_utc,
    run_range,
    to_ms,
)
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.quality import QualityCheck
from backtester.domain.market.steps import lowest_first, steps
from backtester.domain.market.timeframe import Timeframe, period_bounds, touched_periods
from backtester.domain.metrics.metrics import Metrics, equity_curve, metrics, position_metrics
from backtester.domain.refdata.calendar import calendar_last_day, history_start
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row
from backtester.domain.runs.log import WARNING, run_log
from backtester.domain.runs.memory import estimate_mib, m1_bar_count
from backtester.domain.runs.record import Pins, candidate_sha256s, record_sha256, sha256_json
from backtester.domain.strategy.base import Rng, Strategy
from backtester.domain.strategy.config import RunConfig, config_dict, dataset_ref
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
    (B1-market-data AC-22, plan 1.7); `bt run` exits 3. `available_from` is the day the history
    starts (B4-jobs AC-11)."""

    def __init__(self, text: str, available_from: date) -> None:
        super().__init__(text)
        self.available_from = available_from


@dataclass(frozen=True)
class ReusedRun:
    """An indexed run with the same `record_sha256`; no engine ran and nothing was stored
    (B4-jobs AC-29)."""

    run_id: str


@dataclass(frozen=True)
class ProfileFile:
    """A broker profile and the SHA-256 of its file (AC-35)."""

    profile: BrokerProfile
    sha256: str


@dataclass(frozen=True)
class Replay:
    """A backtest that replays the live or signal run `run_id`: it reads from the request's
    warm-up start and trades and records only from `start_utc`, the run's start, up to
    `cutoff_utc`, the end of the run's last stored bar (B3-drift-check AC-12, D-1)."""

    run_id: str
    start_utc: datetime
    cutoff_utc: datetime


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
    name: str = ""  # the config file's name without `.json` (B1-run-store AC-12)
    requester: str = "admin"  # AC-14
    rerun_of: str | None = None
    pins: Pins | None = None  # versions to read again (AC-19, AC-20)
    warnings: tuple[str, ...] = ()  # `warning: ` lines printed before the run (B2-run-panels AC-14)
    origin: dict | None = None  # what the run was edited from (run-origin-2026-12-13 AC-1)
    replay: Replay | None = None  # B3-drift-check AC-12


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
    positions: tuple[int, float | None] | None = None  # hedging runs only (AC-26, AC-27)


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


def _dataset_pin(
    name: str,
    pins: Pins | None,
    definitions: Mapping[str, DatasetDefinition],
    profile: BrokerProfile,
) -> tuple[int, str] | None:
    """The version and rows hash the record gives for the dataset, when its scope is the one the
    run reads (B1-run-store AC-20, 6.14)."""
    d = definitions.get(name)
    if pins is None or d is None or name not in pins.datasets:
        return None
    scope = GLOBAL if d.scope == "global" else profile.id
    found_scope, number, digest = pins.datasets[name]
    return (number, digest) if found_scope == scope else None


def _read_dataset(
    name: str,
    pin: int | None,
    recorded: tuple[int, str] | None,
    definitions: Mapping[str, DatasetDefinition],
    store: DatasetStore,
    profile: BrokerProfile,
    progress: Callable[[str], None],
) -> ResolvedDataset:
    """`resolve`, reading the recorded version when the config pins none and it is stored with
    the recorded hash; else the latest, with AC-24's warning."""
    if pin is None and recorded is not None:
        scope = GLOBAL if definitions[name].scope == "global" else profile.id
        number, digest = recorded
        found = next((v for v in store.versions(name, scope) if v.number == number), None)
        if found is None:
            progress(f"warning: dataset {name} v{number} missing")
        elif found.rows_sha256 != digest:
            progress(f"warning: dataset {name} v{number} changed")
        else:
            pin = number
    return resolve(name, pin, definitions, store, profile.id, profile.server_time)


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
    read: Callable[[str], ResolvedDataset],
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
        found = read(SPECS)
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
    read: Callable[[str], ResolvedDataset],
) -> tuple[ResolvedDataset, list[Row]]:
    """The `trading_calendar` version the run reads, the listed one, else the latest, and its rows
    for the symbol; needed even when the config does not list it (B1-market-data AC-19, AC-43)."""
    found = next((r for r in listed if r.info.name == CALENDAR), None)
    if found is None:
        try:
            found = read(CALENDAR)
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
            f"Add --accept-short-history to run from {day.isoformat()}",
            day,
        )
    progress(f"warning: short history accepted: running from {day.isoformat()}")
    accepted = replace(request, from_day=day)
    entry = {
        "requested_start_utc": iso_utc(start),
        "history_start_utc": iso_utc(first),
        "accepted": True,
    }
    return accepted, entry


@dataclass(frozen=True)
class Prepared:
    """What a run reads before its bars: the broker profile, the datasets, the instrument specs
    and the terminal, checked as a backtest checks them; shared by backtests and live runs
    (B3-live-runner D-5, 6.2). `request` runs from the history start when short history was
    accepted; `asked` is the request as given."""

    request: RunRequest
    asked: RunRequest
    found: ProfileFile
    listed: list[ResolvedDataset]
    calendar: ResolvedDataset
    calendar_rows: list[Row]
    specs: ResolvedDataset
    short: dict | None
    start: datetime
    end: datetime
    last_day: date
    terminal: Callable[[], Terminal]

    @property
    def profile(self) -> BrokerProfile:
        return self.found.profile

    def used(self) -> dict[str, ResolvedDataset]:
        """Every dataset the run reads, by name."""
        return {r.info.name: r for r in self.listed} | {SPECS: self.specs, CALENDAR: self.calendar}

    def instrument(self, at: datetime) -> Instrument:
        """The symbol's instrument as of `at`, the first bar's close (AC-35)."""
        symbol = self.request.config.symbol
        row = self.specs.data.row((symbol,), at)
        if row is None:
            raise RunError(f"dataset {SPECS} has no row for {symbol} at the first bar")
        instrument = specs_instrument(symbol, row)
        if instrument.currency_profit != PROFIT_CURRENCY:
            raise RunError(
                f"{symbol} pays profit in {instrument.currency_profit}; only USD is supported yet"
            )
        return instrument


def prepare(
    request: RunRequest,
    *,
    profiles: list[ProfileFile],
    catalog: Catalog,
    terminal_for: Callable[[BrokerProfile], Terminal],
    now: datetime,
    progress: Callable[[str], None],
    definitions: Mapping[str, DatasetDefinition],
    datasets: DatasetStore,
    show_time: Callable[[datetime], str] = iso_utc,
    admit: Callable[[int, int], None] | None = None,
) -> Prepared:
    """The run's profile, datasets, history start and instrument specs, in the order of the
    module's docstring; raises RunError or ShortHistory."""
    config = request.config
    symbol, tf = config.symbol, config.lowest
    found = _profile(request, profiles, catalog, now)
    profile = found.profile
    if request.strategy.needs_daily_close and profile.daily_close is None:
        raise RunError(f"broker profile {profile.id} has no daily_close")
    if symbol not in profile.symbols:
        raise RunError(f"{symbol} is not in broker profile {profile.id}")
    pins = request.pins

    def read(name: str, pin: int | None = None) -> ResolvedDataset:
        recorded = _dataset_pin(name, pins, definitions, profile)
        return _read_dataset(name, pin, recorded, definitions, datasets, profile, progress)

    try:
        listed = [read(*dataset_ref(ref)) for ref in config.datasets]
    except DatasetUnavailable as e:
        raise RunError(str(e)) from e
    calendar, calendar_rows = _calendar(listed, symbol, profile, definitions, datasets, read)
    asked = request
    request, short = _history(request, calendar_rows, profile, progress)
    start, end = run_range(profile.server_time, request.from_day, request.to_day)
    for line in coverage_notes(listed, start, end, show_time):
        progress(line)
    last_day = calendar_last_day(calendar.info.last_utc, profile.server_time)
    if admit is not None:  # before anything that may reach the terminal (AC-10)
        n = m1_bar_count(
            calendar_rows,
            profile.server_time,
            request.from_day,
            request.to_day,
            last_day,
            now,
        )
        admit(estimate_mib(n, tf), n)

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

    specs = _specs(listed, symbol, profile, definitions, datasets, terminal, now, read)
    own = [r for r in datasets.rows(specs.info) if r["symbol"] == symbol]
    refused = unsupported(symbol, own, start, end)  # before any bars are requested
    if refused is not None:
        raise RunError(refused)
    return Prepared(
        request=request,
        asked=asked,
        found=found,
        listed=listed,
        calendar=calendar,
        calendar_rows=calendar_rows,
        specs=specs,
        short=short,
        start=start,
        end=end,
        last_day=last_day,
        terminal=terminal,
    )


def month_bars(
    p: Prepared,
    cache: PriceCache,
    now: datetime,
    progress: Callable[[str], None],
    cutoff: datetime | None = None,
) -> Iterator[tuple[dict, list[Bar]]]:
    """Per M1 month of the run that has started, oldest first: its `data_snapshot` entry and its
    M1 bars inside the run's range; ended months from the cache, the current one from the
    terminal (B1-market-data AC-1, AC-9, plan 1.5). With `cutoff`, only the bars opening before
    it, and the current month's entry covers only those (B3-drift-check D-7)."""
    request, profile = p.request, p.profile
    symbol, pins = request.config.symbol, request.pins
    end = p.end if cutoff is None else min(p.end, cutoff)
    for month in touched_periods(M1, p.start, p.end):
        first = period_bounds(M1, month)[0]
        if first > now or first >= end:  # not started (6.1), or after the cut-off
            continue
        if is_ended(M1, month, now):
            month_pin = None
            if pins is not None and (pins.profile_id, pins.symbol) == (profile.id, symbol):
                month_pin = pins.months.get(month)  # 6.14
            got = ended_month(profile.id, symbol, month, cache, p.terminal, progress, month_pin)
        else:  # fetched on every run, never stored
            got = current_month(symbol, month, p.terminal(), progress)
            if cutoff is not None:
                got = replace(got, bars=[b for b in got.bars if b.time_utc < cutoff])
        yield got.entry(), [b for b in got.bars if p.start <= b.time_utc < end]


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
    admit: Callable[[int, int], None] | None = None,
    loaded: Callable[[], None] | None = None,
    reuse: Callable[[list[str]], str | None] | None = None,
) -> RunResult | ReusedRun:
    warnings = list(request.warnings)
    shown = progress
    replay = request.replay
    if replay is not None:  # reads what there is before the run's start (B3-drift-check D-1)
        request = replace(request, accept_short_history=True)

    def progress(line: str) -> None:
        if line.startswith(WARNING):  # kept for the run log (B2-run-panels AC-14)
            warnings.append(line)
        shown(line)

    p = prepare(
        request,
        profiles=profiles,
        catalog=catalog,
        terminal_for=terminal_for,
        now=now,
        progress=progress,
        definitions=definitions,
        datasets=datasets,
        show_time=show_time,
        admit=admit,
    )
    request, asked, found, profile = p.request, p.asked, p.found, p.profile
    config, specs, calendar = request.config, p.specs, p.calendar
    symbol, tf = config.symbol, config.lowest
    # A replay stores and checks only its run's period: from its start to the cut-off, read
    # from the warm-up start (B3-drift-check AC-12, D-1).
    start, end = p.start, p.end
    if replay is not None:
        start, end = replay.start_utc, replay.cutoff_utc
    until = now if replay is None else min(now, replay.cutoff_utc)
    cutoff = None if replay is None else replay.cutoff_utc

    # One builder per timeframe, all fed from the same M1 months (B1-strategy-sdk AC-14).
    tfs = lowest_first(config.timeframes)
    builders = {t: BarBuilder(t, profile.server_time) for t in tfs}
    quality = QualityCheck(profile.server_time, p.calendar_rows, p.last_day, start, end)
    m1 = M1Columns(profile.server_time)
    months: list[dict] = []
    for entry, inside in month_bars(p, cache, now, progress, cutoff):
        months.append(entry)
        for builder in builders.values():
            builder.add(inside)
        quality.add(inside)
        m1.add(b for b in inside if b.time_utc + M1.bar <= until)
    if loaded is not None:
        loaded()
    c = config.costs
    if c.spread_points == "bar" and c.min_spread_points == 0:
        zero = sum(1 for x in m1.spreads if x == 0)
        if zero:
            progress(
                f"warning: {zero} of {len(m1.spreads)} M1 bars have spread 0; "
                "set costs.min_spread_points"
            )
    # A bar closing after `now` is still forming: dropped (AC-17).
    kept, run_steps = steps({t: b.closed() for t, b in builders.items()}, until)
    del builders
    # A replay keeps the bars of the steps it trades: those closing at or after its start.
    by_tf = {t: [c.bar for c in kept[t] if replay is None or c.close_utc >= start] for t in tfs}
    bars = by_tf[tf]
    if not bars:  # 6.1: also a period that ends before an accepted history start
        raise RunError(
            f"no bars for {symbol} {tf} from {asked.from_day.isoformat()} "
            f"to {asked.to_day.isoformat()}"
        )
    checked_quality = quality.result(p.short) | {
        "trading_calendar": {"profile": calendar.info.scope, "version": calendar.info.number}
    }
    # AC-35; a replay's as of its warm-up's first bar, as its run's (app/live.py)
    instrument = p.instrument(kept[tf][0].bar.time_utc + tf.bar)

    strategy_type = request.strategy
    declared = _declared(strategy_type, request.params)
    record = _record(
        request, run_id, now, app_version, strategy_type, found, instrument, (start, end), bars
    )
    from_day, to_day = request.from_day, request.to_day
    if replay is not None:  # as a live record's period (app/live.py `_stamp`)
        from_day = profile.server_time.to_server(start).date()
        to_day = profile.server_time.to_server(bars[-1].time_utc).date()
        record["period"]["from"], record["period"]["to"] = from_day.isoformat(), to_day.isoformat()
    record["chart_elements"] = [{"name": e.name, "kind": e.kind} for e in declared]  # AC-33
    record["fill_model"] = dict(FILL_MODEL)
    record["timeframes"] = [_bars_info(by_tf[t]) | {"timeframe": str(t)} for t in tfs]  # AC-24
    record["data_snapshot"] = {"id": sha256_json(months), "months": months}  # AC-17
    used = p.used()
    record["datasets"] = [used[name].record() for name in sorted(used)]  # AC-29, AC-20
    record["record_sha256"] = record_sha256(record)  # AC-13
    if reuse is not None:  # B4-jobs AC-29: the engine has not run, so the flags are not final
        varying = [n for n, r in used.items() if r.info.definition.earliest_applies_before]
        reused = reuse(candidate_sha256s(record, varying))
        if reused is not None:
            return ReusedRun(reused)
    strategy = strategy_type(request.params)
    engine = run_engine(
        strategy,
        kept,
        run_steps,
        instrument,
        config.sizing(),
        config.cost_settings(),
        request.seed,
        make_rng,
        datasets={r.info.name: r.data for r in p.listed},
        elements=declared,
        m1=m1,
        period_end=end,
        progress=progress,
        terms_at=lambda t: terms(specs.data.row((symbol,), t)),
        rule=profile.server_time,
        account=config.account_settings(),
        daily_close=profile.daily_close,
        rules_at=lambda t: specs_volume_rules(specs.data.row((symbol,), t)),
        trade_from=None if replay is None else replay.start_utc,
    )
    positions = None
    if config.account_settings().mode == "hedging":  # D-6: netting files stay as they were
        last = kept[tf][-1]
        k = bisect_left(m1.times, to_ms(last.close_utc)) - 1
        last_m1 = from_ms(m1.times[max(k, 0)]) if len(m1) else last.bar.time_utc
        positions = position_metrics(
            engine.trades, engine.orders, last_m1, instrument.contract_size
        )
    del m1
    balance = config.account_settings().balance
    result = metrics(
        engine.trades,
        balance,
        instrument.point,
        lambda t: profile.server_time.to_server(t).date(),
    )
    equity = equity_curve(engine.trades, start, balance)
    # The engine set the `earliest_used` flags as it read (1.9): same keys, final values.
    record["datasets"] = [used[name].record() for name in sorted(used)]
    record["record_sha256"] = record_sha256(record)
    log = run_log(
        warnings,
        checked_quality,
        engine.trades,
        symbol,
        start,
        lambda d: profile.server_time.to_utc(datetime.combine(d, time())),
    )
    folder = runs.write(
        run_id,
        record,
        result.as_dict() | _position_keys(positions),
        engine.trades,
        by_tf,
        engine.elements,
        checked_quality,
        engine.orders,
        engine.signals,
        equity,
        log,
    )
    return RunResult(
        run_id=run_id,
        folder=folder,
        strategy_type=strategy_type.type_id,
        strategy_version=strategy_type.version,
        symbol=symbol,
        timeframe=str(tf),
        timeframes=tuple(str(t) for t in tfs),
        from_day=from_day,
        to_day=to_day,
        start_utc=start,
        end_utc=end,
        bar_count=len(bars),
        first_bar_utc=bars[0].time_utc,
        last_bar_utc=bars[-1].time_utc,
        metrics=result,
        quality=checked_quality,
        counts=run_counts(engine.orders, engine.signals, engine.trades),
        positions=positions,
    )


def _position_keys(positions: tuple[int, float | None] | None) -> dict:
    """The two `metrics.json` keys a hedging run adds outside `Metrics` (D-6)."""
    if positions is None:
        return {}
    return {"max_open_positions": positions[0], "peak_open_risk_usd": positions[1]}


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
    record: dict = {
        "run_id": run_id,
        "created_utc": iso_utc(now),
        "strategy": {
            "type": strategy_type.type_id,
            "version": strategy_type.version,
            "name": request.name,
        },
        "requester": request.requester,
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
        "config_sha256": sha256_json(config),
        "seed": request.seed,
        "bars": _bars_info(bars),
    }
    if request.rerun_of is not None:
        record["rerun_of"] = request.rerun_of
    if request.origin is not None:
        record["origin"] = request.origin
    if request.replay is not None:  # in `record_sha256` (B3-drift-check AC-21)
        record["replay"] = {
            "run_id": request.replay.run_id,
            "cutoff_utc": iso_utc(request.replay.cutoff_utc),
        }
    return record


def _bars_info(bars: list[Bar]) -> dict:
    """Count, first and last open time (UTC) and SHA-256 of one timeframe's bars (AC-35;
    B1-strategy-sdk AC-24)."""
    return {
        "count": len(bars),
        "first_utc": iso_utc(bars[0].time_utc) if bars else None,
        "last_utc": iso_utc(bars[-1].time_utc) if bars else None,
        "sha256": bars_sha256(bars),
    }
