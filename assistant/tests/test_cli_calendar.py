"""`asst calendar fetch` and `asst calendar list` (`A0-calendar` AC-13 to AC-18)."""

import argparse
import io
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.entrypoints import calendar as calendar_cli
from assistant.entrypoints.cli import main
from assistant.entrypoints.settings import Settings

DATA = Path(__file__).parent / "data" / "calendar"
THIS_WEEK = (DATA / "ff_calendar_thisweek.json").read_bytes()
NOT_PUBLISHED = (DATA / "ff_calendar_nextweek_404.html").read_bytes()


class Feed:
    def __init__(self) -> None:
        self.current = httpx.Response(200, content=THIS_WEEK)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if "nextweek" in request.url.path:
            return httpx.Response(404, content=NOT_PUBLISHED)
        return self.current

    def make(self, settings: Settings) -> ForexFactory:
        return ForexFactory(transport=httpx.MockTransport(self))


@pytest.fixture
def feed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Feed:
    monkeypatch.setenv("ASSISTANT_DB", str(tmp_path / "db.sqlite3"))
    monkeypatch.setenv("ASST_TIMEZONE", "Europe/Kyiv")
    return Feed()


@pytest.fixture
def asst(feed: Feed, capsys: pytest.CaptureFixture[str]):
    def run(*argv: str) -> tuple[int, str, str]:
        code = main(["calendar", *argv], make_calendar=feed.make)
        out, err = capsys.readouterr()
        return code, out, err

    return run


WEEK = ("--from", "2026-12-20", "--to", "2026-12-26")


def test_fetch_prints_the_range_and_count_in_the_callers_zone(asst) -> None:
    code, out, _ = asst("fetch")

    assert code == 0
    assert out == (
        "calendar fetched from Forex Factory: 2026-12-20 07:00:00 +02:00 to "
        "2026-12-27 07:00:00 +02:00, 16 events stored\n"
    )


def test_every_request_goes_to_the_source(asst, feed: Feed) -> None:
    asst("fetch")
    asst("list", *WEEK)

    assert [r.url.host for r in feed.requests] == ["nfs.faireconomy.media"] * 2


def test_list_prints_the_range_oldest_first(asst) -> None:
    asst("fetch")

    code, out, _ = asst("list", "--from", "2026-12-23", "--to", "2026-12-24")

    lines = out.splitlines()
    assert code == 0
    assert lines[0] == (
        "2026-12-23 15:30:00 +02:00  CAD  high  GDP m/m  forecast 0.2%  previous -0.3%"
    )
    # 22:44 in New York on the 23rd is the 24th in Kyiv; all-day events come first on a day
    assert lines[-3:] == [
        "2026-12-24 all day  EUR  holiday  German Bank Holiday  forecast none  previous none",
        "2026-12-24 all day  NZD  holiday  Bank Holiday  forecast none  previous none",
        "2026-12-24 05:44:00 +02:00  JPY  high  BOJ Gov Ueda Speaks  forecast none  previous none",
    ]
    assert len(lines) == 7


def test_list_shows_utc_for_an_unknown_zone(asst, monkeypatch: pytest.MonkeyPatch) -> None:
    asst("fetch")
    monkeypatch.setenv("ASST_TIMEZONE", "Nowhere/Town")

    _, out, _ = asst("list", *WEEK, "--impact", "high")

    assert out.splitlines()[0].startswith("2026-12-23 13:30:00 +00:00  CAD")


def test_list_filters_by_impact(asst) -> None:
    asst("fetch")

    _, out, _ = asst("list", *WEEK, "--impact", "high")

    assert [line.split("  ")[2] for line in out.splitlines()] == ["high"] * 3


def test_list_covers_today_and_six_days_by_default(feed: Feed) -> None:
    now = datetime(2026, 12, 17, 22, 30, tzinfo=UTC)  # the 18th in Kyiv: up to the 24th
    settings = Settings.from_env()

    def run(action: str) -> list[str]:
        out = io.StringIO()
        args = argparse.Namespace(action=action, first_day=None, last_day=None, impact=None)
        code = calendar_cli.run(args, settings, feed.make, settings.db_path, now, out)
        assert code == 0
        return out.getvalue().splitlines()

    run("fetch")
    lines = run("list")

    assert lines[-1].startswith("2026-12-24 05:44:00")
    assert len(lines) == 11


