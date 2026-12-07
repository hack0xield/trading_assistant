"""`bt mt5 smoke` and `bt mt5 info`: prove the path to the broker (B0-mt5-bridge AC-20–AC-33)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TextIO
from zoneinfo import ZoneInfo

from backtester.adapters.mt5.client import Mt5, Mt5Error, clean
from backtester.domain.market.broker import BrokerProfile, format_time
from backtester.domain.market.terminal import TRADE_MODES

SMOKE_MAGIC = 990001  # AC-21
SMOKE_COMMENT = "bt-smoke"
RETCODE_DONE = 10009  # TRADE_RETCODE_DONE
MARGIN_MODE_NETTING = 0  # ACCOUNT_MARGIN_MODE_RETAIL_NETTING
TICK_POLL = 5.0  # AC-31
OPEN_WITHIN = 120.0
CLOSE_TRIES = 3  # AC-25
CLOSE_GAP = 2.0
BARS_DAYS = 3  # AC-20
NEWEST_BARS = 10
TICKS_SECONDS = 60

Now = Callable[[], datetime]
Sleep = Callable[[float], None]
Monotonic = Callable[[], float]


def _last_tick_msc(mt5: Mt5, symbol: str) -> int | None:
    return mt5.symbols([symbol])[0]["last_tick_msc"]


def changed_tick(mt5: Mt5, symbol: str, sleep: Sleep, monotonic: Monotonic) -> int | None:
    """The symbol's new last-tick time once it changes within 120 s, else None (AC-31, D-11)."""
    first = _last_tick_msc(mt5, symbol)
    start = monotonic()
    while monotonic() - start < OPEN_WITHIN:
        sleep(TICK_POLL)
        last = _last_tick_msc(mt5, symbol)
        if last is not None and last != first:
            return last
    return None


def market_open(mt5: Mt5, symbol: str, sleep: Sleep, monotonic: Monotonic) -> bool:
    return changed_tick(mt5, symbol, sleep, monotonic) is not None


def _own_position(mt5: Mt5, symbol: str, order: int, before: set[int]) -> int:
    """The ticket of the position that `order` opened (AC-22).

    MT5 gives a position the ticket of its opening order, except after service operations
    on the server. Then the position is the one new smoke position. With no single match the
    order's ticket is returned: closing it fails and the position is left open (AC-25).
    """
    positions = mt5.positions(symbol)
    if any(p["ticket"] == order for p in positions):
        return order
    new = [p["ticket"] for p in positions if p["magic"] == SMOKE_MAGIC]
    new = [t for t in new if t not in before]
    return new[0] if len(new) == 1 else order


def _account_line(account: dict) -> str:
    mode = TRADE_MODES.get(account["trade_mode"], f"unknown ({account['trade_mode']})")
    return (
        f"account: login={account['login']} server={clean(str(account['server']))} "
        f"mode={mode} leverage=1:{account['leverage']} "
        f"currency={clean(str(account['currency']))}"
    )


