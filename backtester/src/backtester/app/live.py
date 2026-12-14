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
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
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
from backtester.app.engine import Engine, OrderBroker, StrategyFailed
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
from backtester.domain.metrics.metrics import EquityPoint, equity_curve, metrics
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.runs.index import IndexRow, index_row
from backtester.domain.runs.log import WARNING, LogRow, run_log
from backtester.domain.runs.record import record_sha256, sha256_json
from backtester.domain.strategy.base import Rng, Strategy
from backtester.domain.strategy.config import RunConfig
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.signals import Signal

POLL_SECONDS = 2.0  # AC-12: a step's orders reach MT5 within 10 s of the bar that closes it
HEDGING = 2  # ACCOUNT_MARGIN_MODE_RETAIL_HEDGING (D-8)
EVENT_TYPE = "live_run.status"  # AC-48
STOP_SECONDS = timedelta(seconds=60)  # AC-32: how long a stop retries cancels and closes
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

    def seal(self, run_id: str, record: dict) -> None: ...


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


class ResumableRunStore(LiveRunStore, Protocol):
    """A `LiveRunStore` that reads a running run's folder back (D-5)."""

    def load(self, run_id: str) -> StoredLive: ...


class RunIndexWriter(Protocol):
    """The run index: a row replaces the run's row (D-1, AC-43)."""

    def add(self, row: IndexRow) -> None: ...


class EventSink(Protocol):
    """The event feed: stores one event in the envelope of `B4-api` AC-24 (AC-48)."""

    def add(self, event: dict) -> None: ...


def _quiet(entry: dict) -> None:
    pass


