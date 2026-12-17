"""The summary's `since` object of B3-live-launcher (AC-36, AC-37, AC-38, D-3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from api_server import api_client
from test_api_live_view import POSITION, index_row
from test_api_runs import METRICS, record

from backtester.adapters.storage.run_files import LiveRunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.runs.log import LogRow, back_row, is_lost, lost_row, run_row
from backtester.domain.strategy.signals import Signal

T = datetime(2025, 3, 3, 9, tzinfo=UTC)
LIVE = "01JFZ0000000000000000000S1"
SIGNAL = "01JFZ0000000000000000000S2"
BACKTEST = "01JFZ0000000000000000000S3"


def at(minutes: int) -> datetime:
    return T + timedelta(minutes=minutes)


def iso(minutes: int) -> str:
    return f"{at(minutes):%Y-%m-%dT%H:%M:%SZ}"


def trade(exit_minute: int, usd: float) -> Trade:
    return Trade(1, at(exit_minute - 5), 1.1, at(exit_minute), 1.101, 1.0, 10.0, usd, "signal")


def store(files: LiveRunFiles, run_id: str, mode: str, position: dict | None) -> dict:
    body = record(run_id) | {"mode": mode, "status": "running"}
    body["live"] = {
        "warmup_from": "2025-02-01", "started_utc": iso(0), "ended_utc": None, "ended": None,
        "error": None, "magic": 7, "position": position,
    }  # fmt: skip
    files.create(run_id, body)
    reject = OrderEvent(1, at(12), "rejected", "market", "buy", 1.0, reason="no money")
    filled = OrderEvent(2, at(30), "filled", "market", "buy", 1.0, fill_price=1.1)
    log = [
        run_row(at(0), "started"),
        lost_row(at(10), "no answer"),
        back_row(at(14), 4),
        lost_row(at(40), "no answer"),
        LogRow(at(41), "warning", "execution", "MT5 has not answered for 60 s", None, None, None),
    ]
    files.update(
        run_id, record=body, metrics=METRICS,
        trades=[trade(10, 10.004), trade(20, -3.0), trade(30, 5.1)], bars={}, elements=[],
        orders=[reject, filled, OrderEvent(3, at(50), "rejected", "market", "sell", 1.0)],
        signals=[Signal(at(5), "buy"), Signal(at(25), "sell"), Signal(at(35), "buy")],
        equity=[], log=log,
    )  # fmt: skip
    return body


def test_ac_36_ac_37_ac_38_since_counts_what_came_after_it(tmp_path: Path) -> None:
    runs, db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
    runs.mkdir()
    files, index = LiveRunFiles(runs), SqliteRunIndex(db)
    for run_id, mode, position in ((LIVE, "live", POSITION), (SIGNAL, "signal", None)):
        index.add(index_row(run_id, store(files, run_id, mode, position)))
    index.add(index_row(BACKTEST, {"status": "done"}))
    index.close()
    (runs / BACKTEST).mkdir()
    client = api_client(runs_dir=runs, db_path=db)

    def since(run_id: str, minutes: int) -> dict:
        r = client.get(f"/api/v1/runs/{run_id}/summary", params={"since": iso(minutes)})
        assert r.status_code == 200, r.text
        return r.json()["since"]

    # AC-36: strictly after `from`: the trade closed at minute 20 and later, one rejection and
    # one outage
    got = since(LIVE, 15)
    assert got == {
        "from": iso(15), "trades": 2, "net_usd": 2.1, "position": POSITION, 
            "open_positions": None, "signals": 2,
        "orders_rejected": 1, "outages": 1,
    }  # fmt: skip
    assert since(SIGNAL, 15)["position"] is None
    assert since(LIVE, 20)["trades"] == 1  # a trade exiting at `from` is not after it

    # AC-38: before the run's start the whole run counts, after its newest record nothing
    assert since(LIVE, -60) == {
        "from": iso(-60), "trades": 3, "net_usd": 12.1, "position": POSITION, 
            "open_positions": None, "signals": 3,
        "orders_rejected": 2, "outages": 2,
    }  # fmt: skip
    assert since(LIVE, 120) == {
        "from": iso(120), "trades": 0, "net_usd": 0, "position": POSITION, 
            "open_positions": None, "signals": 0,
        "orders_rejected": 0, "outages": 0,
    }  # fmt: skip

    # AC-37: without `since` the field is null
    body = client.get(f"/api/v1/runs/{LIVE}/summary").json()
    assert "since" in body and body["since"] is None


def test_ac_36_a_lost_row_is_the_run_source_with_the_lost_wording() -> None:
    assert is_lost(lost_row(T, "x"))
    assert not is_lost(back_row(T, 3))
    assert not is_lost(
        LogRow(T, "warning", "execution", lost_row(T, "x").message, None, None, None)
    )
