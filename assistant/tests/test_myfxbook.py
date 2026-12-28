"""The Myfxbook adapter (`A0-account-source`), against made-up answers in the documented shapes."""

import json
import logging
import traceback
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from assistant.adapters.myfxbook import Myfxbook
from assistant.app.accounts import AccountSourceError, by_open_time, closed_on, day_range
from assistant.domain.accounts import (
    AccountInfo,
    ClosedTrade,
    Position,
    SourceAccount,
    Transfer,
)

DATA = Path(__file__).parent / "data" / "myfxbook"
EMAIL = "admin@example.test"
PASSWORD = "secret-password"
SESSION = "MadeUpSession123"
PATHS = {f"/api/{p.name}" for p in DATA.glob("*.json")}
NOW = datetime(2026, 3, 2, tzinfo=UTC)


def answer(method: str) -> dict:
    return json.loads((DATA / method).read_text())


def error(message: str) -> dict:
    return {"error": True, "message": message}


class Server:
    """Answers each method from `tests/data`, or in turn from what `queue` holds for it."""

    def __init__(self, **queue: list) -> None:
        self.queue = {f"{k.replace('_', '-')}.json": v for k, v in queue.items()}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        method = request.url.path.removeprefix("/api/")
        queued = self.queue.get(method)
        reply = queued.pop(0) if queued else answer(method)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply)

    @property
    def methods(self) -> list[str]:
        return [r.url.path.removeprefix("/api/").removesuffix(".json") for r in self.requests]


def source(server: Server, zone: str | None = None) -> Myfxbook:
    return Myfxbook(EMAIL, PASSWORD, zone and ZoneInfo(zone), httpx.MockTransport(server))


@dataclass
class Probe:
    info: AccountInfo
    positions: list[Position]
    history: list[ClosedTrade | Transfer]


def probe(myfxbook: Myfxbook, account_id: str, first_day: date, last_day: date) -> Probe:
    """The reads of `asst account probe`, in its order."""
    start, end = day_range(first_day, last_day)
    return Probe(
        myfxbook.info(account_id),
        by_open_time(myfxbook.positions(account_id)),
        closed_on(myfxbook.history(account_id, start, end), first_day, last_day),
    )


def test_accounts_come_with_the_login_and_server() -> None:
    assert source(Server()).accounts() == [
        SourceAccount("111", "500001", "Example Broker", "Made Up One"),
        SourceAccount("222", "500002", None, "Made Up Two"),
    ]


def test_a_probe_reads_every_field_in_four_get_requests() -> None:
    server = Server()

    result = probe(source(server), "111", date(2026, 2, 1), date(2026, 3, 2))

    assert result.info == AccountInfo(
        currency="USD",
        leverage=None,  # not among Myfxbook's fields
        balance=Decimal("10250.5"),
        equity=Decimal("10240.25"),
        updated=datetime(2026, 3, 2, 10, 14, tzinfo=UTC),  # Myfxbook's update time is UTC
    )
    assert result.positions == [
        Position(
            symbol="EURUSD",
            side="sell",
            volume=Decimal("0.10"),
            opened=datetime(2026, 3, 2, 9, 30),
            open_price=Decimal("1.0851"),
            stop_loss=Decimal("0"),  # sent as 0: none
            take_profit=Decimal("1.08"),
            swap=Decimal("-0.3"),
            profit=Decimal("-4.2"),
        )
    ]
    assert result.history == [
        Transfer("deposit", datetime(2026, 2, 27, 8, 0), Decimal("10000")),
        Transfer("withdrawal", datetime(2026, 2, 28, 9, 0), Decimal("-150.75")),
        ClosedTrade(
            symbol="GBPUSD",
            side="buy",
            volume=Decimal("0.04"),
            opened=datetime(2026, 3, 1, 14, 13),
            closed=datetime(2026, 3, 1, 15, 26),
            open_price=Decimal("1.2631"),
            close_price=Decimal("1.2734"),
            profit=Decimal("41.2"),
            commission=Decimal("-0.28"),
            swap=Decimal("-0.5"),
            stop_loss=Decimal("0"),  # sent as 0: none
            take_profit=Decimal("1.28"),
        ),
    ]
    assert server.methods == ["login", "get-my-accounts", "get-open-trades", "get-history"]
    assert all(r.method == "GET" and r.url.path in PATHS for r in server.requests)
    assert {r.url.host for r in server.requests} == {"www.myfxbook.com"}
    assert [r.url.params.get("session") for r in server.requests[1:]] == [SESSION] * 3
    assert server.requests[-1].url.params["id"] == "111"


def test_a_trade_time_is_converted_by_the_zone_when_one_is_known() -> None:
    converted = source(Server(), "Europe/Kyiv").positions("111")[0].opened

    assert converted == datetime(2026, 3, 2, 7, 30, tzinfo=UTC)
    assert source(Server()).positions("111")[0].opened == datetime(2026, 3, 2, 9, 30)


