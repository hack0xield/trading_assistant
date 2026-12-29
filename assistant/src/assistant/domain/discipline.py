"""The discipline rules over one account's stored trades (`A2-discipline` AC-1–AC-14).

`evaluate` reads only the history it is given: every stored trade and open position of one
account (AC-17), and flags only the ones marked `reviewed`. Trade, position and transfer times
are broker times as stored, naive, or aware times; `DayClock` brings them to one frame and
counts days (AC-4). A stop loss or take profit of `Decimal(0)` is none; `None` is not provided
(AC-5, constraint of `A2-accounts` AC-22). Myfxbook's 0 on a closed trade is not taken as
none: `with_seen_stops` first gives each closed trade the values the rules take
(A2-closed-trade-values AC-1–AC-4)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, tzinfo
from decimal import Decimal
from typing import Literal

from assistant.domain.accounts import ClosedTrade, Position, Side, Transfer

Severity = Literal["severe", "minor"]
NONE = Decimal(0)  # no stop loss or take profit
# Myfxbook's closed-trade profit already holds the commission, as it holds the swap (guide
# `account-source` 4.3, Commission item; A2-closed-trade-values AC-7, AC-14, AC-15)
PROFIT_HAS_COMMISSION: bool = True


@dataclass(frozen=True)
class Rule:
    """One rule of the catalogue: severity by D-3, default by AC-6–AC-14, range by AC-20."""

    id: str
    checks: str
    severity: Severity
    unit: str | None  # None: the rule has no threshold, only on or off
    default: Decimal | None
    low: Decimal | None
    high: Decimal | None

    @property
    def whole(self) -> bool:
        """Its threshold counts minutes, trades or positions, so it is an integer."""
        return self.unit in ("minutes", "trades", "positions")


def _rule(
    id: str, checks: str, severity: Severity, unit: str | None, default: str, low: str, high: str
) -> Rule:
    def value(text: str) -> Decimal | None:
        return Decimal(text) if text else None

    return Rule(id, checks, severity, unit, value(default), value(low), value(high))


RULES: dict[str, Rule] = {
    rule.id: rule
    for rule in (
        _rule(
            "no_stop_loss",
            "a closed trade or a newly seen open position has no stop loss",
            "severe", None, "", "", "",
        ),
        _rule(
            "risk_per_trade",
            "a trade risks more than this share of the balance at its open",
            "severe", "%", "1", "0.1", "20",
        ),
        _rule(
            "daily_loss",
            "the trades closed on one day lose more than this share of that day's "
            "starting balance",
            "severe", "%", "3", "0.5", "50",
        ),
        _rule(
            "revenge_entry",
            "a trade opens within this many minutes after a losing trade closed",
            "minor", "minutes", "15", "1", "1440",
        ),
        _rule(
            "size_after_loss",
            "a trade risks more than this many times what the losing trade before it "
            "risked (or, on the same symbol, has more than this many times its volume)",
            "minor", "times", "1.5", "1.1", "10",
        ),
        _rule(
            "overtrading",
            "more than this many trades open on one day",
            "minor", "trades", "10", "1", "200",
        ),
        _rule(
            "open_positions",
            "a trade opens while more than this many positions are open",
            "minor", "positions", "3", "1", "100",
        ),
        _rule(
            "risk_reward",
            "a trade's take profit is less than this many times as far from its open "
            "price as its stop loss",
            "minor", "ratio", "1.0", "0.1", "10",
        ),
        _rule(
            "losses_in_row",
            "a trade opens after at least this many losing trades in a row closed earlier "
            "the same day",
            "minor", "trades", "3", "2", "20",
        ),
    )
}  # fmt: skip


@dataclass(frozen=True)
class Setting:
    """A trader's choice for one rule; a `None` threshold is the rule's default."""

    on: bool
    threshold: Decimal | None


Key = tuple[str | None, Side | None, Decimal | None, datetime | None, Decimal | None]


@dataclass(frozen=True)
class StoredTrade:
    """A stored closed trade; `reviewed`: a poll stored it after this feature (AC-17);
    `later`: a later batch, not yet checked, stored it, so it counts in balances (AC-3) but
    has not yet arrived for the day count of `overtrading` (AC-11, spec 6.4)."""

    trade: ClosedTrade
    reviewed: bool = False
    later: bool = False

    @property
    def key(self) -> Key:
        """The match key of AC-11: symbol, side, volume, open time and open price."""
        t = self.trade
        return (t.symbol, t.side, t.volume, t.opened, t.open_price)


@dataclass(frozen=True)
class StoredPosition:
    """An open position of the stored states, with the update times of the first and last
    state that show it; `reviewed`: newly seen in a poll after this feature (AC-17); `later`:
    first seen by a later batch, not yet checked (as `StoredTrade.later`); `nth`: how many
    equal positions (same match key) its states list before it, so equal ones stay apart;
    `last`: the position as the last state that shows it gave it, `None` when as `position`;
    a stop loss or take profit there is not provided where equal positions leave it unknown
    (`last_stops`)."""

    position: Position
    first_seen: datetime
    last_seen: datetime
    reviewed: bool = False
    later: bool = False
    nth: int = 0
    last: Position | None = None

    @property
    def last_shown(self) -> Position:
        return self.position if self.last is None else self.last

    @property
    def key(self) -> Key:
        """The match key of AC-11."""
        p = self.position
        return (p.symbol, p.side, p.volume, p.opened, p.open_price)


Subject = StoredTrade | StoredPosition


def _closes(
    trades: Iterable[StoredTrade], positions: Sequence[StoredPosition]
) -> list[StoredTrade | None]:
    """Each position's closed trade, or `None`, in the order of `positions`: matched by the key
    of AC-11 one to one, so a position stands for at most one closed trade and equal positions
    are each one position. Of equal positions, the ones the states stopped showing first are
    matched first, to the trades closed first."""
    left: dict[Key, list[StoredTrade]] = {}

    def close(t: StoredTrade) -> tuple[bool, datetime]:
        return t.trade.closed is None, t.trade.closed or datetime.min

    for trade in sorted(trades, key=close):
        left.setdefault(trade.key, []).append(trade)
    found: list[StoredTrade | None] = [None] * len(positions)
    for i in sorted(range(len(positions)), key=lambda i: positions[i].last_seen):
        if queue := left.get(positions[i].key):
            found[i] = queue.pop(0)
    return found


@dataclass(frozen=True)
class AccountHistory:
    """Everything stored for one account; `balance` is the latest state's."""

    trades: tuple[StoredTrade, ...]
    positions: tuple[StoredPosition, ...]
    transfers: tuple[Transfer, ...]
    balance: Decimal | None


