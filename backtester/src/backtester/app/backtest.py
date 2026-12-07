"""`run_backtest`: cached bars to a stored run (B1-walking-skeleton AC-5–AC-22, AC-31–AC-35).

Order of work: broker profile, symbol, instrument, range, cache periods, bars, engine, metrics,
record, run folder. The terminal is reached only when instrument data or a cache period is
missing, and its account is checked first (D-3, plan 1.3).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from pydantic import BaseModel

from backtester.app.engine import ENGINE_VERSION, run_engine
from backtester.app.ports import Catalog, PriceCache, RunStore, Terminal
from backtester.domain.market.broker import (
    Bar,
    BrokerProfile,
    bars_sha256,
    iso_utc,
    run_range,
)
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import period_bounds, touched_periods
from backtester.domain.metrics.metrics import Metrics, metrics
from backtester.domain.strategy.base import Rng, Strategy
from backtester.domain.strategy.config import RunConfig
from backtester.domain.strategy.registry import STRATEGY_TYPES

PROFIT_CURRENCY = "USD"  # D-5


class RunError(Exception):
    """The run can't go on; the text is the spec's, one line."""


@dataclass(frozen=True)
class ProfileFile:
    """A broker profile and the SHA-256 of its file (AC-35)."""

    profile: BrokerProfile
    sha256: str


@dataclass(frozen=True)
class RunRequest:
    config: RunConfig
    params: BaseModel
    from_day: date
    to_day: date
    seed: int
    login: int
    server: str


@dataclass(frozen=True)
class RunResult:
    run_id: str
    folder: str
    strategy_type: str
    strategy_version: str
    symbol: str
    timeframe: str
    from_day: date
    to_day: date
    start_utc: datetime
    end_utc: datetime
    bar_count: int
    first_bar_utc: datetime
    last_bar_utc: datetime
    metrics: Metrics


def _profile(
    request: RunRequest, profiles: list[ProfileFile], catalog: Catalog, now: datetime
) -> ProfileFile:
    """The account's stored profile, or the one for its server, stored now (AC-10–AC-12)."""
    login, server = request.login, request.server
    stored = catalog.account_profile(login, server)
    if stored is not None:
        for p in profiles:
            if p.profile.id == stored:
                return p
        raise RunError(f"broker profile {stored} of account {login} on {server} not found")
    for p in profiles:
        if p.profile.mt5_server == server:
            catalog.add_account(login, server, p.profile.id, now)
            return p
    raise RunError(f"no broker profile for server {server}")


def _config_dict(config: RunConfig, params: BaseModel) -> dict:
    """The validated config with defaults filled in."""
    return config.model_dump(mode="json") | {"params": params.model_dump(mode="json")}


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
) -> RunResult:
    config = request.config
    symbol, tf = config.symbol, config.timeframe
    found = _profile(request, profiles, catalog, now)
    profile = found.profile
    if symbol not in profile.symbols:
        raise RunError(f"{symbol} is not in broker profile {profile.id}")

    checked: list[Terminal] = []

    def terminal() -> Terminal:
        """Built on first need; its account must be the one of MT5_LOGIN and MT5_SERVER."""
        if not checked:
            candidate = terminal_for(profile)
            login, server = candidate.account()
            if (login, server) != (request.login, request.server):
                raise RunError(
                    f"the terminal is logged in to {login} on {server}, "
                    f"not {request.login} on {request.server}"
                )
            checked.append(candidate)
        return checked[0]

    instrument = catalog.instrument(profile.id, symbol)
    if instrument is None:
        instrument = terminal().instrument(symbol)
        catalog.add_instrument(profile.id, instrument, now)
    if instrument.currency_profit != PROFIT_CURRENCY:
        raise RunError(
            f"{symbol} pays profit in {instrument.currency_profit}; only USD is supported yet"
        )

    start, end = run_range(profile.server_time, request.from_day, request.to_day)
    bars: list[Bar] = []
    for key in touched_periods(tf, start, end):
        period_start, period_end = period_bounds(tf, key)
        if period_start > now:  # not started (6.1)
            continue
        ended = now >= period_end + tf.bar
        if ended:
            cached = cache.read(profile.id, symbol, tf, key)
            if cached is not None:
                bars += cached
                continue
        fetched = [
            b
            for b in terminal().bars(symbol, tf, period_start, period_end)
            if period_start <= b.time_utc < period_end
        ]
        progress(f"fetched {symbol} {tf} {key}: {len(fetched)} bars")
        if ended and fetched:
            cache.write(profile.id, symbol, tf, key, fetched)
        bars += fetched
    bars = [b for b in bars if start <= b.time_utc < end]
    if not bars:
        raise RunError(
            f"no bars for {symbol} {tf} from {request.from_day.isoformat()} "
            f"to {request.to_day.isoformat()}"
        )

    strategy_type = STRATEGY_TYPES[config.type]
    strategy = strategy_type(request.params)
    engine = run_engine(
        strategy,
        bars,
        instrument,
        config.volume,
        config.spread_points,
        request.seed,
        make_rng,
    )
    result = metrics(engine.trades)
    record = _record(
        request, run_id, now, app_version, strategy_type, found, instrument, (start, end), bars
    )
    folder = runs.write(run_id, record, result.as_dict(), engine.trades, bars, engine.elements)
    return RunResult(
        run_id=run_id,
        folder=folder,
        strategy_type=strategy_type.type_id,
        strategy_version=strategy_type.version,
        symbol=symbol,
        timeframe=str(tf),
        from_day=request.from_day,
        to_day=request.to_day,
        start_utc=start,
        end_utc=end,
        bar_count=len(bars),
        first_bar_utc=bars[0].time_utc,
        last_bar_utc=bars[-1].time_utc,
        metrics=result,
    )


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
    config = _config_dict(request.config, request.params)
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
        "timeframe": str(request.config.timeframe),
        "period": {
            "from": request.from_day.isoformat(),
            "to": request.to_day.isoformat(),
            "start_utc": iso_utc(start),
            "end_utc": iso_utc(end),
        },
        "config": config,
        "config_sha256": _sha256_json(config),
        "seed": request.seed,
        "bars": {
            "count": len(bars),
            "first_utc": iso_utc(bars[0].time_utc),
            "last_utc": iso_utc(bars[-1].time_utc),
            "sha256": bars_sha256(bars),
        },
    }
