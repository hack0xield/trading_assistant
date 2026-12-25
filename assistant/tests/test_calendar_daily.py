"""The service's daily calendar fetch (`A0-calendar` AC-5, AC-11)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from assistant.adapters.calendar import ForexFactory
from assistant.app.ports import CalendarState
from assistant.domain.calendar import SourceWeek
from assistant.entrypoints.calendar import fetch_daily, fetch_now
from assistant.entrypoints.settings import Settings

THIS_WEEK = (Path(__file__).parent / "data" / "calendar" / "ff_calendar_thisweek.json").read_bytes()
NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)  # inside the saved week
HOUR = timedelta(hours=1)


class Stop(Exception):
    pass


class MemoryStore:
    """What the fetch needs of the store, in memory: the loop reads it every 5 min of its clock."""

    def __init__(self) -> None:
        self.state = CalendarState(None, None)

    def replace_calendar(self, weeks: list[SourceWeek], fetched_at: datetime) -> None:
        self.state = CalendarState(fetched_at, weeks[-1].end)

    def calendar_state(self) -> CalendarState:
        return self.state


class Service:
    """`fetch_daily` on a clock that only its own sleeps move."""

    def __init__(self) -> None:
        self.store = MemoryStore()
        self.now = NOW
        self.status = 200
        self.fetches: list[datetime] = []  # when the service asked for the current week
        self.sleeps: list[float] = []
        self.at: dict[datetime, object] = {}  # something done from outside at that time

    def feed(self, request: httpx.Request) -> httpx.Response:
        if "nextweek" in request.url.path:
            return httpx.Response(404)
        self.fetches.append(self.now)
        return httpx.Response(self.status, content=THIS_WEEK)

    def source(self, settings: Settings) -> ForexFactory:
        return ForexFactory(transport=httpx.MockTransport(self.feed))

    def run(self, until: datetime, make_source=None) -> None:
        async def sleep(seconds: float) -> None:
            self.sleeps.append(seconds)
            self.now += timedelta(seconds=seconds)
            if outside := self.at.pop(self.now, None):
                outside()
            if self.now > until:
                raise Stop

        with pytest.raises(Stop):
            asyncio.run(
                fetch_daily(
                    self.store,
                    make_source or self.source,
                    Settings.from_env(),
                    lambda: self.now,
                    sleep,
                )
            )


@pytest.fixture
def service() -> Service:
    return Service()


def test_ac5_fetches_at_once_then_after_24_h_sleeping_at_most_5_min(service: Service) -> None:
    service.run(until=NOW + 25 * HOUR)

    assert service.fetches == [NOW, NOW + 24 * HOUR]
    assert max(service.sleeps) == 300
    assert service.store.calendar_state().fetched == NOW + 24 * HOUR


def test_ac5_a_fetch_made_outside_the_service_counts(service: Service) -> None:
    def cli_fetch() -> None:
        other = ForexFactory(transport=httpx.MockTransport(lambda r: service.feed(r)))
        fetch_now(other, service.store, service.now)
        service.fetches.pop()  # not the service's own

    service.at[NOW + HOUR] = cli_fetch

    service.run(until=NOW + 25 * HOUR)

    assert service.fetches == [NOW, NOW + 25 * HOUR]


def test_ac11_a_failed_fetch_is_logged_and_tried_again_after_1_h(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    service.status = 503

    with caplog.at_level(logging.INFO, logger="assistant"):
        service.run(until=NOW + 2 * HOUR)

    assert service.fetches == [NOW, NOW + HOUR, NOW + 2 * HOUR]
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 3
    assert "Forex Factory is unavailable" in errors[0]
    assert service.store.calendar_state().fetched is None


def test_an_unexpected_error_does_not_end_the_daily_fetch(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    calls = []

    def broken(settings: Settings) -> ForexFactory:
        calls.append(service.now)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return service.source(settings)

    service.run(until=NOW + 2 * HOUR, make_source=broken)

    assert calls == [NOW, NOW + HOUR]
    assert "boom" in caplog.text


class ClosingTransport(httpx.MockTransport):
    closed = False

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("status", [200, 503])
def test_each_daily_fetch_closes_the_sources_connections(service: Service, status: int) -> None:
    service.status = status
    opened: list[ClosingTransport] = []

    def source(settings: Settings) -> ForexFactory:
        opened.append(ClosingTransport(service.feed))
        return ForexFactory(transport=opened[-1])

    service.run(until=NOW + HOUR, make_source=source)

    assert opened
    assert all(t.closed for t in opened)
