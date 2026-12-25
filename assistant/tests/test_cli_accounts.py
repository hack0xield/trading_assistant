"""`asst account list` and `asst account probe` (`A0-account-source` AC-2, AC-5 to AC-15)."""

import io
from argparse import Namespace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from assistant.app.accounts import AccountSourceError
from assistant.domain.accounts import (
    AccountInfo,
    ClosedTrade,
    Position,
    SourceAccount,
    Transfer,
)
from assistant.entrypoints import account_cli
from assistant.entrypoints.cli import main
from assistant.entrypoints.settings import Settings

ENV = {"MYFXBOOK_EMAIL": "admin@example.test", "MYFXBOOK_PASSWORD": "secret-password"}


class FakeSource:
    def __init__(self, accounts=(), info=None, positions=(), history=(), error=None) -> None:
        self._accounts = list(accounts)
        self._info = info or AccountInfo()
        self._positions = list(positions)
        self._history = list(history)
        self._error = error
        self.range: tuple[datetime, datetime] | None = None

    def _check(self) -> None:
        if self._error:
            raise self._error

    def accounts(self):
        self._check()
        return self._accounts

    def info(self, account_id):
        self._check()
        return self._info

    def positions(self, account_id):
        return self._positions

    def history(self, account_id, start, end):
        self.range = (start, end)
        return self._history


class Factory:
    """`make_source` for a test: hands out one fake and records the zone it was given."""

    def __init__(self, source: FakeSource | None = None) -> None:
        self.source = source or FakeSource()
        self.calls: list[ZoneInfo | None] = []

    def __call__(self, settings, zone):
        self.calls.append(zone)
        return self.source


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ASST_TIMEZONE", raising=False)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def zones_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "account-time-zones.json"
    path.write_text('{"myfxbook": null}')
    monkeypatch.setattr(account_cli, "ZONES_FILE", path)
    return path


def run(capsys, factory: Factory, *argv: str) -> tuple[int, list[str], str]:
    code = main(["account", *argv], make_source=factory)
    captured = capsys.readouterr()
    return code, captured.out.splitlines(), captured.err


def test_acc_ac5_one_line_per_account(capsys: pytest.CaptureFixture[str]) -> None:
    accounts = [
        SourceAccount("11", "5001", "MetaQuotes-Demo", "First\x1b[2J one"),
        SourceAccount("12"),
    ]

    code, out, _ = run(capsys, Factory(FakeSource(accounts=accounts)), "list")

    assert code == 0
    assert out == [
        "id 11  login 5001  server MetaQuotes-Demo  name First[2J one",
        "id 12  login not provided  server not provided  name not provided",
    ]


def test_acc_ac6_no_account_is_said_with_myfxbook(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, Factory(), "list")

    assert (code, out) == (0, ["no account at Myfxbook for our login"])


def test_acc_ac7_ac8_ac9_ac12_the_probe_prints_the_account_positions_and_history(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, zones_file: Path
) -> None:
    monkeypatch.setenv("ASST_TIMEZONE", "Europe/Kyiv")
    source = FakeSource(
        info=AccountInfo("USD", 100, Decimal("1000"), Decimal("1005.456"),
                         datetime(2026, 1, 5, 10, 0, tzinfo=UTC)),
        positions=[
            Position("EURUSD", "buy", Decimal("0.10"), datetime(2026, 7, 1, 9, 0, tzinfo=UTC),
                     Decimal("1.08500"), Decimal("1.08000"), Decimal("1.09000"), Decimal("-0.5"),
                     Decimal("5")),
        ],
        history=[
            ClosedTrade("XAUUSD", "sell", Decimal("1"), datetime(2026, 1, 2, 8, 0),
                        datetime(2026, 1, 2, 9, 30), Decimal("2650.10"), Decimal("2640.00"),
                        Decimal("1010"), Decimal("-7"), Decimal("0")),
            Transfer("deposit", datetime(2026, 1, 1, 12, 0, tzinfo=UTC), Decimal("500")),
        ],
    )  # fmt: skip

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-31"
    )

    assert code == 0
    assert out == [
        "account 11 at Myfxbook",
        "currency: USD",
        "leverage: 1:100",
        "balance: 1000.00 USD",
        "equity: 1005.46 USD",
        "updated: 2026-01-05 12:00:00 +02:00",
        "open positions: 1",
        "  EURUSD buy  volume 0.10  opened 2026-07-01 12:00:00 +03:00  open price 1.08500  "
        "stop loss 1.08000  take profit 1.09000  swap -0.50 USD  profit 5.00 USD",
        "closed trades and transfers, 2026-01-01 to 2026-01-31 (not converted): 2",
        "  deposit  time 2026-01-01 14:00:00 +02:00  amount 500.00 USD",
        "  XAUUSD sell  volume 1  opened 2026-01-02 08:00:00 (not converted)  "
        "closed 2026-01-02 09:30:00 (not converted)  open price 2650.10  close price 2640.00  "
        "profit 1010.00 USD  commission -7.00 USD  swap 0.00 USD",
    ]