def test_the_update_time_is_utc_whatever_the_zone() -> None:
    for zone in (None, "Europe/Kyiv"):
        updated = source(Server(), zone).info("111").updated

        assert updated == datetime(2026, 3, 2, 10, 14, tzinfo=UTC)


def test_fields_the_answer_lacks_stay_none() -> None:
    server = Server(get_open_trades=[{"error": False, "openTrades": [{"symbol": "X"}]}])
    myfxbook = source(server)

    assert myfxbook.info("222") == AccountInfo()
    assert myfxbook.positions("222") == [Position(symbol="X")]


def test_a_size_in_units_is_not_a_volume() -> None:
    row = {"sizing": {"type": "units", "value": "1000"}}
    server = Server(get_open_trades=[{"error": False, "openTrades": [row]}])

    assert source(server).positions("111")[0].volume is None


def failure(server: Server, account_id: str = "111") -> AccountSourceError:
    with pytest.raises(AccountSourceError) as raised:
        probe(source(server), account_id, NOW.date(), NOW.date())
    return raised.value


def test_a_failed_login_is_refused() -> None:
    server = Server(login=[error("Wrong email/password.")])

    e = failure(server)

    assert (e.kind, e.detail) == ("refused", "Wrong email/password.")
    assert server.methods == ["login"]


def test_an_id_not_among_our_accounts_is_unknown_and_nothing_more_is_read() -> None:
    server = Server()

    assert failure(server, "999").kind == "unknown_account"
    assert server.methods == ["login", "get-my-accounts"]


def test_an_invalid_session_logs_in_again_once() -> None:
    server = Server(get_my_accounts=[error("Invalid session.")])

    assert len(source(server).accounts()) == 2
    assert server.methods == ["login", "get-my-accounts", "login", "get-my-accounts"]

    server = Server(get_my_accounts=[error("Invalid session.")] * 2)
    assert failure(server).kind == "unavailable"
    assert len(server.requests) == 4


@pytest.mark.parametrize(
    "reply",
    [
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("refused"),
        httpx.Response(503),
        httpx.Response(200, text="<html>"),
        {"error": False},
    ],
)
def test_no_usable_answer_is_unavailable(reply) -> None:
    assert failure(Server(get_my_accounts=[reply])).kind == "unavailable"


@pytest.mark.parametrize(
    "queue",
    [
        {"login": [httpx.ConnectError(f"cannot reach ?password={PASSWORD}")]},
        {"login": [httpx.Response(500, text=PASSWORD)]},
        {"login": [error(f"Wrong password {PASSWORD} for {EMAIL}\x1b[2J")]},
        {"get_history": [error(f"Bad request session={SESSION}")]},
        {"get_history": [httpx.ReadTimeout(f"?session={SESSION}")]},
    ],
)
def test_no_error_or_log_holds_the_password_or_the_session(queue, caplog) -> None:
    caplog.set_level(logging.DEBUG)

    e = failure(Server(**queue))

    shown = "".join(traceback.format_exception(e)) + e.detail + caplog.text
    assert PASSWORD not in shown
    assert SESSION not in shown
    assert EMAIL not in shown
    assert "\x1b" not in e.detail


@pytest.mark.parametrize("method", ["get_open_trades", "get_history"])
def test_an_invalid_account_answer_on_a_listed_id_is_unknown(method: str) -> None:
    server = Server(**{method: [error("Invalid account id.")]})

    e = failure(server, "111")

    assert (e.kind, e.detail) == ("unknown_account", "Invalid account id.")


def test_a_filled_order_gives_its_side_and_an_unknown_action_none() -> None:
    def row(action: str) -> dict:
        return {"openTime": "03/01/2026 14:13", "closeTime": "03/01/2026 15:26",
                "symbol": "EURUSD", "action": action}  # fmt: skip

    rows = [row("Buy Limit"), row("Sell Stop"), row("Credit")]
    server = Server(get_history=[{"error": False, "history": rows}])

    history = source(server).history("111", NOW, NOW)

    assert [type(entry) for entry in history] == [ClosedTrade] * 3
    assert [entry.side for entry in history] == ["buy", "sell", None]


def test_ac15_every_request_waits_30_s_at_most() -> None:
    server = Server()

    probe(source(server), "111", NOW.date(), NOW.date())

    limits = {"connect": 30, "read": 30, "write": 30, "pool": 30}
    assert [r.extensions["timeout"] for r in server.requests] == [limits] * 4


def test_dc_ac39_a_stop_loss_and_take_profit_are_read_with_0_as_none() -> None:
    def row(**prices) -> dict:
        return {"openTime": "03/01/2026 14:13", "closeTime": "03/01/2026 15:26",
                "symbol": "EURUSD", "action": "Buy", **prices}  # fmt: skip

    rows = [row(sl=1.05, tp=0), row()]
    server = Server(get_history=[{"error": False, "history": rows}])

    given, absent = source(server).history("111", NOW, NOW)

    assert (given.stop_loss, given.take_profit) == (Decimal("1.05"), Decimal("0"))
    assert (absent.stop_loss, absent.take_profit) == (None, None)