_STOPS = ("stop_loss", "take_profit")
_EPOCH = datetime.min  # a seen time where only the match key is wanted


def seen_stops(
    trades: Sequence[ClosedTrade], positions: Sequence[StoredPosition]
) -> list[ClosedTrade]:
    """Every stored closed trade of one account, in order, with its stop loss and take profit
    as the rules take them (A2-closed-trade-values AC-1–AC-4, each value on its own): a value
    other than 0 stays, as does one not provided; for a 0, the value its open position (matched
    by AC-11) last showed, or not provided when no position matches it or equal positions of
    its key were last seen with different values (spec 6.5)."""
    stored = [StoredTrade(t) for t in trades]
    own = {
        id(trade): position
        for position, trade in zip(positions, _closes(stored, positions), strict=True)
        if trade is not None
    }
    shown: dict[Key, dict[str, set[Decimal | None]]] = {}
    for position in positions:
        values = shown.setdefault(position.key, {name: set() for name in _STOPS})
        for name in _STOPS:
            values[name].add(getattr(position.last_shown, name))
    found: list[ClosedTrade] = []
    for trade in stored:
        changes: dict[str, Decimal | None] = {}
        for name in _STOPS:
            if getattr(trade.trade, name) != NONE:
                continue
            position = own.get(id(trade))
            if position is None or len(shown[trade.key][name]) > 1:
                changes[name] = None
            else:
                changes[name] = getattr(position.last_shown, name)
        found.append(replace(trade.trade, **changes) if changes else trade.trade)
    return found


