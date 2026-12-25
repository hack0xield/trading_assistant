"""The Forex Factory feed adapter (`A0-calendar`), over saved answers. `..._dst_handmade.json`
is made up: the saved week has no release in US daylight saving time."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app.calendar import CalendarError, fetch_calendar

DATA = Path(__file__).parent / "data" / "calendar"
THIS_WEEK = (DATA / "ff_calendar_thisweek.json").read_bytes()
NOT_PUBLISHED = (DATA / "ff_calendar_nextweek_404.html").read_bytes()
NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
DENIED = (
    b"<html><h1>Request Denied</h1>You've exceeded the limit for Calendar Export requests.</html>"
)


def source(reply: httpx.Response | Exception) -> ForexFactory:
    def answer(request: httpx.Request) -> httpx.Response:
        if isinstance(reply, Exception):
            raise reply
        return reply

    return ForexFactory(transport=httpx.MockTransport(answer))


def ok(content: bytes) -> ForexFactory:
    return source(httpx.Response(200, content=content))


def event(**fields: object) -> bytes:
    raw = {
        "title": "CPI m/m",
        "country": "USD",
        "date": "2026-12-23T08:30:00-05:00",
        "impact": "High",
        "forecast": "",
        "previous": "",
    }
    return json.dumps([raw | fields]).encode()


def test_current_week_holds_every_event_of_the_source_week() -> None:
    week = ok(THIS_WEEK).current_week()

    assert len(week.events) == 16
    # Sunday 00:00 New York time to the next one (spec 6.11)
    assert week.start == datetime(2026, 12, 20, 5, tzinfo=UTC)
    assert week.end == datetime(2026, 12, 27, 5, tzinfo=UTC)
    gdp = next(e for e in week.events if e.title == "GDP m/m")
    assert (gdp.day, gdp.currency, gdp.impact) == (date(2026, 12, 23), "CAD", "high")
    assert (gdp.forecast, gdp.previous, gdp.mark) == ("0.2%", "-0.3%", None)
    speech = next(e for e in week.events if e.title == "BOJ Gov Ueda Speaks")
    assert speech.at == datetime(2026, 12, 24, 3, 44, tzinfo=UTC)
    assert speech.day == date(2026, 12, 23)
    assert (speech.forecast, speech.previous) == (None, None)


def test_holiday_is_all_day_on_the_source_date() -> None:
    holidays = [e for e in ok(THIS_WEEK).current_week().events if e.impact == "holiday"]

    assert len(holidays) == 7
    assert all(e.at is None and e.mark == "all_day" for e in holidays)
    assert holidays[1].day == date(2026, 12, 24)


@pytest.mark.parametrize(
    ("file", "utc"),
    [
        ("ff_calendar_dst_handmade.json", datetime(2026, 10, 2, 12, 30, tzinfo=UTC)),
        ("ff_calendar_thisweek.json", datetime(2026, 12, 23, 13, 30, tzinfo=UTC)),
    ],
)
def test_release_at_0830_new_york_follows_daylight_saving(file: str, utc: datetime) -> None:
    events = ok((DATA / file).read_bytes()).current_week().events

    usd = [e for e in events if e.currency == "USD" and e.impact == "high"]
    assert usd[0].at == utc


def test_next_week_is_read_from_its_own_file_and_is_none_when_not_published() -> None:
    paths = []

    def answer(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if "nextweek" in request.url.path:
            return httpx.Response(404, content=NOT_PUBLISHED)
        return httpx.Response(200, content=THIS_WEEK)

    feed = ForexFactory(transport=httpx.MockTransport(answer))
    feed.current_week()

    assert feed.next_week() is None
    assert paths == ["/ff_calendar_thisweek.json", "/ff_calendar_nextweek.json"]


def test_published_next_week_is_returned() -> None:
    week = ok(event(date="2026-12-29T08:30:00-05:00")).next_week()

    assert week is not None
    assert (week.start.date(), week.end.date()) == (date(2026, 12, 27), date(2027, 1, 3))


@pytest.mark.parametrize("read", ["current_week", "next_week"])
@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        (httpx.ReadTimeout("slow"), "unavailable"),
        (httpx.ConnectError("down"), "unavailable"),
        (httpx.Response(500), "unavailable"),
        (httpx.Response(403), "refused"),
        (httpx.Response(429), "rate_limited"),
        (httpx.Response(200, content=DENIED), "rate_limited"),
        (httpx.Response(404, content=DENIED), "rate_limited"),
        (httpx.Response(200, content=b"<html>maintenance</html>"), "unparseable"),
        (httpx.Response(200, content=b'{"events": []}'), "unparseable"),
        (httpx.Response(200, content=b"[1]"), "unparseable"),
        (httpx.Response(200, content=event(date="soon")), "unparseable"),
        (httpx.Response(200, content=event(date="2026-12-23")), "unparseable"),
        (httpx.Response(200, content=event(title=None)), "unparseable"),
        (httpx.Response(200, content=event(forecast=1)), "unparseable"),
        (httpx.Response(200, content=b"[]"), "empty"),
    ],
)
def test_each_failure_has_its_kind(read: str, reply: httpx.Response | Exception, kind: str) -> None:
    with pytest.raises(CalendarError) as caught:
        getattr(source(reply), read)()

    assert caught.value.kind == kind


def test_current_week_not_found_is_a_failure() -> None:
    with pytest.raises(CalendarError) as caught:
        source(httpx.Response(404, content=NOT_PUBLISHED)).current_week()

    assert caught.value.kind == "unavailable"


def test_a_title_with_the_rate_limit_words_parses_as_a_week() -> None:
    title = "Request Denied: exceeded the limit for Calendar Export"

    week = ok(event(title=title)).current_week()

    assert [e.title for e in week.events] == [title]


def test_an_event_after_saturday_extends_the_week_past_its_day(tmp_path: Path) -> None:
    rows = [
        ("CPI m/m", "USD", "High", "2026-12-23T08:30:00-05:00"),
        ("GDP q/q", "JPY", "High", "2026-12-27T18:50:00-05:00"),
        ("Bank Holiday", "NZD", "Holiday", "2026-12-28T02:00:00-05:00"),
    ]
    keys = ("title", "country", "impact", "date")
    content = json.dumps([dict(zip(keys, row, strict=True)) for row in rows]).encode()

    week = ok(content).current_week()

    assert week.start == datetime(2026, 12, 20, 5, tzinfo=UTC)
    # The holiday is on Monday the 28th: the week ends after it, not on Sunday the 27th
    assert week.end == datetime(2026, 12, 29, 5, tzinfo=UTC)
    holiday = next(e for e in week.events if e.mark == "all_day")
    assert holiday.day == date(2026, 12, 28)

    store = Store.open(tmp_path / "db.sqlite3")
    for _ in range(2):
        fetch_calendar(ok(content).current_week(), None, store, NOW)

    stored = store.calendar_events(week.start - timedelta(days=7), week.end + timedelta(days=7))
    assert sorted(e.title for e in stored) == ["Bank Holiday", "CPI m/m", "GDP q/q"]


def test_requests_time_out_after_30_s() -> None:
    timeouts = []

    def answer(request: httpx.Request) -> httpx.Response:
        timeouts.append(request.extensions["timeout"])
        return httpx.Response(200, content=THIS_WEEK)

    ForexFactory(transport=httpx.MockTransport(answer)).current_week()

    assert timeouts == [dict.fromkeys(("connect", "read", "write", "pool"), 30)]


class ClosingTransport(httpx.MockTransport):
    closed = False

    def close(self) -> None:
        self.closed = True


def test_the_client_closes_its_connections_after_a_with_block() -> None:
    transport = ClosingTransport(lambda request: httpx.Response(200, content=THIS_WEEK))

    with ForexFactory(transport=transport) as feed:
        feed.current_week()
        assert not transport.closed

    assert transport.closed
