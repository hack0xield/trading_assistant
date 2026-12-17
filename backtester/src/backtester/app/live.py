"""Live and signal runs: start checks, warm-up, a step per closed bar, the growing run folder
(B3-live-runner D-2, D-4–D-7, spec 6.1, 6.2, 7.2).

A run reads what a backtest reads before its bars (`prepare`, `month_bars`), from the warm-up
start (`--from`) up to its start, and passes the strategy every step of those bars with no order
kept (D-5, AC-10). Then it polls the terminal every `POLL_SECONDS` for the newest M1 bars: a
step is due once MT5 shows an M1 bar at or after its time (AC-11, AC-12). `LiveSteps` takes only
final M1 bars, so the forming bar is given to a copy of it, which yields the steps it closes
without keeping its values. A live run steps on `LiveBroker` and sends the step's orders in the
same poll (AC-12); a signal run fills on the simulated `Broker` and writes nothing to MT5 (D-4,
AC-23). After a poll that changed anything the run folder and its index row are rewritten
(D-1). The demo check lives here, so no wiring skips it (ARCH-7.2).

A stop cancels the run's MT5 orders and closes or leaves its positions, retrying for up to
`STOP_SECONDS` (D-7, AC-32), then seals the folder (AC-33). `resume_live` rebuilds the strategy
by replaying every step from the warm-up start (D-5): a signal run trades its stored steps again,
except those that got no order when they ran (the record's `live.untraded` step ranges), so its
simulated broker holds what it held and fills on the bars it missed (D-11); a live run
replays with no order and then adopts what MT5 did while it was down (AC-37). While the terminal
does not answer, the run stays `running`, sends nothing, and gives the steps that closed
meanwhile no order (AC-38).

The run's log gets a row for each order event, trade and requote it records, its start, resume
and end, and each outage of `OUTAGE` or more (B3-live-events AC-5–AC-11, D-5); a resumed run
reads its stored rows back and only adds to them.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Literal, Protocol

from backtester.app.backtest import (
    FILL_MODEL,
    ProfileFile,
    RunRequest,
    _bars_info,
    _declared,
    _record,
    month_bars,
    prepare,
)
from backtester.app.engine import ENGINE_VERSION, Engine, EngineResult, OrderBroker, StrategyFailed
from backtester.app.live_broker import _LOOKBACK, Left, LiveBroker
from backtester.app.ports import Catalog, DatasetStore, OrderTerminal, PriceCache, Terminal
from backtester.app.specs import terms
from backtester.app.specs import volume_rules as specs_volume_rules
from backtester.domain.execution.broker import Broker, OrderEvent, Trade
from backtester.domain.market.broker import Bar, BrokerProfile, iso_utc
from backtester.domain.market.live_steps import LiveSteps
from backtester.domain.market.steps import Step, lowest_first
from backtester.domain.market.terminal import DEMO, MARGIN_MODES, TRADE_MODES, mode_name
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import EquityPoint, equity_curve, metrics, position_metrics
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.runs.index import IndexRow, index_row
from backtester.domain.runs.live_events import (
    PROBLEM,
    STRATEGY_SIGNAL,
    TRADE_SIGNAL,
    Problem,
    common_data,
    mt5_refusal,
    order_data,
    problem_data,
    signal_data,
)
from backtester.domain.runs.log import (
    WARNING,
    LogRow,
    back_row,
    failed_row,
    lost_row,
    order_row,
    requote_row,
    run_log,
    run_row,
    trade_row,
)
from backtester.domain.runs.record import record_sha256, sha256_json
from backtester.domain.strategy.base import Rng, Strategy
from backtester.domain.strategy.config import (
    Account,
    ConfigError,
    RunConfig,
    UnknownType,
    config_dict,
    parse_config,
)
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.signals import Signal

POLL_SECONDS = 2.0  # AC-12: a step's orders reach MT5 within 10 s of the bar that closes it
HEDGING = 2  # ACCOUNT_MARGIN_MODE_RETAIL_HEDGING (D-8)
EVENT_TYPE = "live_run.status"  # AC-48
STOP_SECONDS = timedelta(seconds=60)  # AC-32: how long a stop retries cancels and closes
OUTAGE = timedelta(seconds=60)  # B3-live-events D-5: no answer this long gets log rows
M1 = Timeframe.M1
Mode = Literal["live", "signal"]


class LiveRefused(Exception):
    """A start check failed (AC-3–AC-6); the text is the spec's, one line. Nothing was stored."""


class NotDemo(Exception):
    """The account stopped being a demo account while the run ran (AC-41)."""


@dataclass(frozen=True)
class LiveRequest:
    """What `bt live start` asks for: a valid config, its mode and the warm-up start
    (`--from`), on the account of `MT5_LOGIN` and `MT5_SERVER`."""

    config: RunConfig
    params: StrategyParams
    strategy: type[Strategy]
    mode: Mode
    warmup_from: date
    login: int
    server: str
    name: str = ""  # the config file's name without `.json`
    requester: str = "admin"
    seed: int = 0
    signals: bool = False  # a live run sends signal events (B3-live-events D-2, AC-14)


@dataclass(frozen=True)
class LiveRunState:
    """A run as the live-run state holds it (D-2): `magic` is on each of its MT5 orders (AC-25),
    `started_utc` its start time, `link` its run viewer link or None."""

    run_id: str
    magic: int
    request: LiveRequest
    started_utc: datetime
    link: str | None = None


@dataclass(frozen=True)
class StopRequest:
    """A stop asked for the run; `keep_positions` leaves its MT5 positions open (D-7)."""

    keep_positions: bool = False


@dataclass(frozen=True)
class LiveEnd:
    """How the run ended, its error when `failed`, and the MT5 orders and positions it left."""

    status: Literal["stopped", "failed"]
    error: str | None = None
    left: list[Left] = field(default_factory=list)
    ended_utc: datetime | None = field(default=None, compare=False)  # as its record says


class LiveRunStore(Protocol):
    """The folder of a running run, which grows until it is sealed (D-1, AC-33)."""

    def create(self, run_id: str, record: dict) -> str: ...

    def update(
        self,
        run_id: str,
        *,
        record: dict,
        metrics: dict,
        trades: list[Trade],
        bars: Mapping[Timeframe, Sequence[Bar]],
        elements: list[ElementRow],
        orders: list[OrderEvent],
        signals: list[Signal],
        equity: Sequence[EquityPoint],
        log: Sequence[LogRow],
    ) -> None: ...

    def write_log(self, run_id: str, log: Sequence[LogRow]) -> None:
        """Replace the folder's `log.parquet` alone: a lost or back row reaches the viewer when
        it happens, though the run writes nothing else while MT5 is off (B3-live-view AC-13)."""
        ...

    def seal(self, run_id: str, record: dict, log: Sequence[LogRow] | None = None) -> None:
        """Write the final record, and the log's rows when `log` is given; no write after it."""
        ...

    def record(self, run_id: str) -> dict:
        """The run's record as its folder holds it now: a rename changes it (spec 6.8)."""
        ...


@dataclass(frozen=True)
class StoredLive:
    """What a running run's folder holds, read back for a resume: its record and the files a
    resumed run keeps writing (D-1, D-5)."""

    record: dict
    trades: list[Trade]
    bars: Mapping[Timeframe, Sequence[Bar]]
    elements: list[ElementRow]
    orders: list[OrderEvent]
    signals: list[Signal]
    metrics: dict = field(default_factory=dict)  # empty before the first update
    log: list[LogRow] = field(default_factory=list)


class ResumableRunStore(LiveRunStore, Protocol):
    """A `LiveRunStore` that reads a running run's folder back (D-5)."""

    def load(self, run_id: str) -> StoredLive: ...


class RunIndexWriter(Protocol):
    """The run index: a row replaces the run's row (D-1, AC-43)."""

    def add(self, row: IndexRow) -> None: ...

    def held(self) -> AbstractContextManager[object]:
        """Hold the index's write lock until the block ends, as a rename of a run does
        (run-origin-2026-12-13 D-3); the block's `add` is part of it (B3-live-events 6.8)."""
        ...


class EventSink(Protocol):
    """The event feed: stores one event in the envelope of `B4-api` AC-24 (AC-48)."""

    def add(self, event: dict) -> None: ...