def smoke(
    mt5: Mt5,
    symbol: str,
    now: Now,
    sleep: Sleep,
    monotonic: Monotonic,
    out: TextIO,
    zone: ZoneInfo | None = None,
) -> int:
    """Account, bars, ticks, then a demo buy of the minimum volume, opened and closed."""

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    say(f"smoke: {symbol} at {format_time(now(), zone)}")
    account = mt5.account()
    say(_account_line(account))

    end = now()
    bars = mt5.bars(symbol, "M1", end - timedelta(days=BARS_DAYS), end)
    say(f"bars: {len(bars)} M1 bars of the last {BARS_DAYS} days")
    for b in bars[-NEWEST_BARS:]:
        say(
            f"  {format_time(b.time_utc, zone)}  O={b.open} H={b.high} L={b.low} C={b.close} "
            f"ticks={b.tick_volume} spread={b.spread}"
        )

    end = now()
    ticks = mt5.ticks(symbol, end - timedelta(seconds=TICKS_SECONDS), end)
    say(f"ticks: {len(ticks)} ticks in the last {TICKS_SECONDS} s")

    say(f"market: waiting up to {int(OPEN_WITHIN)} s for a new {symbol} tick")
    if not market_open(mt5, symbol, sleep, monotonic):
        say(f"market closed for {symbol}, no order placed")
        return 1
    say("market: open")

    if account["margin_mode"] == MARGIN_MODE_NETTING and mt5.positions(symbol):
        say(f"netting account has an open {symbol} position, no order placed")
        return 1

    volume = mt5.symbols([symbol])[0]["volume_min"]
    before = {p["ticket"] for p in mt5.positions(symbol)}
    try:
        opened = mt5.open(symbol, "buy", volume, SMOKE_MAGIC, SMOKE_COMMENT)
    except Mt5Error as e:
        # The order may have reached the terminal even though its answer did not.
        say(f"order step failed: {e}")
        tickets = [str(p["ticket"]) for p in mt5.positions(symbol) if p["magic"] == SMOKE_MAGIC]
        say(f"open bt-smoke positions (magic {SMOKE_MAGIC}): {', '.join(tickets) or 'none'}")
        return 1
    if opened["retcode"] != RETCODE_DONE:
        say(f"order rejected: {opened['retcode']} {clean(str(opened['comment']))}")
        return 1
    ticket = _own_position(mt5, symbol, opened["order"], before)
    say(f"opened: ticket={ticket} buy {volume} {symbol} at {format_time(now(), zone)}")

    answer_lost = False
    for attempt in range(1, CLOSE_TRIES + 1):
        # A close whose answer was lost may have worked: then the position is gone.
        if answer_lost and all(p["ticket"] != ticket for p in mt5.positions(symbol)):
            say(f"closed: ticket={ticket} at {format_time(now(), zone)}")
            return 0
        try:
            closed = mt5.close(ticket)
            if closed["retcode"] == RETCODE_DONE:
                say(f"closed: ticket={ticket} at {format_time(now(), zone)}")
                return 0
            reason = f"{closed['retcode']} {clean(str(closed['comment']))}"
            answer_lost = False
        except Mt5Error as e:
            reason = str(e)
            answer_lost = not reason.startswith("unknown position")
        say(f"close try {attempt} failed: {reason}")
        if attempt < CLOSE_TRIES:
            sleep(CLOSE_GAP)
    say(f"position {ticket} left open")
    return 1


def _hhmm(offset: timedelta) -> str:
    minutes = round(offset.total_seconds() / 60)
    sign = "-" if minutes < 0 else "+"
    return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def info(
    mt5: Mt5,
    profile: BrokerProfile,
    now: Now,
    sleep: Sleep,
    monotonic: Monotonic,
    out: TextIO,
    zone: ZoneInfo | None = None,
) -> int:
    """The account, the profile's symbols, and the server time rule checked (AC-27, AC-28)."""

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    code = 0
    say(_account_line(mt5.account()))
    say(f"profile={profile.id} ({format_time(now(), zone)})")
    plain = list(profile.symbols)
    for s in mt5.symbols(plain):
        state = "known" if s["known"] else "unknown"
        say(f"  {s['symbol']} -> {clean(str(s['name']))}: {state}")
        if not s["known"]:
            code = 1

    first = plain[0] if plain else None
    if first is None or not mt5.symbols([first])[0]["known"]:
        say("server time: no known symbol to measure it, check skipped")
        return code
    say(f"server time: waiting up to {int(OPEN_WITHIN)} s for a new {first} tick")
    tick_ms = changed_tick(mt5, first, sleep, monotonic)
    if tick_ms is None:
        say(f"server time: market closed for {first}, check skipped")
        return code
    utc_now = now().astimezone(UTC).replace(tzinfo=None)
    raw = mt5.server_time(tick_ms) - utc_now
    measured = timedelta(minutes=30 * round(raw.total_seconds() / 1800))
    expected = profile.server_time.offset(now())
    if measured != expected:
        say(f"server time rule mismatch: measured {_hhmm(measured)}, profile {_hhmm(expected)}")
        return 1
    say(f"server time: measured {_hhmm(measured)}, profile {_hhmm(expected)}, ok")
    return code