def _run_profile(
    login: int, server: str, catalog: Catalog, profiles: list[ProfileFile]
) -> BrokerProfile:
    """The account's stored profile, or the one for its server, without storing it."""
    stored = catalog.account_profile(login, server)
    for p in profiles:
        if (stored is not None and p.profile.id == stored) or (
            stored is None and p.profile.mt5_server == server
        ):
            return p.profile
    if stored is not None:
        raise LiveRefused(f"broker profile {stored} of account {login} on {server} not found")
    raise LiveRefused(f"no broker profile for server {server}")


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
    record = copy.deepcopy(stored.record)
    record["status"] = "failed"
    live = record.setdefault("live", {})
    live.update(ended_utc=iso_utc(now), ended="error", error=error)
    record.pop("record_sha256", None)
    record["record_sha256"] = record_sha256(record)
    runs.seal(run_id, record)
    measured = stored.metrics or {"trades": 0, "net_usd": 0.0}
    index.add(index_row(run_id, record, measured))
    return LiveEnd("failed", error, ended_utc=now)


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
        self.orders, self.now, self.sleep, self.log = orders, now, sleep, log
        self.poll_seconds, self.retry_on = poll_seconds, retry_on
        self.down = False  # the terminal did not answer at the last try (AC-38)
        self.down_error = ""  # its error at the last try that failed
        self.synced = False  # the live broker has read MT5 since this process began
        self.notes: list[LogRow] = []  # run log rows of the stop: what it left (AC-29, AC-32)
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
        if stored is None:
            self.record = self._new_record(declared, months)
            runs.create(state.run_id, self.record)
            self._index()
            self._event("started", None)
            log(self._entry("live_run_started"))
            return
        self.record = copy.deepcopy(stored.record)
        self.kept = stored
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
            self.rejoin = _Rejoin(stored.orders, cut, _open_entry(stored))
            live = self.record["live"]
            strays = {int(t): usd for t, usd in live.get("strays", [])}
            open_strays = [int(t) for t in live.get("open_strays", [])]
            self.live.resume_from(stored.trades, stored.orders, cut, strays, open_strays)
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
        record["status"] = "running"
        record["live"] = {
            "warmup_from": state.request.warmup_from.isoformat(),
            "started_utc": iso_utc(state.started_utc),
            "ended_utc": None,
            "ended": None,
            "error": None,
            "magic": state.magic if self.mode == "live" else None,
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
        record.pop("record_sha256", None)
        record["record_sha256"] = record_sha256(record)

    def _day(self, t: datetime) -> date:
        return self.rule.to_server(t).date()

    # Steps.

    def warm_up(self) -> None:
        """Every step of the bars up to the start, with no order kept (D-5, AC-10)."""
        self.engine.setup()
        due = self._due(self.history, self.at)
        del self.history
        for step in due:
            self.engine.step(step, self._m1_before(step.time), trade=False)
        self._feed_rest()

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
        while self.traded is not None and k < len(due) and due[k].time <= self.traded[1]:
            step = due[k]
            skipped = any(a <= step.time <= b for a, b in untraded)
            trade = self.mode == "signal" and step.time >= self.traded[0] and not skipped
            self.engine.step(step, self._m1_before(step.time), trade=trade)
            self.untraded_open = skipped
            k += 1
        self.missed = due[k:]
        fed = self.record["live"].get("fed_utc")
        if self.mode == "signal" and fed is not None:  # the fills stored after the last step
            self._feed_rest(datetime.fromisoformat(fed))

    def catch_up(self) -> None:
        """A resume's second part: the steps that closed while the run was down, with no order
        (AC-36); a signal run's broker fills on their bars (AC-52), a live run reads what MT5
        did (AC-37). Then the folder is written."""
        after = self.traded[1] if self.traded is not None else self.state.started_utc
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
        due = self._due(bars, t)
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

    def _lost(self, error: Exception) -> None:
        self.down_error = str(error)
        if not self.down:
            self.down = True
            self.log(self._entry("live_run_unavailable", error=str(error)))

    def _back(self) -> None:
        if self.down:
            self.down = False
            self.log(self._entry("live_run_available"))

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

    def _metrics(self, trades: list[Trade]) -> dict:
        return metrics(trades, self.balance, self.instrument.point, self._day).as_dict()

    def _write(self) -> None:
        self.unsaved = False
        result, kept = self.engine.result(), self.kept
        orders, trades = result.orders, result.trades
        if self.live is not None:
            self._log_orders()
            orders = sorted(self.new_orders, key=lambda e: e.time)
            if self.rejoin is not None:  # trades closed before the stop are stored already
                trades = [t for t in trades if t.exit_time > self.rejoin.cut]
        trades = kept.trades + trades
        started = self.state.started_utc
        if self.fed is not None:  # what a resume feeds before it acts (D-11)
            self.record["live"]["fed_utc"] = iso_utc(self.fed)
        if self.live is not None and self.live.strays:  # their P&L, for a resume (AC-22)
            self.record["live"]["strays"] = sorted([t, u] for t, u in self.live.strays.items())
            self.record["live"]["open_strays"] = self.live.open_strays  # never adopted (AC-19)
        self._stamp(self.record)
        measured = self._metrics(trades)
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
            log=sorted(log + self.notes, key=lambda r: r.time_utc),
        )
        self._index(measured)

    def _index(self, measured: dict | None = None) -> None:
        self.index.add(index_row(self.state.run_id, self.record, measured or self._metrics([])))

    def _event(self, status: str, error: str | None) -> None:
        state = self.state
        strategy = state.request.strategy
        self.events.add(
            {
                "type": EVENT_TYPE,
                "time_utc": iso_utc(self.now()),
                "job_id": None,
                "run_id": state.run_id,
                "requester": state.request.requester,
                "data": {
                    "status": status,
                    "mode": self.mode,
                    "strategy": {"type": strategy.type_id, "name": state.request.name},
                    "link": state.link,
                    "error": error,
                },
            }
        )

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
            self.notes.append(LogRow(t, level, "execution", _left_text(x), None, None, None))
        if unread():
            error = (self.down and self.down_error) or live.read_error or self.down_error
            text = not_read_text(error or "no read was tried")
            self.notes.append(LogRow(t, "warning", "execution", text, None, None, None))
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
        left: list[Left] = []
        if self.live is not None and close_out:
            left = self._close_out(keep_positions and status == "stopped")
        live = self.record["live"]
        ended = self.now()
        live["ended_utc"] = iso_utc(ended)
        live["ended"] = "stop" if status == "stopped" else "error"
        live["error"] = error
        self.record["status"] = status
        self._write()
        self.runs.seal(self.state.run_id, self.record)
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


def _open_entry(stored: StoredLive) -> datetime | None:
    """The first entry fill of the position the folder holds open, or None: the run holds one
    position at a time, so it is the first entry at or after the last stored trade's exit (a
    trade's own entry at that time only reads its deals once more)."""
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
    expired or cancelled (`vanished`). The broker's other order IDs move past the stored ones.
    `opened` is the first entry of the position the folder holds open, or None."""

    def __init__(self, stored: list[OrderEvent], cut: datetime, opened: datetime | None) -> None:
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
        self.offset = max(last, default=0)
        self.open = {
            i: held[i]
            for i, e in last.items()
            if i in held
            and held[i].type in ("limit", "stop")
            and (e.event in ("placed", "changed") or _refused_on_mt5(e, placed.get(i)))
        }
        self.ids: dict[int, int | None] = {}  # broker ID -> stored ID; None: a replay, dropped
        self.matched: set[int] = set()  # broker IDs that took a stored order's ID
        self.taken = 0  # broker events taken
        self.joined = False  # the first read of MT5 after the resume is taken

    def take(self, events: list[OrderEvent]) -> list[OrderEvent]:
        """The broker's events since the last call, as the folder stores them."""
        new, self.taken = events[self.taken :], len(events)
        out = []
        for k, e in enumerate(new):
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
        del self.open[found]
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