def last_stops(
    states: Sequence[Sequence[Position]],
) -> dict[Key, dict[str, Decimal | None]]:
    """Of each match key, the stop loss and take profit its open positions were last seen with,
    out of the positions of every stored state, oldest first (A2-closed-trade-values AC-2): a
    position was last seen in a state after which its key is listed fewer times. Which of equal
    positions left there can't be told, so a value is not provided where such states list the
    key with different ones, also when one closed before the other (AC-4, spec 6.5, D-1)."""
    counts = [Counter(StoredPosition(p, _EPOCH, _EPOCH).key for p in state) for state in states]
    seen: dict[Key, dict[str, set[Decimal | None]]] = {}
    for i, state in enumerate(states):
        after = counts[i + 1] if i + 1 < len(states) else Counter()
        for position in state:
            key = StoredPosition(position, _EPOCH, _EPOCH).key
            if counts[i][key] > after[key]:
                values = seen.setdefault(key, {name: set() for name in _STOPS})
                for name in _STOPS:
                    values[name].add(getattr(position, name))
    return {
        key: {name: next(iter(v)) if len(v) == 1 else None for name, v in values.items()}
        for key, values in seen.items()
    }


def with_seen_stops(history: AccountHistory) -> AccountHistory:
    """The same history with each closed trade's stop loss and take profit by `seen_stops`."""
    trades = seen_stops([t.trade for t in history.trades], history.positions)
    return replace(
        history,
        trades=tuple(
            replace(stored, trade=trade)
            for stored, trade in zip(history.trades, trades, strict=True)
        ),
    )


@dataclass(frozen=True)
class DayClock:
    """The days of one account's times (AC-4): in the trader's profile zone when the broker
    zone is known, in broker time otherwise."""

    profile: tzinfo
    broker: tzinfo | None

    def local(self, moment: datetime) -> datetime:
        """A time as naive broker time, the frame of stored trade times; an aware time of an
        account without a broker zone is taken as UTC."""
        if moment.tzinfo is None:
            return moment
        return moment.astimezone(self.broker or UTC).replace(tzinfo=None)

    def day(self, moment: datetime) -> date:
        local = self.local(moment)
        if self.broker is None:
            return local.date()
        return local.replace(tzinfo=self.broker).astimezone(self.profile).date()

    def start(self, day: date) -> datetime:
        """The first moment of a day, as naive broker time."""
        if self.broker is None:
            return datetime.combine(day, time())
        start = datetime.combine(day, time(), self.profile)
        return start.astimezone(self.broker).replace(tzinfo=None)


@dataclass(frozen=True)
class Flag:
    """A broken rule (AC-15); `used` are the earlier trades the rule counted, `day` the day a
    day rule (`daily_loss`, `overtrading`) counted, else `None`."""

    rule: str
    severity: Severity
    threshold: Decimal | None
    measured: Decimal | None
    subject: Subject
    used: tuple[Subject, ...]
    day: date | None


@dataclass(frozen=True)
class Unchecked:
    """A rule not checked for a trade or position, and the value it lacked (AC-5)."""

    rule: str
    subject: Subject
    missing: str


@dataclass(frozen=True)
class Evaluation:
    """`due`: the days whose `overtrading` flag waits for a poll that brings a closed trade
    of that day (AC-11, spec 6.16), after this check."""

    flags: tuple[Flag, ...]
    unchecked: tuple[Unchecked, ...]
    due: tuple[date, ...] = ()