def test_list_takes_the_missing_end_six_days_from_the_given_one(asst) -> None:
    asst("fetch")

    _, from_only, _ = asst("list", "--from", "2026-12-19")
    _, to_only, _ = asst("list", "--to", "2026-12-27")

    assert from_only.splitlines()[-1].startswith("2026-12-25 all day")
    assert to_only.splitlines()[0].startswith("2026-12-21")


@pytest.mark.parametrize(
    ("argv", "option"),
    [
        (("--from", "2026-12-24", "--to", "2026-12-23"), "--to is before --from"),
        (("--from", "24.12.2026"), "--from"),
        (("--to", "2026-13-01"), "--to"),
        (("--to", "2026-W52-5"), "--to"),
        (("--to", "9999-12-31"), "--to"),
    ],
)
def test_list_rejects_a_bad_range_naming_the_option(asst, argv: tuple, option: str) -> None:
    code, out, err = asst("list", *argv)

    assert (code, out) == (1, "")
    assert option in err


def test_list_says_when_nothing_is_stored(asst) -> None:
    code, out, _ = asst("list", *WEEK)

    assert code == 0
    assert out == ("no event stored from 2026-12-20 to 2026-12-26; last successful fetch: none\n")


def test_list_of_an_empty_range_names_the_last_fetch(asst) -> None:
    asst("fetch")

    code, out, _ = asst("list", "--from", "2027-01-10")

    assert code == 0
    assert out.startswith(
        "no event stored from 2027-01-10 to 2027-01-16; last successful fetch: 20"
    )
    assert out.rstrip().endswith(("+02:00", "+03:00"))


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        (httpx.Response(500), "unavailable"),
        (httpx.Response(403), "refused"),
        (httpx.Response(429), "rate-limited"),
        (httpx.Response(200, content=b"<html>"), "unparseable"),
        (httpx.Response(200, content=b"[]"), "empty"),
    ],
)
def test_failed_fetch_names_source_and_error_and_changes_nothing(
    asst, feed: Feed, reply: httpx.Response, words: str
) -> None:
    asst("fetch")
    _, before, _ = asst("list", *WEEK)
    feed.current = reply

    code, out, err = asst("fetch")

    assert (code, out) == (1, "")
    assert err.startswith("asst: Forex Factory") and words in err
    assert asst("list", *WEEK)[1] == before


def test_failed_next_week_is_logged_and_the_fetch_succeeds(
    feed: Feed, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if "nextweek" in request.url.path:
            return httpx.Response(500)
        return feed.current

    caplog.set_level("INFO")
    make = lambda settings: ForexFactory(transport=httpx.MockTransport(answer))  # noqa: E731

    assert main(["calendar", "fetch"], make_calendar=make) == 0

    assert "16 events" in caplog.text
    assert "next week" in caplog.text and "Forex Factory" in caplog.text
    assert "HTTP 500" in caplog.text


def test_list_shows_a_tentative_event_by_its_date_and_mark(asst, tmp_path: Path) -> None:
    sunday = datetime(2026, 12, 20, 5, tzinfo=UTC)
    tentative = CalendarEvent(
        date(2026, 12, 23), None, "tentative", "GBP", "medium", "MPC Member Speaks", None, None
    )
    Store.open(tmp_path / "db.sqlite3").replace_calendar(
        [SourceWeek(sunday, sunday + timedelta(days=7), [tentative])], sunday
    )

    code, out, _ = asst("list", *WEEK)

    assert code == 0
    assert out == (
        "2026-12-23 tentative  GBP  medium  MPC Member Speaks  forecast none  previous none\n"
    )


class ClosingTransport(httpx.MockTransport):
    closed = False

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("reply", [THIS_WEEK, b"[]"])
def test_fetch_closes_the_sources_connections(feed: Feed, reply: bytes) -> None:
    feed.current = httpx.Response(200, content=reply)
    transport = ClosingTransport(feed)

    main(["calendar", "fetch"], make_calendar=lambda _: ForexFactory(transport=transport))

    assert transport.closed