@dataclass(frozen=True)
class Standing:
    """A strategy name's tier and its newest stored backtest, with its link, or None
    (B3-live-events AC-19, D-6)."""

    tier: str
    backtest_run_id: str | None
    backtest_link: str | None


class StrategyRuns(Protocol):
    """What the run index says of a strategy name, for the run's signal events (AC-19)."""

    def standing(self, type_: str, name: str) -> Standing: ...


def _quiet(entry: dict) -> None:
    pass


def _run_profile(
    login: int, server: str, catalog: Catalog, profiles: list[ProfileFile]
) -> BrokerProfile:
    """The account's stored profile, or the one for its server, without storing it."""
    found = _profile_file(login, server, catalog, profiles)
    if found is not None:
        return found.profile
    stored = catalog.account_profile(login, server)
    if stored is not None:
        raise LiveRefused(f"broker profile {stored} of account {login} on {server} not found")
    raise LiveRefused(f"no broker profile for server {server}")


def _profile_file(
    login: int, server: str, catalog: Catalog | None, profiles: Sequence[ProfileFile]
) -> ProfileFile | None:
    """The file of the profile `_run_profile` resolves, or None where it refuses."""
    stored = None if catalog is None else catalog.account_profile(login, server)
    for p in profiles:
        if (stored is not None and p.profile.id == stored) or (
            stored is None and p.profile.mt5_server == server
        ):
            return p
    return None


def check_start(
    request: LiveRequest,
    terminal: OrderTerminal,
    catalog: Catalog,
    profiles: list[ProfileFile],
) -> None:
    """Raise LiveRefused unless the run may start: the terminal on the target's account (AC-4),
    for a live run a demo (AC-3) hedging (AC-5) account, and a broker name for each instrument
    (AC-6). A signal run starts whatever the trade and margin modes (AC-7). Reads only."""
    account = terminal.account()
    login, server = account["login"], account["server"]
    if (login, server) != (request.login, request.server):
        raise LiveRefused(
            f"the terminal is logged in to {login} on {server}, "
            f"not {request.login} on {request.server}"
        )
    if request.mode == "live":
        if account["trade_mode"] != DEMO:
            mode = mode_name(TRADE_MODES, account["trade_mode"])
            raise LiveRefused(
                f"account {login} on {server} is not a demo account ({mode}); "
                "live runs place orders only on a demo account"
            )
        if account["margin_mode"] != HEDGING:
            mode = mode_name(MARGIN_MODES, account["margin_mode"])
            raise LiveRefused(
                f"account {login} on {server} is a {mode} account; runs need a hedging account"
            )
    profile = _run_profile(login, server, catalog, profiles)
    for symbol in request.config.instruments:
        if symbol not in profile.symbols:
            raise LiveRefused(f"{symbol} has no broker name in broker profile {profile.id}")


def run_live(
    state: LiveRunState,
    *,
    profiles: list[ProfileFile],
    catalog: Catalog,
    cache: PriceCache,
    terminal_for: Callable[[BrokerProfile], Terminal],
    orders: OrderTerminal,
    runs: LiveRunStore,
    index: RunIndexWriter,
    events: EventSink,
    strategies: StrategyRuns,
    definitions: Mapping[str, DatasetDefinition],
    datasets: DatasetStore,
    make_rng: Callable[[int], Rng],
    app_version: str,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    stop_requested: Callable[[], StopRequest | None],
    log: Callable[[dict], None] = _quiet,
    poll_seconds: float = POLL_SECONDS,
    retry_on: tuple[type[Exception], ...] = (Exception,),
) -> LiveEnd:
    """Run `state` until a stop or a failure and return how it ended. Raises LiveRefused (AC-3–
    AC-6), RunError or ShortHistory before anything is stored. Once it runs, an error of
    `retry_on` from the terminal keeps it `running` and is retried each poll (AC-38); the wiring
    passes the bridge client's error type."""
    check_start(state.request, orders, catalog, profiles)
    run = _LiveRun(
        state,
        profiles=profiles,
        catalog=catalog,
        cache=cache,
        terminal_for=terminal_for,
        orders=orders,
        runs=runs,
        index=index,
        events=events,
        strategies=strategies,
        definitions=definitions,
        datasets=datasets,
        make_rng=make_rng,
        app_version=app_version,
        now=now,
        sleep=sleep,
        log=log,
        poll_seconds=poll_seconds,
        retry_on=retry_on,
    )
    try:
        run.warm_up()
    except StrategyFailed as e:
        return run.end("failed", str(e))
    except NotDemo as e:  # a step of the history after the start (AC-41)
        return run.end("failed", str(e), close_out=False)
    return _drive(run, stop_requested, sleep, poll_seconds)


def resume_live(
    state: LiveRunState,
    *,
    profiles: list[ProfileFile],
    catalog: Catalog,
    cache: PriceCache,
    terminal_for: Callable[[BrokerProfile], Terminal],
    orders: OrderTerminal,
    runs: ResumableRunStore,
    index: RunIndexWriter,
    events: EventSink,
    strategies: StrategyRuns,
    definitions: Mapping[str, DatasetDefinition],
    datasets: DatasetStore,
    make_rng: Callable[[int], Rng],
    app_version: str,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    stop_requested: Callable[[], StopRequest | None],
    log: Callable[[dict], None] = _quiet,
    poll_seconds: float = POLL_SECONDS,
    retry_on: tuple[type[Exception], ...] = (Exception,),
) -> LiveEnd:
    """Go on with the `running` run `state` after its process ended (D-5, D-11), until a stop
    or a failure, as `run_live` does. The strategy gets every step from the warm-up start; the
    steps that closed while the run was down get no order (AC-36). A stop asked for meanwhile is
    carried out before any step acts (AC-54); a strategy type whose version changed ends the run
    `failed` after closing out (AC-39). Errors while reading the run's history propagate, the
    run still `running`, so the caller can resume it again. A run whose folder ended already
    (its process ended before its row did) is not resumed: its end is returned as stored
    (AC-33)."""
    stored = runs.load(state.run_id)
    ended = stored_end(stored.record)
    if ended is not None:
        return ended
    run = _LiveRun(
        state,
        profiles=profiles,
        catalog=catalog,
        cache=cache,
        terminal_for=terminal_for,
        orders=orders,
        runs=runs,
        index=index,
        events=events,
        strategies=strategies,
        definitions=definitions,
        datasets=datasets,
        make_rng=make_rng,
        app_version=app_version,
        now=now,
        sleep=sleep,
        log=log,
        poll_seconds=poll_seconds,
        retry_on=retry_on,
        stored=stored,
    )
    strategy = state.request.strategy
    started = run.record["strategy"]["version"]
    if started != strategy.version:  # D-9
        run.unreplayed()
        return run.end(
            "failed",
            f"strategy type {strategy.type_id} is now version {strategy.version}, but the run "
            f"started on version {started}; a run does not resume on another version",
        )
    try:
        run.replay()
        stop = stop_requested()
        if stop is not None:  # AC-54
            return run.end("stopped", keep_positions=stop.keep_positions)
        run.catch_up()
    except StrategyFailed as e:
        return run.end("failed", str(e))
    return _drive(run, stop_requested, sleep, poll_seconds)


def stored_end(record: dict) -> LiveEnd | None:
    """How a run ended as its record says, or None while it is `running` (AC-33)."""
    status = record.get("status")
    if status not in ("stopped", "failed"):
        return None
    live = record.get("live") or {}
    ended = live.get("ended_utc")
    return LiveEnd(
        status,
        live.get("error"),
        ended_utc=None if ended is None else datetime.fromisoformat(ended),
    )