def evaluate(
    history: AccountHistory,
    settings: Mapping[str, Setting],
    days: DayClock,
    due: Collection[date] = (),
) -> Evaluation:
    """The flags and the unchecked rules of the reviewed trades and positions of one account;
    a rule the trader never set is on with its default (AC-18). `due` are the days an earlier
    check left waiting for a closed trade (`Evaluation.due`); a day this check's reviewed
    closed trades open on no longer waits, flagged or not."""
    facts = _Facts(history, days, due)
    flags: list[Flag] = []
    unchecked: list[Unchecked] = []
    brought = {
        days.day(o) for _, t in facts.reviewed_trades() if (o := facts.opened(t)) is not None
    }
    waiting = {day for day in due if day not in brought}
    for rule in RULES.values():
        setting = settings.get(rule.id, Setting(on=True, threshold=None))
        if not setting.on:
            continue
        threshold = rule.default if setting.threshold is None else setting.threshold
        for found in _CHECKS[rule.id](facts, threshold or NONE):
            if isinstance(found, _Due):
                waiting.add(found.day)
            elif isinstance(found, _Lack):
                unchecked.append(Unchecked(rule.id, found.subject, found.missing))
            else:
                flag = Flag(
                    rule.id, rule.severity, threshold, found.measured, found.subject,
                    found.used, found.day,
                )  # fmt: skip
                flags.append(flag)
    return Evaluation(tuple(flags), tuple(unchecked), tuple(sorted(waiting)))


def balance_at(
    balance: Decimal | None,
    trades: Iterable[ClosedTrade],
    transfers: Iterable[Transfer],
    moment: datetime,
    local: Callable[[datetime], datetime],
    *,
    at_too: bool = False,
) -> Decimal | None:
    """The balance at a moment (AC-3): the latest `balance` minus every trade closed and every
    transfer made after it (or at it, with `at_too`); `None` when one is not provided. `moment`
    is in the frame `local` brings the stored times to."""

    def later(when: datetime) -> bool:
        return when > moment or (at_too and when == moment)

    total = balance
    if total is None:
        return None
    for trade in trades:
        closed = None if trade.closed is None else local(trade.closed)
        net = net_result(trade)
        if closed is None or (later(closed) and net is None):
            return None
        if later(closed) and net is not None:
            total -= net
    for transfer in transfers:
        if transfer.at is None:
            return None  # it may be after the moment
        if later(local(transfer.at)):
            if transfer.amount is None:
                return None
            total -= transfer.amount
    return total


def net_result(trade: ClosedTrade) -> Decimal | None:
    """Profit plus commission, or the profit alone when it holds the commission; never the
    swap, which the profit holds (A2-closed-trade-values AC-7, D-3). `None` when a value it
    uses is not provided."""
    if trade.profit is None:
        return None
    if PROFIT_HAS_COMMISSION:
        return trade.profit
    if trade.commission is None:
        return None
    return trade.profit + trade.commission


def _result_fields() -> tuple[str, ...]:
    """The values `net_result` uses."""
    return ("profit",) if PROFIT_HAS_COMMISSION else ("profit", "commission")


def _losing(trade: ClosedTrade) -> bool:
    """A trade whose net result is not provided is never counted as losing; a rule that would
    need to know names itself not checked instead (AC-5)."""
    net = net_result(trade)
    return net is not None and net < 0


def _losing_or_unknown(trade: ClosedTrade) -> bool:
    net = net_result(trade)
    return net is None or net < 0


def _result_lacking(trade: StoredTrade) -> str:
    """The values of a trade's net result not provided (AC-1)."""
    return _lacking(trade.trade, *_result_fields()) or ""


_LABELS = {
    "symbol": "symbol",
    "side": "side",
    "volume": "volume",
    "opened": "open time",
    "closed": "close time",
    "open_price": "open price",
    "close_price": "close price",
    "stop_loss": "stop loss",
    "take_profit": "take profit",
    "profit": "profit",
    "commission": "commission",
    "swap": "swap",
}


