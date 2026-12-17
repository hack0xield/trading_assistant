"""`run_summary` and `config_diff` with hand values (B4-api AC-9–AC-11, AC-15, 6.5, 6.6)."""

from backtester.domain.runs.summary import METRIC_KEYS, config_diff, run_mode, run_summary

RUN = "01JFZ0000000000000000000AB"


def record(**extra: object) -> dict:
    rec = {
        "run_id": RUN,
        "created_utc": "2026-12-07T10:00:00Z",
        "strategy": {"type": "margin_zone_e50", "version": 1, "name": "eurusd_c"},
        "instrument": {"symbol": "EURUSD"},
        "timeframe": "M1",
        "period": {"from": "2024-01-02", "to": "2024-12-31"},
        "requester": "tg-1001",
        "config": {
            "type": "margin_zone_e50",
            "timeframes": ["M1", "H4"],
            "params": {"take_profit": "mz0", "depth": 2},
        },
    }
    return rec | extra


METRICS = {
    "trades": 7, "wins": 4, "win_rate": 4 / 7, "net_usd": 123.456789, "profit_factor": 1.75,
    "avg_r": 0.3333333, "expectancy_usd": 17.636684, "max_drawdown_usd": 210.5,
    "max_drawdown_pct": 0.21, "max_consecutive_losses": 2, "net_points": 99.0,
}  # fmt: skip


def test_a_summary_holds_every_key_with_stored_values_unrounded() -> None:
    quality = {"short_history": {"accepted": True, "history_start_utc": "x"}}
    body = run_summary(RUN, record(), METRICS, quality, 3, "rare", "https://bt.example/runs/X")
    assert body == {
        "run_id": RUN,
        "link": "https://bt.example/runs/X",
        "type": "margin_zone_e50",
        "strategy": "eurusd_c",
        "symbol": "EURUSD",
        "timeframes": ["M1", "H4"],
        "from": "2024-01-02",
        "to": "2024-12-31",
        "requester": "tg-1001",
        "created_utc": "2026-12-07T10:00:00Z",
        "mode": "backtest",
        "status": "done",
        "tier": "rare",
        "metrics": {
            "trades": 7, "win_rate": 4 / 7, "net_usd": 123.456789, "profit_factor": 1.75,
            "avg_r": 0.3333333, "expectancy_usd": 17.636684, "max_drawdown_usd": 210.5,
            "max_drawdown_pct": 0.21, "max_consecutive_losses": 2,
            "max_open_positions": None, "peak_open_risk_usd": None,
        },
        "warnings": 3,
        "short_history": True,
        "params": {"take_profit": "mz0", "depth": 2},
    }  # fmt: skip


def test_an_old_run_gets_nulls_its_one_timeframe_and_the_dash_name() -> None:
    old = record(config={"type": "sample_ma_cross", "params": {"fast": 2}})
    old["strategy"] = {"type": "sample_ma_cross", "version": "1"}
    del old["requester"]
    metrics = {"trades": 2, "wins": 1, "win_rate": 0.5, "net_usd": 50.0, "max_drawdown_usd": 9.0}
    body = run_summary(RUN, old, metrics, None, 0, "untested", None)
    assert body["timeframes"] == ["M1"]
    assert body["requester"] is None
    assert body["strategy"] == "-"
    assert body["short_history"] is False
    assert body["link"] is None
    assert body["metrics"] == {
        "trades": 2, "win_rate": 0.5, "net_usd": 50.0, "profit_factor": None, "avg_r": None,
        "expectancy_usd": None, "max_drawdown_usd": 9.0, "max_drawdown_pct": None,
        "max_consecutive_losses": None, "max_open_positions": None, "peak_open_risk_usd": None,
    }  # fmt: skip
    assert len(METRIC_KEYS) == 11


def test_short_history_is_false_without_an_accepted_entry() -> None:
    for quality in ({}, {"short_history": None}, {"short_history": {"accepted": False}}):
        body = run_summary(RUN, record(), METRICS, quality, 0, "rare", None)
        assert body["short_history"] is False


def test_mode_and_status_fall_back_to_a_stored_backtest() -> None:
    assert run_mode(record()) == "backtest"
    assert run_mode(record(mode="live")) == "live"
    body = run_summary(RUN, record(mode="live", status="running"), METRICS, None, 0, "rare", None)
    assert (body["mode"], body["status"]) == ("live", "running")


def test_config_diff_lists_differing_dotted_keys_with_null_for_a_missing_one() -> None:
    a = {"type": "t", "instruments": ["EURUSD"], "risk": {"volume": 1.0},
         "params": {"fast": 10, "slow": 30, "exit": {"tp": "mz0"}}}  # fmt: skip
    b = {"type": "t", "instruments": ["EURUSD"], "risk": {"volume": 2.0},
         "params": {"fast": 10, "slow": 40, "exit": {"tp": "mz0", "sl": 5}}}  # fmt: skip
    c = {"type": "t", "instruments": ["GBPUSD"], "risk": {"volume": 1.0},
         "params": {"fast": 10, "slow": 30, "exit": {"tp": "mz0"}}}  # fmt: skip
    assert config_diff([a, b, c]) == {
        "instruments": [["EURUSD"], ["EURUSD"], ["GBPUSD"]],
        "params.exit.sl": [None, 5, None],
        "params.slow": [30, 40, 30],
        "risk.volume": [1.0, 2.0, 1.0],
    }


def test_config_diff_of_two_types_shows_type_and_keeps_json_kinds_apart() -> None:
    a = {"type": "sample_ma_cross", "params": {"on": True, "n": 1}}
    b = {"type": "margin_zone_e50", "params": {"on": 1, "n": 1}}
    assert config_diff([a, b]) == {
        "params.on": [True, 1],
        "type": ["sample_ma_cross", "margin_zone_e50"],
    }


def test_config_diff_of_equal_configs_is_empty() -> None:
    a = {"type": "t", "params": {"fast": 10}}
    assert config_diff([a, dict(a)]) == {}


def test_ip_ac31_a_hedging_runs_summary_holds_its_two_position_metrics() -> None:
    metrics = METRICS | {"max_open_positions": 3, "peak_open_risk_usd": 41.5}
    body = run_summary(RUN, record(), metrics, {}, 0, "rare", None)
    assert body["metrics"]["max_open_positions"] == 3
    assert body["metrics"]["peak_open_risk_usd"] == 41.5