def fail_stored(
    stored: StoredLive,
    run_id: str,
    error: str,
    *,
    runs: LiveRunStore,
    index: RunIndexWriter,
    now: datetime,
) -> LiveEnd:
    """End `failed` with `error` the `running` run whose folder holds `stored` and that cannot
    resume (its config, profile or history is gone): its record says so, the folder is sealed and
    its index row follows, so the run's row, folder and index agree (D-1, AC-33). Nothing is sent
    to MT5. A folder that ended already is left as it is and its end returned."""
    ended = stored_end(stored.record)
    if ended is not None:
        return ended
    measured = stored.metrics or {"trades": 0, "net_usd": 0.0}
    with index.held():  # a rename since `stored` was read holds (spec 6.8)
        record = runs.record(run_id)
        record["status"] = "failed"
        live = record.setdefault("live", {})
        live.update(ended_utc=iso_utc(now), ended="error", error=error, position=None)
        if "open_positions" in live:  # a hedging run's (B1-independent-positions D-10)
            live["open_positions"] = None
        record.pop("record_sha256", None)
        record["record_sha256"] = record_sha256(record)
        runs.seal(run_id, record, [*stored.log, failed_row(now, error)])  # AC-9
        index.add(index_row(run_id, record, measured))
    return LiveEnd("failed", error, ended_utc=now)


@dataclass(frozen=True)
class RefusedStart:
    """A run refused before its folder was written, as its row in the live-run state holds it:
    `config` as the start sent it, which may no longer be valid (live-start AC-6)."""

    run_id: str
    mode: str
    config: dict
    name: str
    requester: str
    seed: int
    login: int
    server: str
    warmup_from: str
    started_utc: datetime
    magic: int
    signals: bool = False


def fail_unstarted(
    run: RefusedStart,
    error: str,
    *,
    types: Mapping[str, type[Strategy]],
    profiles: Sequence[ProfileFile],
    catalog: Catalog | None,
    runs: LiveRunStore,
    index: RunIndexWriter,
    app_version: str,
    now: datetime,
) -> LiveEnd:
    """End `failed` with `error` a run refused before its folder was written: it gets a sealed
    folder with no bars, the metrics of no trade and its log's failed row, then its index row,
    so it is listed and its page opens (live-start AC-6, D-2; B3-live-runner D-1, AC-33). The
    record holds what resolves from the row, the strategy types and the broker profiles; the
    broker profile and the instrument's values are null when they did not resolve (plan 1.8 (a)).
    Nothing is sent to MT5."""
    record, measured = _refused_record(run, error, types, profiles, catalog, app_version, now)
    runs.create(run.run_id, record)
    runs.update(
        run.run_id, record=record, metrics=measured, trades=[], bars={}, elements=[], orders=[],
        signals=[], equity=[], log=[failed_row(now, error)],
    )  # fmt: skip
    runs.seal(run.run_id, record)
    index.add(index_row(run.run_id, record, measured))
    return LiveEnd("failed", error, ended_utc=now)


def _refused_record(
    run: RefusedStart,
    error: str,
    types: Mapping[str, type[Strategy]],
    profiles: Sequence[ProfileFile],
    catalog: Catalog | None,
    app_version: str,
    now: datetime,
) -> tuple[dict, dict]:
    """The record and metrics of `fail_unstarted`. An invalid config is stored as sent; its
    symbol, timeframes and type are read from it where they can be."""
    config: dict = run.config
    type_id = config.get("type") if isinstance(config.get("type"), str) else ""
    strategy = types.get(str(type_id))
    balance = Account().balance
    declared: list = []
    try:
        parsed = parse_config(config, types, live=run.mode == "live")
    except (ConfigError, UnknownType):
        instruments = config.get("instruments")
        symbol = instruments[0] if isinstance(instruments, list) and instruments else ""
        tfs = lowest_first(_timeframes(config.get("timeframes")) or [M1])
    else:
        strategy, valid = parsed.strategy, parsed.config
        config = config_dict(valid, live=run.mode == "live")
        symbol, tfs = valid.symbol, lowest_first(valid.timeframes)
        balance = valid.account_settings().balance
        try:
            declared = _declared(strategy, parsed.params)
        except StrategyFailed:
            declared = []
    found = _profile_file(run.login, run.server, catalog, profiles)
    started = run.started_utc

    def day(t: datetime) -> date:
        return found.profile.server_time.to_server(t).date() if found else t.date()

    empty = _bars_info([])
    record: dict = {
        "run_id": run.run_id,
        "created_utc": iso_utc(now),
        "strategy": {
            "type": type_id,
            "version": strategy.version if strategy is not None else "unknown",
            "name": run.name,
        },
        "requester": run.requester,
        "engine_version": ENGINE_VERSION,
        "app_version": app_version,
        "account": {"login": run.login, "server": run.server},
        "broker_profile": found and {"id": found.profile.id, "sha256": found.sha256},
        "instrument": {
            "symbol": str(symbol),
            "digits": None,
            "contract_size": None,
            "currency_profit": None,
        },
        "timeframe": str(tfs[0]),
        "period": {
            "from": day(started).isoformat(),
            "to": day(started).isoformat(),
            "start_utc": iso_utc(started),
            "end_utc": iso_utc(started),
        },
        "config": config,
        "config_sha256": sha256_json(config),
        "seed": run.seed,
        "bars": empty,
        "timeframes": [empty | {"timeframe": str(t)} for t in tfs],
        "chart_elements": [{"name": e.name, "kind": e.kind} for e in declared],
        "mode": run.mode,
        "status": "failed",
        "live": {
            "warmup_from": run.warmup_from,
            "started_utc": iso_utc(started),
            "ended_utc": iso_utc(now),
            "ended": "error",
            "error": error,
            "magic": run.magic if run.mode == "live" else None,
            "signals": run.mode == "signal" or run.signals,
            "position": None,
        },
    }
    if run.mode == "signal":
        record["fill_model"] = dict(FILL_MODEL)
    record["record_sha256"] = record_sha256(record)
    return record, metrics([], balance, 1.0, day).as_dict()


def _timeframes(value: object) -> list[Timeframe]:
    """The valid timeframes of an invalid config's `timeframes`."""
    found = []
    for item in value if isinstance(value, list) else []:
        try:
            found.append(Timeframe(item))
        except ValueError:
            continue
    return found


def _drive(
    run: _LiveRun,
    stop_requested: Callable[[], StopRequest | None],
    sleep: Callable[[float], None],
    poll_seconds: float,
) -> LiveEnd:
    """Poll until a stop or a failure."""
    while True:
        stop = stop_requested()
        if stop is not None:
            return run.end("stopped", keep_positions=stop.keep_positions)
        try:
            run.poll()
        except StrategyFailed as e:  # AC-40
            return run.end("failed", str(e))
        except NotDemo as e:  # AC-41
            return run.end("failed", str(e), close_out=False)
        sleep(poll_seconds)