def _lacking(record: ClosedTrade | Position, *fields: str) -> str | None:
    missing = [_LABELS[name] for name in fields if getattr(record, name) is None]
    return ", ".join(missing) or None


@dataclass(frozen=True)
class _Hit:
    subject: Subject
    measured: Decimal | None
    used: tuple[Subject, ...] = ()
    day: date | None = None


@dataclass(frozen=True)
class _Lack:
    subject: Subject
    missing: str


@dataclass(frozen=True)
class _Due:
    """A day whose `overtrading` flag waits for a closed trade (AC-11, spec 6.16)."""

    day: date


@dataclass(frozen=True)
class _Span:
    """When a trade was open: from its open up to, not including, its close (AC-12)."""

    subject: Subject
    opened: datetime
    ended: datetime


class _Facts:
    """One account's history in the broker-time frame of `DayClock.local`."""

    def __init__(self, history: AccountHistory, days: DayClock, due: Collection[date]) -> None:
        self.history = history
        self.days = days
        self.due = frozenset(due)
        self.trades = history.trades
        # A position with a matching closed trade is that trade (AC-11, AC-12, spec 6.16).
        closes = _closes(history.trades, history.positions)
        pairs = list(zip(history.positions, closes, strict=True))
        self.unmatched = tuple(p for p, t in pairs if t is None)
        self.own_close = {id(p): t for p, t in pairs if t is not None}

    def opened(self, subject: Subject) -> datetime | None:
        record = subject.trade if isinstance(subject, StoredTrade) else subject.position
        return None if record.opened is None else self.days.local(record.opened)

    def closed(self, trade: StoredTrade) -> datetime | None:
        closed = trade.trade.closed
        return None if closed is None else self.days.local(closed)

    def reviewed_trades(self) -> Iterator[tuple[int, StoredTrade]]:
        return ((i, t) for i, t in enumerate(self.trades) if t.reviewed)

    def reviewed(self) -> list[Subject]:
        subjects: list[Subject] = [t for t in self.trades if t.reviewed]
        return subjects + [p for p in self.history.positions if p.reviewed]

    def closed_by(self, moment: datetime, skip: int) -> list[StoredTrade]:
        """The trades, but the one at `skip`, closed at or before a moment, oldest first."""
        found = [
            (closed, t)
            for i, t in enumerate(self.trades)
            if i != skip and (closed := self.closed(t)) is not None and closed <= moment
        ]
        return [t for _, t in sorted(found, key=lambda pair: pair[0])]

    def balance(self, moment: datetime, *, at_too: bool = False) -> Decimal | None:
        return balance_at(
            self.history.balance,
            [t.trade for t in self.trades],
            self.history.transfers,
            moment,
            self.days.local,
            at_too=at_too,
        )

    def risk(self, trade: StoredTrade) -> tuple[Decimal | None, str | None]:
        """A trade's risk % (AC-2) or, when it has none, why: the value not provided, or
        `None` for a trade without a stop loss."""
        t = trade.trade
        if (missing := _lacking(t, "stop_loss")) is not None:
            return None, missing
        if t.stop_loss == NONE:
            return None, None
        if (missing := _lacking(t, "open_price", "side")) is not None:
            return None, missing
        assert t.stop_loss is not None and t.open_price is not None
        if t.side == "buy":
            on_losing_side = t.stop_loss < t.open_price
        else:
            on_losing_side = t.stop_loss > t.open_price
        if not on_losing_side:
            return NONE, None
        # the money of the price move: the profit without the swap, and without the commission
        # when the profit holds it (A2-closed-trade-values AC-8, spec 6.7)
        costs = ("swap", "commission") if PROFIT_HAS_COMMISSION else ("swap",)
        if (missing := _lacking(t, "close_price", "profit", *costs, "opened")) is not None:
            return None, missing
        assert t.close_price is not None and t.profit is not None and t.swap is not None
        move = t.profit - t.swap
        if PROFIT_HAS_COMMISSION:
            assert t.commission is not None
            move -= t.commission
        if t.close_price == t.open_price:
            return None, "close price equals open price"
        opened = self.opened(trade)
        assert opened is not None
        balance = self.balance(opened)
        if balance is None or balance <= 0:
            return None, "balance"
        per_unit = abs(move / (t.close_price - t.open_price))
        return abs(t.open_price - t.stop_loss) * per_unit / balance * 100, None