def test_acc_ac11_a_field_the_source_does_not_give_is_not_provided(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    source = FakeSource(
        positions=[Position()],
        history=[Transfer(at=datetime(2026, 1, 1, tzinfo=UTC))],
    )

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-01"
    )

    n = "not provided"
    assert code == 0
    assert out[1:] == [
        f"currency: {n}",
        f"leverage: {n}",
        f"balance: {n}",
        f"equity: {n}",
        f"updated: {n}",
        "open positions: 1",
        f"  symbol {n} side {n}  volume {n}  opened {n}  open price {n}  stop loss {n}  "
        f"take profit {n}  swap {n}  profit {n}",
        "closed trades and transfers, 2026-01-01 to 2026-01-01 (not converted): 1",
        f"  transfer of kind {n}  time 2026-01-01 00:00:00 +00:00  amount {n}",
    ]


@pytest.mark.parametrize(
    ("first", "last", "days"),
    [
        (None, None, (date(2026, 3, 1), date(2026, 3, 30))),
        (date(2026, 3, 29), None, (date(2026, 3, 29), date(2026, 3, 30))),
        (None, date(2026, 2, 28), (date(2026, 1, 30), date(2026, 2, 28))),
    ],
)
def test_acc_ac9_a_missing_end_of_the_range_is_filled_in(
    zones_file: Path, first: date | None, last: date | None, days: tuple[date, date]
) -> None:
    factory = Factory()
    args = Namespace(action="probe", account_id="11", first_day=first, last_day=last)

    code = account_cli.run(args, Settings.from_env(), factory, date(2026, 3, 30), io.StringIO())

    start, end = factory.source.range
    assert (code, start.date(), end.date()) == (0, *days)


def test_acc_a_range_that_ends_before_it_starts_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    factory = Factory()

    code, out, err = run(
        capsys, factory, "probe", "11", "--from", "2026-03-03", "--to", "2026-03-02"
    )

    assert (code, out, factory.calls) == (1, [], [])
    assert "--to" in err


@pytest.mark.parametrize("argv", [["list"], ["probe", "11"]])
@pytest.mark.parametrize("name", ["MYFXBOOK_EMAIL", "MYFXBOOK_PASSWORD"])
@pytest.mark.parametrize("absent", [False, True])
def test_acc_ac2_an_empty_or_absent_credential_is_named_and_no_source_is_built(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    name: str,
    absent: bool,
) -> None:
    if absent:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, "")
    factory = Factory()

    code, out, err = run(capsys, factory, *argv)

    assert (code, out, factory.calls) == (1, [], [])
    assert name in err


def test_acc_ac12_the_probe_converts_by_the_myfxbook_zone_of_the_file(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    zones_file.write_text('{"myfxbook": "Europe/Kyiv"}')
    factory = Factory()

    code, _, _ = run(capsys, factory, "probe", "11")

    assert (code, factory.calls) == (0, [ZoneInfo("Europe/Kyiv")])


def test_acc_ac12_the_list_needs_no_zone_file(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    zones_file.unlink()
    factory = Factory()

    code, _, _ = run(capsys, factory, "list")

    assert (code, factory.calls) == (0, [None])


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (AccountSourceError("refused", "Wrong\x07 password"),
         ["Myfxbook refused our credentials", "Wrong password"]),  # AC-13
        (AccountSourceError("unknown_account", "no such account"),
         ["Myfxbook does not hold account 11", "no such account"]),  # AC-14
        (AccountSourceError("unavailable", "no answer in 30 s"),
         ["Myfxbook is unavailable", "no answer in 30 s"]),  # AC-15
    ],
)  # fmt: skip
def test_acc_ac13_ac14_ac15_a_source_error_exits_1_with_its_message(
    capsys: pytest.CaptureFixture[str],
    zones_file: Path,
    error: AccountSourceError,
    words: list[str],
) -> None:
    code, out, err = run(capsys, Factory(FakeSource(error=error)), "probe", "11")

    assert (code, out) == (1, [])
    for word in words:
        assert word in err