class _LiveRun:
    """One run between its start and its end."""

    def __init__(
        self,
        state: LiveRunState,
        *,
        profiles: list[ProfileFile],
        catalog: Catalog,
        cache: PriceCache,
        terminal_for: Callable[[BrokerProfile], Terminal],
        orders: OrderTerminal,
        runs: LiveRunStore,
        index: RunIndexWriter,
        events: EventSink,
        strategies: StrategyRuns,
        definitions: Mapping[str, DatasetDefinition],
        datasets: DatasetStore,
        make_rng: Callable[[int], Rng],
        app_version: str,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
        log: Callable[[dict], None],
        poll_seconds: float,
        retry_on: tuple[type[Exception], ...],
        stored: StoredLive | None = None,
    ) -> None:
        self.state, self.runs, self.index, self.events = state, runs, index, events
        self.strategies = strategies
        self.orders, self.now, self.sleep, self.log = orders, now, sleep, log
        # What `_publish` took for the event feed, stored by `_send` once the folder is written:
        # ("order", OrderEvent), ("signal", (number, Signal)) or ("rejected", OrderEvent).
        self.outbox: list[tuple[str, object]] = []
        self.poll_seconds, self.retry_on = poll_seconds, retry_on
        self.down = False  # the terminal did not answer at the last try (AC-38)
        self.down_error = ""  # its error at the last try that failed
        self.synced = False  # the live broker has read MT5 since this process began
        # The run's own log rows: those its folder held, then this process's (B3-live-events
        # AC-5–AC-11); `_write` adds the rows `run_log` makes, with no row twice.
        self.journal: list[LogRow] = []
        self.made: list[LogRow] = []  # the `run_log` rows of the last folder write
        self.lost_at: datetime | None = None  # the first failed read of an outage (D-5)
        self.lost_error = ""  # and its error
        self.outage = False  # the outage got its row
        self.requoted = 0  # live broker requotes logged
        self.new_orders: list[OrderEvent] = []  # the live broker's events, as stored
        self.taken = 0  # live broker events taken into `new_orders`
        self.rejoin: _Rejoin | None = None
        request = state.request
        self.mode, self.app_version = request.mode, app_version
        self.warnings: list[str] = []
        at = now()
        rule = _run_profile(request.login, request.server, catalog, profiles).server_time
        self.p = p = prepare(
            self._run_request(rule.to_server(at).date()),
            profiles=profiles,
            catalog=catalog,
            terminal_for=terminal_for,
            now=at,
            progress=self._progress,
            definitions=definitions,
            datasets=datasets,
        )
        config, profile = request.config, p.profile
        self.symbol, self.rule = config.symbol, profile.server_time
        self.tfs = lowest_first(config.timeframes)
        months: list[dict] = []
        history: list[Bar] = []
        for entry, inside in month_bars(p, cache, at, self._progress):
            months.append(entry)
            history.extend(inside)
        self.history, self.at = history, at
        first = history[0].time_utc + config.lowest.bar if history else at
        instrument = p.instrument(first)
        self.instrument = instrument
        self.balance = config.account_settings().balance
        # B1-independent-positions: positions of their own, on MT5 too (D-8)
        self.hedging = config.account_settings().mode == "hedging"
        declared = _declared(request.strategy, request.params)
        sizing, costs = config.sizing(), config.cost_settings()
        specs = p.specs.data
        broker: OrderBroker
        if self.mode == "live":
            self.live: LiveBroker | None = LiveBroker(
                orders,
                instrument,
                state.magic,
                state.run_id,
                config.account_settings(),
                volume=sizing.volume or 1.0,
                now=now,
                sleep=sleep,
            )
            broker = self.live
        else:
            self.live = None
            broker = Broker(
                instrument,
                sizing.volume or 1.0,
                costs,
                terms_at=lambda t: terms(specs.row((self.symbol,), t)),
                rule=self.rule,
                account=config.account_settings(),
            )
        self.engine = Engine(
            request.strategy(request.params),
            instrument,
            sizing,
            costs,
            request.seed,
            make_rng,
            {r.info.name: r.data for r in p.listed},
            declared,
            broker=broker,
            rule=self.rule,
            daily_close=profile.daily_close,
            rules_at=lambda t: specs_volume_rules(specs.row((self.symbol,), t)),
            timeframes=self.tfs,
        )
        self.steps = LiveSteps(self.tfs, self.rule)
        self.by_tf: dict[Timeframe, list[Bar]] = {t: [] for t in self.tfs}
        self.m1: list[Bar] = []  # final M1 bars not yet given to the broker
        self.last_m1: datetime | None = None  # open time of the newest final M1 bar
        self.fed: datetime | None = None  # open time of the newest M1 bar given to the broker
        self.probed: datetime | None = None  # open time of the forming bar last probed
        self.last_step: datetime | None = None
        self.logged = 0  # events of `new_orders` already logged
        # What the folder holds that this process does not make again: all of it for a resumed
        # live run, which replays with no order (D-5); a resumed signal run makes it again.
        self.kept = StoredLive({}, [], {}, [], [], [])
        # The first and last step that traded before the stop: those that closed stored bars.
        self.traded: tuple[datetime, datetime] | None = None
        self.missed: list[Step] = []  # a resume's steps after the last one stored
        self.unsaved = False  # the run has more than the folder holds, unwritten (AC-38)
        self.untraded_open = False  # the last stored step got no order: a range grows (D-11)
        # Order events, trades and signals `_publish` took: from what the folder held, so a
        # replay that makes them again gives nothing twice.
        self.published = (0, 0, 0)
        self.resumed_at: datetime | None = None  # a resume whose row is not in `journal` yet
        # The run sends signal events (D-2): a signal run always, a live run when asked (AC-16).
        self.sends = self.mode == "signal" or request.signals
        if stored is None:
            self.record = self._new_record(declared, months)
            runs.create(state.run_id, self.record)
            self._index()
            self._event("started", None)
            log(self._entry("live_run_started"))
            self.journal.append(run_row(at, "started"))
            return
        self.record = copy.deepcopy(stored.record)
        self.sends = bool(self.record["live"].get("signals", self.sends))  # kept (AC-16)
        self.kept = stored
        self.journal = list(stored.log)
        self.published = (len(stored.orders), len(stored.trades), len(stored.signals))
        self.resumed_at = at
        for t in self.tfs:
            self.by_tf[t] = list(stored.bars.get(t, []))
        lowest, bar = self.by_tf[self.tfs[0]], self.tfs[0].bar
        if lowest:
            self.traded = (lowest[0].time_utc + bar, lowest[-1].time_utc + bar)
        if self.live is not None:
            cut = max(
                [state.started_utc]
                + [e.time for e in stored.orders]
                + [t.exit_time for t in stored.trades]
                + ([self.traded[1]] if self.traded else [])
            )
            hedging = self.hedging
            self.rejoin = _Rejoin(
                stored.orders, cut, _open_entry(stored, hedging), renumbered=hedging
            )
            live = self.record["live"]
            strays = {int(t): usd for t, usd in live.get("strays", [])}
            open_strays = [int(t) for t in live.get("open_strays", [])]
            tickets = {int(t): (int(i), tag) for t, i, tag in live.get("tickets", [])}
            self.live.resume_from(
                stored.trades, stored.orders, cut, strays, open_strays, tickets=tickets
            )
        self._event("restarted", None)
        log(self._entry("live_run_resumed"))

    def _run_request(self, today: date) -> RunRequest:
        """The backtest request of the warm-up: from `--from` to the start's broker day; a
        `--from` before the history reads what there is (6.2)."""
        r = self.state.request
        return RunRequest(
            r.config,
            r.params,
            r.strategy,
            r.warmup_from,
            max(r.warmup_from, today),
            r.seed,
            r.login,
            r.server,
            accept_short_history=True,
            name=r.name,
            requester=r.requester,
        )

    def _progress(self, line: str) -> None:
        if line.startswith(WARNING):  # kept for the run log
            self.warnings.append(line)

    # The record (AC-46).

    def _new_record(self, declared: list, months: list[dict]) -> dict:
        state, p = self.state, self.p
        record = _record(
            p.request,
            state.run_id,
            self.at,
            self.app_version,
            state.request.strategy,
            p.found,
            self.instrument,
            (state.started_utc, state.started_utc),
            [],
        )
        record["mode"] = self.mode
        if self.mode == "live":  # it pays MT5's costs, not the config's (B3-live-launcher D-8)
            record["config"] = config_dict(state.request.config, live=True)
            record["config_sha256"] = sha256_json(record["config"])
        record["status"] = "running"
        record["live"] = {
            "warmup_from": state.request.warmup_from.isoformat(),
            "started_utc": iso_utc(state.started_utc),
            "ended_utc": None,
            "ended": None,
            "error": None,
            "magic": state.magic if self.mode == "live" else None,
            "signals": self.sends,
        }
        record["chart_elements"] = [{"name": e.name, "kind": e.kind} for e in declared]
        if self.mode == "signal":  # a live run's fills are MT5's
            record["fill_model"] = dict(FILL_MODEL)
        record["data_snapshot"] = {"id": sha256_json(months), "months": months}
        self._stamp(record)
        return record

    def _stamp(self, record: dict) -> None:
        """The record's period, bars and datasets as stored now: they begin at the start (D-5)."""
        started = self.state.started_utc
        lowest = self.by_tf[self.tfs[0]]
        last = lowest[-1] if lowest else None
        end = last.time_utc + self.tfs[0].bar if last is not None else started
        record["period"] = {
            "from": self._day(started).isoformat(),
            "to": self._day(last.time_utc if last is not None else started).isoformat(),
            "start_utc": iso_utc(started),
            "end_utc": iso_utc(max(end, started)),
        }
        record["bars"] = _bars_info(lowest)
        record["timeframes"] = [_bars_info(self.by_tf[t]) | {"timeframe": str(t)} for t in self.tfs]
        used = self.p.used()
        record["datasets"] = [used[name].record() for name in sorted(used)]
        if "live" in record:
            record["live"]["position"] = self._position(record)
            if self.hedging:
                record["live"]["open_positions"] = self._open_positions(record)
        record.pop("record_sha256", None)
        record["record_sha256"] = record_sha256(record)

    def _position(self, record: dict) -> dict | None:
        """The open position as the run's account reads it at the record's period end, for the
        viewer's key stats (B3-live-view D-4); null while flat and once the run has ended."""
        if record["status"] != "running":
            return None
        broker = self.engine.broker
        position = broker.position
        if position is None:
            return None
        account = broker.account
        return {
            "side": position.side,
            "volume": position.volume,
            "price": position.avg_price,
            "floating_usd": account.equity - account.balance,
            "as_of": record["period"]["end_utc"],
        }

    def _open_positions(self, record: dict) -> dict | None:
        """A hedging run's open positions as its account reads them at the record's period end:
        how many and their floating P&L together; null while it holds none and once the run has
        ended (B1-independent-positions AC-53, D-10). Its `position` is null."""
        if record["status"] != "running":
            return None
        broker = self.engine.broker
        if not broker.positions:
            return None
        account = broker.account
        return {
            "count": len(broker.positions),
            "floating_usd": account.equity - account.balance,
            "as_of": record["period"]["end_utc"],
        }

    def _day(self, t: datetime) -> date:
        return self.rule.to_server(t).date()

    # Steps.

    def warm_up(self) -> None:
        """Every step of the history up to the start, with no order kept and nothing stored (D-5,
        AC-10); a step of the history after the start acts as a poll's step does (live-start
        AC-15, plan 1.8 (e))."""
        self.engine.setup()
        due = self._warm(self._due(self.history, self.at))
        del self.history
        if due:
            self._act(due, self.at)
        else:
            self._feed_rest()

    def _warm(self, due: list[Step]) -> list[Step]:
        """Run the steps at or before the start with no order and store nothing of them, wherever
        the warm-up history ended (live-start AC-15); return the steps after it."""
        started, k = self.state.started_utc, 0
        while k < len(due) and due[k].time <= started:
            self.engine.step(due[k], self._m1_before(due[k].time), trade=False)
            k += 1
        return due[k:]

    def replay(self) -> None:
        """A resume's first part: every step up to the last one stored, a signal run trading
        those that traded before (D-5, D-11), a live run none. A step that got no order when it
        ran, through an outage or an earlier resume, gets none again (`_untraded`)."""
        self.engine.setup()
        due = self._due(self.history, self.at)
        del self.history
        if self.mode == "signal":
            self.kept = StoredLive(self.kept.record, [], self.kept.bars, [], [], [])
        untraded = [
            (datetime.fromisoformat(a), datetime.fromisoformat(b))
            for a, b in self.record["live"].get("untraded", [])
        ]
        k = 0
        try:
            while self.traded is not None and k < len(due) and due[k].time <= self.traded[1]:
                step = due[k]
                skipped = any(a <= step.time <= b for a, b in untraded)
                trade = self.mode == "signal" and step.time >= self.traded[0] and not skipped
                self.engine.step(step, self._m1_before(step.time), trade=trade)
                self.untraded_open = skipped
                k += 1
        finally:  # a strategy error here still leaves the resume's row its steps (AC-8)
            self.missed = due[k:]
        fed = self.record["live"].get("fed_utc")
        if self.mode == "signal" and fed is not None:  # the fills stored after the last step
            self._feed_rest(datetime.fromisoformat(fed))

    def unreplayed(self) -> None:
        """A resume that ends before its replay: the steps it would have taken, none acting, so
        the resume's row names those that closed while it was down (B3-live-events AC-8)."""
        self.missed = self._due(self.history, self.at)
        del self.history

    def catch_up(self) -> None:
        """A resume's second part: the steps that closed while the run was down, with no order
        (AC-36); a signal run's broker fills on their bars (AC-52), a live run reads what MT5
        did (AC-37). Then the folder is written."""
        after = self._after()
        self._resumed()
        for step in self.missed:
            self.engine.step(step, self._m1_before(step.time), trade=False)
            if step.time > after:
                self._untraded(step.time, traded=False)
                for c in step.closed:
                    self.by_tf[c.tf].append(c.bar)
        self._feed_rest()
        if self.live is not None:
            self._try_sync(self.now())
        self._save(True)

    def poll(self) -> None:
        """Read the newest M1 bars and act on the steps they close; a live run checks the
        account first (AC-41) and sends the step's orders before the poll ends (AC-12). When the
        terminal does not answer, the run sends nothing, and the steps that closed meanwhile get
        no order once it answers again (AC-38)."""
        t = self.now()
        since = self.last_m1 if self.last_m1 is not None else t - timedelta(days=1)
        try:
            bars = self.p.terminal().bars(self.symbol, M1, since, t)
        except self.retry_on as e:
            self._lost(e)
            return
        self._act(self._warm(self._due(bars, t)), t)

    def _act(self, due: list[Step], t: datetime) -> None:
        """Take steps after the start: a live run checks the account when there is one, sends
        their orders and reads MT5; their bars are stored."""
        events, trades = len(self.engine.broker.events), len(self.engine.broker.trades)
        strays = self._strays()
        trade = not self.down
        if due and trade and self.live is not None:
            trade = self._check_demo()
        for step in due:
            self.engine.step(step, self._m1_before(step.time), trade=trade)
            self._untraded(step.time, traded=trade)
            for c in step.closed:
                self.by_tf[c.tf].append(c.bar)
        self._feed_rest()
        if self.live is not None:
            self._try_sync(t)
        else:
            self._back()
        broker = self.engine.broker
        self._save(
            bool(due)
            or len(broker.events) != events
            or len(broker.trades) != trades
            or self._strays() != strays
        )

    def _strays(self) -> tuple[int, list[int]]:
        return (0, []) if self.live is None else (len(self.live.strays), self.live.open_strays)

    def _untraded(self, t: datetime, *, traded: bool) -> None:
        """Note in the record a stored step that got no order, as ranges of step times, so a
        later resume replays it with none (D-11)."""
        if traded:
            self.untraded_open = False
            return
        ranges = self.record["live"].setdefault("untraded", [])
        if self.untraded_open and ranges:
            ranges[-1][1] = iso_utc(t)
        else:
            ranges.append([iso_utc(t), iso_utc(t)])
        self.untraded_open = True

    def _save(self, changed: bool) -> None:
        """Write the folder when the run changed. A live run whose MT5 read failed waits for the
        next read that answers: the folder never holds bars past the last read of MT5, so a
        resume reads back from there what MT5 did meanwhile (AC-37, AC-38)."""
        if not (changed or self.unsaved):
            return
        if self.live is not None and self.down:
            if changed:
                self._publish()
                if self.outbox:
                    self._named()
                self._send()  # the events don't wait for the write (AC-20)
            self.unsaved = True
            return
        self._write()

    def _check_demo(self) -> bool:
        """True when the account answers and is a demo account (AC-41)."""
        try:
            account = self.orders.account()
        except self.retry_on as e:
            self._lost(e)
            return False
        if account["trade_mode"] != DEMO:
            raise NotDemo(
                f"account {account['login']} on {account['server']} is not a demo account; "
                "no further order sent"
            )
        return True

    # The terminal's answers (AC-37, AC-38).

    def _try_sync(self, t: datetime) -> None:
        try:
            self._sync(t)
        except self.retry_on as e:
            self._lost(e)
        else:
            self._back()

    def _sync(self, t: datetime) -> None:
        """Send the queued orders and read MT5. A resumed run first reads from the entries of
        its open positions, those on MT5 and the one its folder holds, which MT5 may have
        closed meanwhile, so it adopts them and records what MT5 did while it was down."""
        live, rejoin = self.live, self.rejoin
        assert live is not None
        if rejoin is not None and not rejoin.joined and live.deals_from is None:
            magic = self.state.magic
            opened = [
                p["time_utc"]
                for p in self.orders.positions()
                if p["magic"] == magic and p["time_utc"] is not None
            ]
            if rejoin.opened is not None:
                opened.append(rejoin.opened)
            live.deals_from = min([rejoin.cut, *opened]) - _LOOKBACK
        live.sync(t)
        self.synced = True
        if rejoin is not None and not rejoin.joined:
            self._take()
            self.new_orders.extend(rejoin.vanished(t))
            rejoin.joined = True
            if self.hedging:
                live.rename(rejoin.renamed)

    def _lost(self, error: Exception) -> None:
        """A read or write that got no answer. Once none answered for `OUTAGE`, the outage gets
        one row at its first failed read, with that read's error (B3-live-events AC-10, AC-12)."""
        self.down_error = str(error)
        t = self.now()
        if not self.down:
            self.down = True
            self.lost_at, self.lost_error = t, str(error)
            self.log(self._entry("live_run_unavailable", error=str(error)))
        assert self.lost_at is not None
        if not self.outage and t - self.lost_at >= OUTAGE:
            self.outage = True
            row = lost_row(self.lost_at, self.lost_error)
            self.journal.append(row)
            self.log(self._entry("live_run_outage", error=self.lost_error))
            self._write_log()
            self._named()
            self._problem("terminal_lost", None, row.message)  # AC-26, not after a write

    def _back(self) -> None:
        """The terminal answers: an outage that got its row gets one with its length (AC-11)."""
        if self.down:
            self.down = False
            self.log(self._entry("live_run_available"))
            if self.outage:
                self.outage = False
                t = self.now()
                assert self.lost_at is not None
                row = back_row(t, (t - self.lost_at) // timedelta(minutes=1))
                self.journal.append(row)
                self._write_log()
                self._named()
                self._problem("terminal_back", None, row.message)  # AC-26

    def _write_log(self) -> None:
        """Store the log with the journal's new row at once, bars and the rest untouched."""
        self.runs.write_log(self.state.run_id, self._log_rows(self.made))

    def _after(self) -> datetime:
        """The time after which a resume's steps were not stored: they get no order (AC-36)."""
        return self.traded[1] if self.traded is not None else self.state.started_utc

    def _resumed(self) -> None:
        """The resume's row, once: at its time, naming the first and last step of the catch-up,
        which get no order, or none (B3-live-events AC-8)."""
        if self.resumed_at is None:
            return
        after = self._after()
        untraded = [s.time for s in self.missed if s.time > after]
        span = (untraded[0], untraded[-1]) if untraded else None
        self.journal.append(run_row(self.resumed_at, "resumed", span))
        self.resumed_at = None

    def _take(self) -> None:
        """Move the live broker's new events into `new_orders`, as a resumed run stores them."""
        assert self.live is not None
        events = self.live.events
        if self.rejoin is not None:
            self.new_orders.extend(self.rejoin.take(events))
        else:
            self.new_orders.extend(events[self.taken :])
            self.taken = len(events)

    def _due(self, bars: list[Bar], t: datetime) -> list[Step]:
        """The steps the bars close that the run has not taken, oldest first. Every bar but the
        newest is final; the newest is final once its minute has passed at `t`."""
        new = sorted(
            (b for b in bars if self.last_m1 is None or b.time_utc > self.last_m1),
            key=lambda b: b.time_utc,
        )
        forming = None
        if new and new[-1].time_utc + M1.bar > t:
            forming = new.pop()
        steps = self.steps.add(new) if new else []
        if new:
            self.m1.extend(new)
            self.last_m1 = new[-1].time_utc
        if forming is not None and (self.probed is None or forming.time_utc > self.probed):
            self.probed = forming.time_utc
            probe = copy.deepcopy(self.steps, {id(self.rule): self.rule})
            steps += probe.add([forming])
        due = []
        for step in steps:
            if self.last_step is None or step.time > self.last_step:
                due.append(step)
                self.last_step = step.time
        return due

    def _m1_before(self, t: datetime) -> list[Bar]:
        """The final M1 bars not yet given to the broker that close by `t`."""
        k = 0
        while k < len(self.m1) and self.m1[k].time_utc < t:
            k += 1
        taken, self.m1 = self.m1[:k], self.m1[k:]
        if taken:
            self.fed = taken[-1].time_utc
        return taken

    def _feed_rest(self, until: datetime | None = None) -> None:
        """Give the broker the final M1 bars no step has taken yet, or those opening by `until`,
        so a signal run fills on them at once; every later step closes after them."""
        broker = self.engine.broker
        k = 0
        while k < len(self.m1) and (until is None or self.m1[k].time_utc <= until):
            b = self.m1[k]
            broker.on_bar(b.time_utc, b.open, b.high, b.low, b.close, b.spread)
            self.fed = b.time_utc
            k += 1
        self.m1 = self.m1[k:]

    # Writing.

    def _metrics(self, trades: list[Trade], orders: Sequence[OrderEvent] = ()) -> dict:
        """The run's metrics; a hedging run's also hold `max_open_positions` and
        `peak_open_risk_usd` of its trades and order events, through its last M1 bar
        (B1-independent-positions AC-26–AC-28, D-6, plan 1.5)."""
        measured = metrics(trades, self.balance, self.instrument.point, self._day).as_dict()
        if not self.hedging:
            return measured
        last = self.last_m1 or self.state.started_utc
        most, peak = position_metrics(trades, list(orders), last, self.instrument.contract_size)
        return measured | {"max_open_positions": most, "peak_open_risk_usd": peak}

    def _write(self, *, seal: bool = False) -> None:
        """Write the folder and the index row, and seal the folder with `seal` (AC-33). The
        record takes the name its folder holds, under the index's write lock with the writes, so
        a rename of the run (Save as config…) holds (spec 6.8); the events go after it."""
        self.unsaved = False
        result, kept = self.engine.result(), self.kept
        self._publish(result.signals)
        orders, trades = result.orders, result.trades
        if self.live is not None:
            orders = sorted(self.new_orders, key=lambda e: e.time)
            if self.rejoin is not None:  # trades closed before the stop are stored already
                trades = [t for t in trades if t.exit_time > self.rejoin.cut]
        trades = kept.trades + trades
        with self.index.held():
            self._renamed(self.runs.record(self.state.run_id))
            self._write_held(result, orders, trades)
            if seal:
                self.runs.seal(self.state.run_id, self.record)
        self._send()

    def _named(self) -> None:
        """Take a rename of the run made since its last write, for events stored before the next
        one (spec 6.8): its record is read under the index's write lock, as `_write` reads it, and
        the events are stored after the lock is released."""
        with self.index.held():
            self._renamed(self.runs.record(self.state.run_id))

    def _renamed(self, stored: dict) -> None:
        """Take what a rename of the run changed in its stored record (`renamed_record`): its
        name, its config's period and their hash (run-origin-2026-12-13 D-3)."""
        self.record["strategy"]["name"] = stored["strategy"]["name"]
        self.record["config"] = stored["config"]
        self.record["config_sha256"] = stored["config_sha256"]

    def _write_held(
        self, result: EngineResult, orders: list[OrderEvent], trades: list[Trade]
    ) -> None:
        kept, started = self.kept, self.state.started_utc
        if self.fed is not None:  # what a resume feeds before it acts (D-11)
            self.record["live"]["fed_utc"] = iso_utc(self.fed)
        if self.live is not None and self.live.strays:  # their P&L, for a resume (AC-22)
            self.record["live"]["strays"] = sorted([t, u] for t, u in self.live.strays.items())
            self.record["live"]["open_strays"] = self.live.open_strays  # never adopted (AC-19)
        if self.live is not None and self.hedging:  # B1-independent-positions AC-41, 1.6
            self.record["live"]["tickets"] = self.live.tickets
        self._stamp(self.record)
        measured = self._metrics(trades, kept.orders + orders)
        log = run_log(
            self.warnings,
            None,
            trades,
            self.symbol,
            started,
            lambda d: self.rule.to_utc(datetime.combine(d, time())),
        )
        self.runs.update(
            self.state.run_id,
            record=self.record,
            metrics=measured,
            trades=trades,
            bars=self.by_tf,
            elements=kept.elements + result.elements,
            orders=kept.orders + orders,
            signals=kept.signals + result.signals,
            equity=equity_curve(trades, started, self.balance),
            log=self._log_rows(log),
        )
        self.made = log
        self._index(measured)

    def _log_rows(self, made: list[LogRow]) -> list[LogRow]:
        """The folder's log: `journal`, and the rows of `run_log` it does not hold yet, which a
        resume makes again; by time, then in the order they were made (B2-run-panels AC-9)."""
        held = set(self.journal)
        rows = [r for r in made if r not in held] + self.journal
        return sorted(rows, key=lambda r: r.time_utc)

    def _recorded(
        self, signals: list[Signal]
    ) -> tuple[list[OrderEvent], list[Trade], list[Signal]]:
        """The run's order events, trades and signals, `signals` those of the engine, as its
        folder stores them, each in the order they were recorded. A resumed signal run's replay
        makes the stored ones again."""
        kept, broker = self.kept, self.engine.broker
        if self.live is not None:
            self._log_orders()  # takes the live broker's new events
            orders: list[OrderEvent] = self.new_orders
            trades = self.live.trades
            if self.rejoin is not None:  # trades closed before the stop are stored already
                trades = [t for t in trades if t.exit_time > self.rejoin.cut]
        else:
            orders, trades = broker.events, broker.trades
        return kept.orders + orders, kept.trades + trades, kept.signals + signals

    def _publish(self, signals: list[Signal] | None = None) -> None:
        """Take the order events, trades and signals recorded since the last call, and the live
        broker's requotes: each order event, trade and requote gets its log row
        (B3-live-events AC-5–AC-7); signals have their own tab and get none (3.8). `signals` are
        the engine's, when the caller has its result. The events go to `outbox`: a trade signal
        per order event and a strategy signal per signal of a run that sends them (AC-17, AC-18;
        the engine keeps no signal of a step with no order, AC-21), and a problem per MT5
        refusal of a live run's order (AC-25)."""
        if signals is None:
            signals = self.engine.result().signals
        orders, trades, signals = self._recorded(signals)
        done_orders, done_trades, done_signals = self.published
        queued: list[tuple[datetime, int, str, object]] = []
        for e in orders[done_orders:]:
            self.journal.append(order_row(e))
            if self.sends:
                queued.append((e.time, 1, "order", e))
            if self.live is not None and e.event == "rejected" and mt5_refusal(e.reason):
                queued.append((e.time, 2, "rejected", e))
        if self.sends:
            for number, s in enumerate(signals[done_signals:], done_signals + 1):
                queued.append((s.time, 0, "signal", (number, s)))
        # By time; a step's signal before the orders it placed, an order's problem after it.
        queued.sort(key=lambda q: (q[0], q[1]))
        self.outbox += [(kind, item) for _, _, kind, item in queued]
        for number, t in enumerate(trades[done_trades:], done_trades + 1):
            self.journal.append(trade_row(number, t))
        self.published = (len(orders), len(trades), len(signals))
        if self.live is not None:
            for r in self.live.requotes[self.requoted :]:
                self.journal.append(
                    requote_row(r.time, r.order_id, r.retcode, r.comment, r.attempt)
                )
                fields = {"retcode": r.retcode, "comment": r.comment, "attempt": r.attempt}
                self.log(self._entry("live_order_requoted", order_id=r.order_id, **fields))
            self.requoted = len(self.live.requotes)

    def _index(self, measured: dict | None = None) -> None:
        self.index.add(index_row(self.state.run_id, self.record, measured or self._metrics([])))

    def _event(self, status: str, error: str | None) -> None:
        strategy = self.record["strategy"]
        data = {
            "status": status,
            "mode": self.mode,
            "strategy": {"type": strategy["type"], "name": strategy["name"]},
            "link": self.state.link,
            "error": error,
        }
        self._store(EVENT_TYPE, data, self.now())

    def _store(self, type_: str, data: dict, t: datetime) -> None:
        """Store one event in the envelope of `B4-api` AC-24, `time_utc` the time it is stored
        (spec 6.10)."""
        state = self.state
        self.events.add(
            {
                "type": type_,
                "time_utc": iso_utc(t),
                "job_id": None,
                "run_id": state.run_id,
                "requester": state.request.requester,
                "data": data,
            }
        )

    def _problem(self, problem: Problem, order_id: int | None, message: str) -> None:
        """Store a `live_run.problem` event now (AC-25, AC-26), and its service log line (7.3)."""
        strategy = self.record["strategy"]
        data = problem_data(
            problem,
            mode=self.mode,
            strategy_type=strategy["type"],
            name=strategy["name"],
            link=self.state.link,
            order_id=order_id,
            message=message,
        )
        self._store(PROBLEM, data, self.now())
        self.log(self._entry("live_event_stored", type=PROBLEM, problem=problem))

    def _send(self) -> None:
        """Store the events `_publish` took (AC-17, AC-18, AC-25), under the name the record
        holds now. Signal events carry the strategy's tier and newest backtest, read once
        (AC-19)."""
        if not self.outbox:
            return
        queued, self.outbox = self.outbox, []
        strategy = self.record["strategy"]
        common: dict | None = None
        t = self.now()
        for kind, item in queued:
            if kind == "rejected":
                assert isinstance(item, OrderEvent)
                self._problem("order_rejected", item.order_id, item.reason or "")
                continue
            if common is None:
                standing = self.strategies.standing(strategy["type"], strategy["name"])
                common = common_data(
                    mode=self.mode,
                    strategy_type=strategy["type"],
                    name=strategy["name"],
                    version=strategy["version"],
                    instrument=self.symbol,
                    timeframes=[str(tf) for tf in self.state.request.config.timeframes],
                    link=self.state.link,
                    tier=standing.tier,
                    backtest_run_id=standing.backtest_run_id,
                    backtest_link=standing.backtest_link,
                )
            if kind == "order":
                assert isinstance(item, OrderEvent)
                type_, data = TRADE_SIGNAL, common | {"order": order_data(item)}
            else:
                number, s = item  # type: ignore[misc]
                type_, data = STRATEGY_SIGNAL, common | {"signal": signal_data(number, s)}
            self._store(type_, data, t)
            self.log(self._entry("live_event_stored", type=type_))

    def _entry(self, event: str, **fields: object) -> dict:
        return {"event": event, "run_id": self.state.run_id, "mode": self.mode} | fields

    def _log_orders(self) -> None:
        """One JSON log line per order sent and MT5 answer (7.4)."""
        self._take()
        for e in self.new_orders[self.logged :]:
            self.log(
                self._entry(
                    "live_order",
                    order_id=e.order_id,
                    order_event=e.event,
                    type=e.type,
                    side=e.side,
                    volume=e.volume,
                    fill_price=e.fill_price,
                    reason=e.reason,
                )
            )
        self.logged = len(self.new_orders)

    def _close_out(self, keep_positions: bool) -> list[Left]:
        """Cancel the run's MT5 orders and close or keep its positions, trying again what MT5
        refused or did not answer until `STOP_SECONDS` have passed (D-7, AC-32). While MT5 has
        not answered a read since this process began, since its last failed try or since the
        closes, the run does not know all its MT5 orders and positions (a resume adopts them at
        its first read) nor how its closes went, so reading MT5 is retried too; if no read
        answers in time, a run log row says so. What the last steps asked for and was not sent
        is never sent (AC-40)."""
        live = self.live
        assert live is not None
        start = self.now()
        deadline = start + STOP_SECONDS

        def expired() -> bool:  # no MT5 cancel or close starts after the deadline
            return self.now() >= deadline

        def unread() -> bool:
            return self.down or not self.synced or live.read_error is not None

        live.begin_close_out()
        if unread():
            self._try_sync(start)
        left = live.close_out(keep_positions, expired)
        while (unread() or any(x.error is not None for x in left)) and not expired():
            self.sleep(self.poll_seconds)
            if expired():
                break
            self._try_sync(self.now())
            left = live.close_out(keep_positions, expired)
        t = self.now()
        for x in left:
            level = "info" if x.error is None else "warning"
            self.journal.append(LogRow(t, level, "execution", _left_text(x), None, None, None))
        if unread():
            error = (self.down and self.down_error) or live.read_error or self.down_error
            text = not_read_text(error or "no read was tried")
            self.journal.append(LogRow(t, "warning", "execution", text, None, None, None))
        return left

    def end(
        self,
        status: Literal["stopped", "failed"],
        error: str | None = None,
        *,
        keep_positions: bool = False,
        close_out: bool = True,
    ) -> LiveEnd:
        """Close out on MT5 as D-7 says (a failure closes the positions, AC-40), write the folder
        a last time, seal it (AC-33) and store the `live_run.status` event (AC-48)."""
        self._resumed()  # a resume that ends before its catch-up
        left: list[Left] = []
        if self.live is not None and close_out:
            left = self._close_out(keep_positions and status == "stopped")
        live = self.record["live"]
        ended = self.now()
        self._publish()  # what the close-out recorded comes before the end's row
        if status == "stopped":
            self.journal.append(run_row(ended, "stopped"))
        else:
            self.journal.append(failed_row(ended, error or ""))
        live["ended_utc"] = iso_utc(ended)
        live["ended"] = "stop" if status == "stopped" else "error"
        live["error"] = error
        self.record["status"] = status
        self._write(seal=True)
        self._event(status, error)
        self.log(self._entry("live_run_ended", status=status, error=error))
        return LiveEnd(status, error, left, ended)


def _level_text(value: float | None) -> str:
    return "none" if value is None else f"{value}"


def not_read_text(error: str) -> str:
    """The run log line of a stop that could not read the run's MT5 orders and positions within
    `STOP_SECONDS`, so it may have left some it cannot name (AC-32). It carries `not closed:` as
    each left order's line does, so `bt live stop` reports it."""
    return (
        "MT5 did not answer, so the run's MT5 orders and positions were not read and any of "
        f"them may be left open; not closed: {error}"
    )


def _left_text(x: Left) -> str:
    """The run log line of an MT5 order or position the run left (AC-29, AC-32)."""
    if x.kind == "position":
        what = f"position {x.ticket}: {x.side} {x.volume} lots opened at {x.price}"
    else:
        what = f"order {x.ticket}: {x.side} {x.volume} lots at {_level_text(x.price)}"
    text = (
        f"Left open on MT5: {what}, stop loss {_level_text(x.sl)}, take profit {_level_text(x.tp)}"
    )
    return text if x.error is None else f"{text}; not closed: {x.error}"


def _open_entry(stored: StoredLive, hedging: bool = False) -> datetime | None:
    """The first entry fill of the positions the folder holds open, or None: a netting run holds
    one position at a time, so it is the first entry at or after the last stored trade's exit (a
    trade's own entry at that time only reads its deals once more); a hedging run's are the
    entries of the positions with no stored trade (B1-independent-positions AC-41)."""
    if hedging:
        traded = {t.position_id for t in stored.trades}
        return min(
            (
                e.time
                for e in stored.orders
                if e.event == "filled"
                and e.type in ("market", "limit", "stop")
                and e.position_id is not None
                and e.position_id not in traded
            ),
            default=None,
        )
    closed = max((t.exit_time for t in stored.trades), default=None)
    return min(
        (
            e.time
            for e in stored.orders
            if e.event == "filled"
            and e.type in ("market", "limit", "stop")
            and (closed is None or e.time >= closed)
        ),
        default=None,
    )


def _refused_on_mt5(e: OrderEvent, placed: datetime | None) -> bool:
    """Whether `e` is MT5's refusal, or a terminal error, of a change or cancel of an order MT5
    holds, which stays pending. A refused placement is stamped with the order's placed time."""
    return (
        e.event == "rejected"
        and placed is not None
        and e.time != placed
        and (e.reason or "").startswith(("MT5 ", "not sent: "))
    )


class _Rejoin:
    """How a resumed live run's broker events join the stored ones (D-5, AC-37, spec 6.10).

    The broker of a resumed run starts empty, so its first read of MT5 adopts the run's open
    positions from their entry deals and its pending orders as they are. An adopted order whose
    fill is at or before `cut`, the newest time the folder holds, is stored already and dropped,
    as is any other event at or before `cut`. An adopted order that is a stored pending order,
    still on MT5 or filled by MT5 while the run was down, takes that order's ID, and its
    `placed` is not repeated; a stored pending order gone from MT5 with no fill is recorded
    expired or cancelled (`vanished`). The broker's other order IDs move past the stored ones,
    or with `renumbered` the broker numbers them past the stored ones itself, as a hedging run's
    broker does, whose positions keep their stored IDs (B1-independent-positions 1.6); an event's
    position ID follows its order's. `opened` is the first entry of the positions the folder
    holds open, or None."""

    def __init__(
        self,
        stored: list[OrderEvent],
        cut: datetime,
        opened: datetime | None,
        *,
        renumbered: bool = False,
    ) -> None:
        self.cut, self.opened = cut, opened
        last: dict[int, OrderEvent] = {}
        held: dict[int, OrderEvent] = {}  # the last `placed` or `changed`: what MT5 holds
        placed: dict[int, datetime] = {}
        for e in stored:
            if e.order_id is None:
                continue
            last[e.order_id] = e
            if e.event in ("placed", "changed"):
                held[e.order_id] = e
            if e.event == "placed":
                placed.setdefault(e.order_id, e.time)
        self.offset = 0 if renumbered else max(last, default=0)
        self.open = {
            i: held[i]
            for i, e in last.items()
            if i in held
            and held[i].type in ("limit", "stop")
            and (e.event in ("placed", "changed") or _refused_on_mt5(e, placed.get(i)))
        }
        self.ids: dict[int, int | None] = {}  # broker ID -> stored ID; None: a replay, dropped
        self.matched: set[int] = set()  # broker IDs that took a stored order's ID
        # broker ID -> the stored order's ID and tag, of those that took a stored order's ID
        self.renamed: dict[int, tuple[int, str | None]] = {}
        self.taken = 0  # broker events taken
        self.joined = False  # the first read of MT5 after the resume is taken

    def take(self, events: list[OrderEvent]) -> list[OrderEvent]:
        """The broker's events since the last call, as the folder stores them."""
        new, self.taken = events[self.taken :], len(events)
        out = []
        for k, e in enumerate(new):
            if e.position_id in self.renamed:
                pid, tag = self.renamed[e.position_id]
                e = replace(e, position_id=pid, tag=tag)
            if e.order_id is None:  # a position's event
                if e.time > self.cut:
                    out.append(e)
                continue
            first = e.order_id not in self.ids
            if first:
                self.ids[e.order_id] = self._join(e, new[k + 1 :])
            oid = self.ids[e.order_id]
            if oid is None or e.time <= self.cut:
                continue
            if first and e.order_id in self.matched:  # the stored `placed` stands
                continue
            if e.order_id in self.renamed:
                e = replace(e, tag=self.renamed[e.order_id][1])
            out.append(replace(e, order_id=oid))
        return out

    def vanished(self, t: datetime) -> list[OrderEvent]:
        """The stored pending orders MT5 no longer has and did not fill, at the first read."""
        out = []
        for e in self.open.values():
            if e.expires is not None and e.expires <= t:
                gone = replace(e, time=e.expires, event="expired", reason=None)
            else:
                gone = replace(e, time=t, event="cancelled", reason="external")
            out.append(replace(gone, fill_price=None))
        self.open = {}
        return out

    def _join(self, first: OrderEvent, rest: list[OrderEvent]) -> int | None:
        """The stored ID of the broker's order `first` is the first event of, or None when the
        order is a replay of one stored."""
        oid = first.order_id
        assert oid is not None
        if first.event != "placed" or first.reason != "adopted":
            return oid + self.offset
        after = next((e for e in rest if e.order_id == oid), None)
        if after is not None and after.event == "filled":
            if after.time <= self.cut:
                return None
            found = self._match(first.side, first.volume, None, after.fill_price)
        elif first.type in ("limit", "stop"):
            found = self._match(first.side, first.volume, first.type, first.price)
        else:
            found = None
        if found is None:
            return oid + self.offset
        self.renamed[oid] = (found, self.open.pop(found).tag)
        self.matched.add(oid)
        return found

    def _match(
        self, side: str, volume: float | None, kind: str | None, price: float | None
    ) -> int | None:
        """A stored pending order on `side` with `volume`: of `kind` at `price` for an order
        still pending; for a fill, at the fill `price` if one is, else any."""
        same = [
            i
            for i, e in self.open.items()
            if e.side == side and e.volume == volume and kind in (None, e.type)
        ]
        exact = [i for i in same if self.open[i].price == price]
        if kind is not None:
            return exact[0] if exact else None
        return (exact or same or [None])[0]