Found = _Hit | _Lack | _Due
Check = Callable[[_Facts, Decimal], Iterable[Found]]


def _minutes(later: datetime, earlier: datetime) -> Decimal:
    return Decimal(int((later - earlier).total_seconds())) / 60


def _no_stop_loss(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-6: a stop loss of none; a closed trade's as `with_seen_stops` gives it, so one
    removed after the last state that showed its position is not seen
    (A2-closed-trade-values 6.3)."""
    for subject in facts.reviewed():
        record = subject.trade if isinstance(subject, StoredTrade) else subject.position
        if record.stop_loss is None:
            yield _Lack(subject, "stop loss")
        elif record.stop_loss == NONE:
            yield _Hit(subject, None)


def _risk_per_trade(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-7; a trade without a stop loss has no risk, and `no_stop_loss` covers it."""
    for _, trade in facts.reviewed_trades():
        risk, missing = facts.risk(trade)
        if risk is None:
            if missing is not None:
                yield _Lack(trade, missing)
        elif risk > threshold:
            yield _Hit(trade, risk)


def _daily_loss(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-8: on the trade whose close made the day's loss pass the threshold, once per day.
    A rule not checked for a day is named once, on its first reviewed trade: a net result not
    provided that day leaves both the day's start balance and its loss unknown."""
    by_day: dict[date, list[tuple[datetime, StoredTrade]]] = {}
    for trade in facts.trades:
        closed = facts.closed(trade)
        if closed is None:
            if trade.reviewed:
                yield _Lack(trade, "close time")
            continue
        by_day.setdefault(facts.days.day(closed), []).append((closed, trade))
    for day in sorted(by_day):
        trades = [t for _, t in sorted(by_day[day], key=lambda pair: pair[0])]
        first = next((i for i, t in enumerate(trades) if t.reviewed), None)
        if first is None:
            continue
        unknown = next((i for i, t in enumerate(trades) if net_result(t.trade) is None), None)
        if unknown is not None:
            missing = _result_lacking(trades[unknown])
            if unknown < first:
                missing += " of an earlier trade that day"
            elif unknown > first:
                missing += " of a later trade that day"
            yield _Lack(trades[first], missing)
            continue
        start = facts.balance(facts.days.start(day), at_too=True)
        if start is None or start <= 0:
            yield _Lack(trades[first], "balance")
            continue
        total = NONE
        for i, trade in enumerate(trades):
            net = net_result(trade.trade)
            assert net is not None
            total += net
            if -total > start * threshold / 100:
                if trade.reviewed:
                    yield _Hit(trade, -total / start * 100, tuple(trades[:i]), day)
                break


def _revenge_entry(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-9: within the threshold after the latest losing trade closed, both ends included; a
    trade opened in the minute a loss closed opened after it (spec 6.3). Without a flag, a
    trade of unknown result closed within the threshold leaves the rule not checked (AC-5)."""
    for i, trade in facts.reviewed_trades():
        opened = facts.opened(trade)
        if opened is None:
            yield _Lack(trade, "open time")
            continue
        within = []
        for earlier in facts.closed_by(opened, skip=i):
            closed = facts.closed(earlier)
            assert closed is not None
            if _losing_or_unknown(earlier.trade) and _minutes(opened, closed) <= threshold:
                within.append((closed, earlier))
        losses = [(closed, t) for closed, t in within if _losing(t.trade)]
        if losses:
            closed, loss = losses[-1]
            yield _Hit(trade, _minutes(opened, closed), (loss,))
        elif within:
            yield _Lack(trade, f"{_result_lacking(within[-1][1])} of an earlier trade")


def _size_after_loss(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-10: against the reference loss, by risk %, else by volume on the same symbol. A
    reference loss that risked 0 counts as one whose risk % can't be computed. When the latest
    trade that may be the reference loss has an unknown result, the rule is not checked (AC-5);
    a trade opened after its close leaves no reference loss at all."""
    for i, trade in facts.reviewed_trades():
        opened = facts.opened(trade)
        if opened is None:
            yield _Lack(trade, "open time")
            continue
        losses = [t for t in facts.closed_by(opened, skip=i) if _losing_or_unknown(t.trade)]
        if not losses:
            continue
        loss = losses[-1]
        loss_closed = facts.closed(loss)
        assert loss_closed is not None
        others: list[Subject] = [t for j, t in enumerate(facts.trades) if j != i]
        others += facts.unmatched
        if any(
            other is not loss
            and (when := facts.opened(other)) is not None
            and loss_closed <= when < opened
            for other in others
        ):
            continue
        if not _losing(loss.trade):
            yield _Lack(trade, f"{_result_lacking(loss)} of an earlier trade")
            continue
        risk, missing = facts.risk(trade)
        loss_risk, loss_missing = facts.risk(loss)
        if risk is not None and loss_risk is not None and loss_risk > 0:
            if risk / loss_risk > threshold:
                yield _Hit(trade, risk / loss_risk, (loss,))
            continue
        t, ref = trade.trade, loss.trade
        if t.symbol is not None and t.symbol == ref.symbol:
            if t.volume is None or ref.volume is None or ref.volume <= 0:
                yield _Lack(trade, "volume")
            elif t.volume / ref.volume > threshold:
                yield _Hit(trade, t.volume / ref.volume, (loss,))
        elif missing is not None:
            yield _Lack(trade, missing)
        elif loss_missing is not None:
            yield _Lack(trade, f"{loss_missing} of the earlier losing trade")


def _overtrading(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-11, by arrival: the day's count before this poll is every item stored without it
    (no batch, or an earlier one), after it those plus this poll's; a later batch's items have
    not arrived yet. A position and its closed trade are one item, stored when the first of
    them was. When the count goes from at or under the threshold to above it, this poll's
    earliest-opened reviewed closed trade of the day carries the flag (spec 6.4), once per
    day (AC-16); a poll that brought only positions for the day leaves it due, and the next
    poll that brings a closed trade of the day carries it, if the day is still above the
    threshold (spec 6.16)."""
    trades = [t for t in facts.trades if not t.later]
    arrived = [p for p in facts.history.positions if not p.later]
    closes = _closes(trades, arrived)
    positions = [p for p, t in zip(arrived, closes, strict=True) if t is None]
    # Of one match key, the items stored earlier are as many as the larger of its earlier
    # trades and its earlier positions: a closed trade whose position was stored earlier is an
    # item stored earlier, and a position stands for one closed trade only
    old_trades = Counter(t.key for t in trades if not t.reviewed)
    old_positions = Counter(p.key for p in arrived if not p.reviewed)
    by_day: dict[date, list[tuple[datetime, Subject]]] = {}
    subjects: list[Subject] = [*trades, *positions]
    for subject in subjects:
        opened = facts.opened(subject)
        if opened is None:
            if isinstance(subject, StoredTrade) and subject.reviewed:
                yield _Lack(subject, "open time")
            continue
        by_day.setdefault(facts.days.day(opened), []).append((opened, subject))
    for day in sorted(by_day):
        that_day = [s for _, s in sorted(by_day[day], key=lambda pair: pair[0])]
        after = len(that_day)
        keys = {s.key for s in that_day}
        before = sum(max(old_trades[k], old_positions[k]) for k in keys)
        crossed = before <= threshold < after
        if not crossed and day not in facts.due:
            continue
        closed = [s for s in that_day if isinstance(s, StoredTrade) and s.reviewed]
        if not closed:
            if crossed:
                yield _Due(day)
            continue
        if after > threshold:
            first = closed[0]
            used = tuple(s for s in that_day if s is not first)
            yield _Hit(first, Decimal(after), used, day)


def _open_positions(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-12: positions open at a trade's open, counting it; a position with no matching
    closed trade is open until the last state that shows it (spec 6.17)."""
    spans: list[_Span] = []
    for trade in facts.trades:
        opened, closed = facts.opened(trade), facts.closed(trade)
        if opened is not None and closed is not None:
            spans.append(_Span(trade, opened, closed))
    for position in facts.unmatched:
        opened = facts.opened(position)
        if opened is not None:
            spans.append(_Span(position, opened, facts.days.local(position.last_seen)))
    for subject in facts.reviewed():
        opened = facts.opened(subject)
        if opened is None:
            yield _Lack(subject, "open time")
            continue
        own = facts.own_close.get(id(subject))  # a position's own closed trade
        overlapping = tuple(
            span.subject
            for span in spans
            if span.subject is not subject
            and span.subject is not own
            and span.opened <= opened < span.ended
        )
        if 1 + len(overlapping) > threshold:
            yield _Hit(subject, Decimal(1 + len(overlapping)), overlapping)


def _risk_reward(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-13: only with a stop loss and a take profit on opposite sides of the open price; a
    stop loss at or past it (spec 6.1) leaves the rule unchecked, with no flag."""
    for _, trade in facts.reviewed_trades():
        t = trade.trade
        if t.stop_loss == NONE or t.take_profit == NONE:
            continue
        if (missing := _lacking(t, "stop_loss", "take_profit", "open_price")) is not None:
            yield _Lack(trade, missing)
            continue
        assert t.stop_loss is not None and t.take_profit is not None
        assert t.open_price is not None
        reward, risk = t.take_profit - t.open_price, t.open_price - t.stop_loss
        if reward * risk <= 0:
            continue
        ratio = abs(reward) / abs(risk)
        if ratio < threshold:
            yield _Hit(trade, ratio)


def _losses_in_row(facts: _Facts, threshold: Decimal) -> Iterator[Found]:
    """AC-14: the losing trades closed last before its open the same day; a trade that is
    not losing, net 0 too (spec 6.6), ends the run. A trade of unknown result that, counted as
    losing, could make the run reach the threshold leaves the rule not checked (AC-5)."""
    for i, trade in facts.reviewed_trades():
        opened = facts.opened(trade)
        if opened is None:
            yield _Lack(trade, "open time")
            continue
        day = facts.days.day(opened)
        maybe: list[StoredTrade] = []  # the run, counting trades of unknown result as losing
        for earlier in reversed(facts.closed_by(opened, skip=i)):
            closed = facts.closed(earlier)
            assert closed is not None
            if facts.days.day(closed) != day or not _losing_or_unknown(earlier.trade):
                break
            maybe.append(earlier)
        unknown = next((n for n, t in enumerate(maybe) if not _losing(t.trade)), len(maybe))
        run = maybe[:unknown]
        if run and len(run) >= threshold:
            yield _Hit(trade, Decimal(len(run)), tuple(reversed(run)))
        elif unknown < len(maybe) and len(maybe) >= threshold:
            yield _Lack(trade, f"{_result_lacking(maybe[unknown])} of an earlier trade that day")


_CHECKS: dict[str, Check] = {
    "no_stop_loss": _no_stop_loss,
    "risk_per_trade": _risk_per_trade,
    "daily_loss": _daily_loss,
    "revenge_entry": _revenge_entry,
    "size_after_loss": _size_after_loss,
    "overtrading": _overtrading,
    "open_positions": _open_positions,
    "risk_reward": _risk_reward,
    "losses_in_row": _losses_in_row,
}