@pytest.mark.parametrize(
    ("content", "wrong"),
    [
        (None, "cannot be read"),
        ("{", "not valid JSON"),
        ("{}", "no value for myfxbook"),
        ('{"myfxbook": "Mars/Base"}', "Mars/Base"),
        ('{"myfxbook": 2}', "myfxbook"),
    ],
)
def test_acc_a_zone_file_the_probe_cannot_use_is_refused_by_name(
    capsys: pytest.CaptureFixture[str], zones_file: Path, content: str | None, wrong: str
) -> None:
    if content is None:
        zones_file.unlink()
    else:
        zones_file.write_text(content)
    factory = Factory()

    code, out, err = run(capsys, factory, "probe", "11")

    assert (code, out, factory.calls) == (1, [], [])
    assert str(zones_file) in err and wrong in err


def test_acc_the_shipped_zone_file_loads() -> None:
    zone = account_cli.load_zone(account_cli.ZONES_FILE)

    assert zone is None or isinstance(zone, ZoneInfo)


def test_acc_ac9_the_heading_says_utc_while_the_file_holds_a_zone(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    zones_file.write_text('{"myfxbook": "Europe/Kyiv"}')
    source = FakeSource(history=[Transfer("deposit", datetime(2026, 1, 1, tzinfo=UTC))])

    code, out, _ = run(
        capsys, Factory(source), "probe", "11", "--from", "2026-01-01", "--to", "2026-01-01"
    )

    assert code == 0
    assert "closed trades and transfers, 2026-01-01 to 2026-01-01 (UTC): 1" in out


def test_acc_ac8_the_probe_prints_positions_in_open_time_order(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    source = FakeSource(
        positions=[
            Position("GBPUSD", opened=datetime(2026, 1, 3, tzinfo=UTC)),
            Position("EURUSD", opened=datetime(2026, 1, 1, tzinfo=UTC)),
            Position("USDJPY", opened=datetime(2026, 1, 2, tzinfo=UTC)),
        ]
    )

    code, out, _ = run(capsys, Factory(source), "probe", "11")

    shown = [line.split()[0] for line in out if line.startswith("  ")]
    assert (code, shown) == (0, ["EURUSD", "USDJPY", "GBPUSD"])


def test_acc_ac12_an_unknown_display_zone_shows_utc(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, zones_file: Path
) -> None:
    monkeypatch.setenv("ASST_TIMEZONE", "Mars/Base")
    source = FakeSource(info=AccountInfo(updated=datetime(2026, 1, 5, 10, 0, tzinfo=UTC)))

    code, out, _ = run(capsys, Factory(source), "probe", "11")

    assert code == 0
    assert "updated: 2026-01-05 10:00:00 +00:00" in out


CAP_LINE = "older entries in the range may be missing: Myfxbook returns only its last 50 entries"


@pytest.mark.parametrize(("entries", "shown"), [(50, True), (49, False)])
def test_acc_ac23_a_history_at_myfxbooks_cap_of_50_is_said(
    capsys: pytest.CaptureFixture[str], zones_file: Path, entries: int, shown: bool
) -> None:
    history = [
        Transfer("deposit", datetime(2026, 1, 1, 0, n, tzinfo=UTC), Decimal("1"))
        for n in range(entries)
    ]

    code, out, _ = run(
        capsys, Factory(FakeSource(history=history)), "probe", "11",
        "--from", "2026-01-01", "--to", "2026-01-01",
    )  # fmt: skip

    assert code == 0
    assert out.count(CAP_LINE) == shown
    if shown:
        assert out[-1] == CAP_LINE


def test_acc_ac23_the_cap_line_shows_when_the_range_keeps_fewer_than_50(
    capsys: pytest.CaptureFixture[str], zones_file: Path
) -> None:
    history = [
        Transfer("deposit", datetime(2025, 6, 1, 0, n, tzinfo=UTC), Decimal("1")) for n in range(49)
    ] + [Transfer("deposit", datetime(2026, 1, 1, tzinfo=UTC), Decimal("1"))]

    code, out, _ = run(
        capsys, Factory(FakeSource(history=history)), "probe", "11",
        "--from", "2026-01-01", "--to", "2026-01-01",
    )  # fmt: skip

    assert code == 0
    assert "closed trades and transfers, 2026-01-01 to 2026-01-01 (not converted): 1" in out
    assert out[-1] == CAP_LINE
