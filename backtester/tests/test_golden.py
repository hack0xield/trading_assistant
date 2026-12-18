"""The golden case: `run_backtest` on fixed M1 bars and reference data, with no bridge
(B1-execution AC-49)."""

import bisect
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import golden
import pytest

from backtester.app.engine import ENGINE_VERSION
from backtester.domain.market.broker import iso_utc
from backtester.domain.strategy import registry
from backtester.domain.strategy.sample_ma_cross import SampleMaCross

CASE = golden.ROOT / "sample_ma_cross" / "case"
# trades, metrics and `case_outputs` of a type's golden case
CaseRun = Callable[[str], tuple[list[dict], dict, dict[str, list[dict]]]]


# B1-execution AC-44, D-8: with no stops and targets, `sample_ma_cross` gives the pre-change
# results; only a fill moves to the open of the first M1 bar at or after the H1 bar's open, which
# differs where that hour's first minutes have no M1 bar.

AC36_COLUMNS = (
    "direction",
    "entry_time",
    "entry_price",
    "exit_time",
    "exit_price",
    "volume",
    "points",
    "usd",
    "exit_reason",
)


def _first_m1_open_at_or_after(opens: list[str], time: str) -> str:
    return opens[bisect.bisect_left(opens, time)]


@pytest.mark.slow
def test_without_stops_the_results_equal_the_pre_change_code(tmp_path: Path) -> None:
    baseline = json.loads((CASE.parent / "pre_execution.json").read_text(encoding="utf-8"))
    config = json.loads((CASE / "config.json").read_text(encoding="utf-8"))
    config["params"].pop("stop_points", None)
    config["params"].pop("target_points", None)
    # ISO UTC strings of one format sort as times do.
    opens = sorted(iso_utc(b.time_utc) for b in golden._bars(CASE / "m1.parquet"))
    expected = []
    for row in baseline["trades"]:
        row = dict(row)
        row["entry_time"] = _first_m1_open_at_or_after(opens, row["entry_time"])
        if row["exit_reason"] != "end_of_run":
            row["exit_time"] = _first_m1_open_at_or_after(opens, row["exit_time"])
        expected.append(row)

    # The pre-change code charged no swap: a copy of the case whose specs row has swap mode 0
    # (B1-costs-margin plan 1.16). Only the baseline's columns and metric keys are compared.
    case = tmp_path / "case"
    shutil.copytree(CASE, case)
    broker = json.loads((case / "broker.json").read_text(encoding="utf-8"))
    swapped = json.dumps(broker).count('"swap_mode": 1')
    assert swapped >= 1
    text = json.dumps(broker).replace('"swap_mode": 1', '"swap_mode": 0')
    (case / "broker.json").write_text(text, encoding="utf-8")

    trades, metrics = golden.run_case(case, tmp_path / "out", config)

    assert [{c: t[c] for c in AC36_COLUMNS} for t in trades] == expected
    assert {k: v for k, v in metrics.items() if k in baseline["metrics"]} == baseline["metrics"]
    assert (metrics["commission_usd"], metrics["swap_usd"]) == (0.0, 0.0)


# B1-execution AC-45–AC-48, AC-50, D-10


@pytest.mark.slow
def test_every_registered_type_matches_its_golden_result() -> None:
    # Each case runs through `run_case`, whose `terminal_for` raises `TerminalBuilt`: a case that
    # matches ran without a terminal (AC-49).
    assert golden.problems(registry.REGISTERED, golden.ROOT) == []


def test_the_sample_case_exits_by_stop_loss_and_take_profit() -> None:
    config = json.loads((CASE / "config.json").read_text(encoding="utf-8"))
    assert config["timeframes"] == ["H1"]
    assert config["params"]["stop_points"] > 0 and config["params"]["target_points"] > 0
    version = registry.STRATEGY_TYPES["sample_ma_cross"].version
    folder = CASE.parent / f"v{version}" / f"engine-{ENGINE_VERSION}"
    rows = json.loads((folder / "trades.json").read_text(encoding="utf-8"))
    reasons = {r["exit_reason"] for r in rows}
    assert {"stop_loss", "take_profit"} <= reasons


class Probe(SampleMaCross):
    """A test type: `sample_ma_cross` under another ID and version."""

    type_id = "golden_probe"
    version = 3


TYPES = (Probe,)
COMMAND = "uv run python tests/golden.py write golden_probe"


def result_folder(root: Path, engine: str = ENGINE_VERSION) -> Path:
    """Where `golden.write` puts the probe's v3 result on `engine`."""
    return root / "golden_probe" / "v3" / f"engine-{engine}"


def probe_case(root: Path) -> Path:
    """`root/golden_probe/case` with the sample case's bars and broker data."""
    case = root / "golden_probe" / "case"
    case.mkdir(parents=True)
    for name in ("m1.parquet", "broker.json"):
        shutil.copy(CASE / name, case / name)
    config = json.loads((CASE / "config.json").read_text(encoding="utf-8"))
    (case / "config.json").write_text(json.dumps(config | {"type": "golden_probe"}))
    return case


@pytest.fixture(scope="module")
def written(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A root with the probe's case and its v3 result written by `golden.write`."""
    root = tmp_path_factory.mktemp("golden")
    probe_case(root)
    golden.write("golden_probe", root, TYPES)
    return root


def copy_root(written: Path, tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(written, root)
    return root


def test_a_type_without_a_case_is_named(tmp_path: Path) -> None:
    assert golden.problems(TYPES, tmp_path) == [
        f"no golden case for golden_probe: {tmp_path}/golden_probe/case"
    ]


@pytest.mark.parametrize("missing", ["m1.parquet", "config.json", "broker.json"])
def test_a_case_missing_a_file_is_named(tmp_path: Path, missing: str) -> None:
    (probe_case(tmp_path) / missing).unlink()
    assert golden.problems(TYPES, tmp_path) == [
        f"no golden case for golden_probe: {tmp_path}/golden_probe/case"
    ]


def test_a_case_over_2_mb_of_bars_is_named(tmp_path: Path) -> None:
    case = probe_case(tmp_path)
    with (case / "m1.parquet").open("ab") as f:
        f.write(b"\0" * 2_000_001)
    assert golden.problems(TYPES, tmp_path) == [
        f"no golden case for golden_probe: {tmp_path}/golden_probe/case"
    ]


def test_a_version_without_a_result_says_how_to_write_it(tmp_path: Path) -> None:
    probe_case(tmp_path)
    assert golden.problems(TYPES, tmp_path) == [
        f"no golden result for golden_probe v3 on engine {ENGINE_VERSION}; write it with {COMMAND}"
    ]


@pytest.mark.slow
def test_a_written_result_has_no_problems(written: Path) -> None:
    assert sorted(p.name for p in result_folder(written).iterdir()) == [
        "metrics.json",
        "trades.json",
    ]
    assert golden.problems(TYPES, written) == []


@pytest.mark.slow
def test_writing_a_version_that_has_a_result_is_refused(written: Path, tmp_path: Path) -> None:
    root = copy_root(written, tmp_path)
    before = (result_folder(root) / "trades.json").read_bytes()
    refused = (
        rf"^golden_probe v3 already has a golden result on engine {ENGINE_VERSION}; "
        r"raise a version$"
    )
    with pytest.raises(golden.GoldenExists, match=refused):
        golden.write("golden_probe", root, TYPES)
    assert (result_folder(root) / "trades.json").read_bytes() == before


# B1-costs-margin AC-24, AC-25: one expected result per type version and engine version


@pytest.mark.slow
def test_a_result_of_another_engine_is_kept_and_never_compared(
    written: Path, tmp_path: Path
) -> None:
    root = copy_root(written, tmp_path)
    old = result_folder(root, "1")
    old.mkdir()
    (old / "trades.json").write_text("[]")  # would differ from any run
    (old / "metrics.json").write_text("{}")
    assert golden.problems(TYPES, root) == []
    assert golden.problems(TYPES, root, engine="1") != []


@pytest.mark.slow
def test_a_new_engine_has_no_result_and_the_message_names_it(written: Path, tmp_path: Path) -> None:
    root = copy_root(written, tmp_path)
    assert golden.problems(TYPES, root, engine="9") == [
        "no golden result for golden_probe v3 on engine 9; "
        "write it with uv run python tests/golden.py write golden_probe"
    ]


@pytest.mark.slow
def test_writing_on_a_new_engine_keeps_the_other_engines_result(
    written: Path, tmp_path: Path
) -> None:
    root = copy_root(written, tmp_path)
    before = (result_folder(root) / "trades.json").read_bytes()
    folder = golden.write("golden_probe", root, TYPES, engine="9")
    assert folder == result_folder(root, "9")
    assert sorted(p.name for p in folder.iterdir()) == ["metrics.json", "trades.json"]
    assert (result_folder(root) / "trades.json").read_bytes() == before
    assert golden.problems(TYPES, root, engine="9") == []
    with pytest.raises(golden.GoldenExists, match="on engine 9; raise a version$"):
        golden.write("golden_probe", root, TYPES, engine="9")


def _edit(root: Path, name: str, change) -> None:  # noqa: ANN001
    path = result_folder(root) / name
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data))


@pytest.mark.slow
def test_the_first_differing_trade_is_named(written: Path, tmp_path: Path) -> None:
    root = copy_root(written, tmp_path)
    got = json.loads((result_folder(root) / "trades.json").read_text())[1]["exit_price"]

    def change(rows: list[dict]) -> None:
        rows[1]["exit_price"] = 9.5
        rows[2]["exit_price"] = 9.5

    _edit(root, "trades.json", change)
    # Trades counted from 1: the row at index 1 is trade 2.
    assert golden.problems(TYPES, root) == [
        f"golden golden_probe v3: trade 2 exit_price expected 9.5, got {json.dumps(got)}"
    ]


@pytest.mark.slow
def test_a_missing_trade_is_named_by_the_count(written: Path, tmp_path: Path) -> None:
    root = copy_root(written, tmp_path)
    n = len(json.loads((result_folder(root) / "trades.json").read_text()))
    _edit(root, "trades.json", lambda rows: rows.pop())
    assert golden.problems(TYPES, root) == [
        f"golden golden_probe v3: trade count expected {n - 1}, got {n}"
    ]


@pytest.mark.slow
def test_a_differing_metric_is_named(written: Path, tmp_path: Path) -> None:
    root = copy_root(written, tmp_path)
    got = json.loads((result_folder(root) / "metrics.json").read_text())["net_usd"]
    _edit(root, "metrics.json", lambda m: m.update(net_usd=1.5))
    assert golden.problems(TYPES, root) == [
        f"golden golden_probe v3: metric net_usd expected 1.5, got {json.dumps(got)}"
    ]


@pytest.mark.slow
def test_the_write_command_refuses_an_existing_version_with_exit_1() -> None:
    # The script's own registry has sample_ma_cross v1, whose result is committed; checked first so
    # that this test can never write it.
    version = registry.STRATEGY_TYPES["sample_ma_cross"].version
    assert (CASE.parent / f"v{version}" / f"engine-{ENGINE_VERSION}" / "trades.json").is_file()
    done = subprocess.run(
        [sys.executable, str(Path(golden.__file__)), "write", "sample_ma_cross"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1
    assert done.stderr.strip() == (
        f"sample_ma_cross v1 already has a golden result on engine {ENGINE_VERSION}; "
        "raise a version"
    )


# B1-mz-e50-core AC-40: real EURUSD M1 bars in the case, a period in its config, a `global` dataset

MZ_CASE = golden.ROOT / "margin_zone_e50" / "case"


def test_the_margin_zone_case_is_small_and_names_its_data() -> None:
    config = json.loads((MZ_CASE / "config.json").read_text(encoding="utf-8"))
    broker = json.loads((MZ_CASE / "broker.json").read_text(encoding="utf-8"))
    assert (MZ_CASE / "m1.parquet").stat().st_size <= golden.MAX_BARS_BYTES
    assert config["type"] == "margin_zone_e50" and config["timeframes"] == ["M1", "H4"]
    assert config["period"] == {"from": "2022-02-02", "to": "2022-04-29"}  # three UTC months
    assert set(broker["datasets"]) == {"instrument_specs", "trading_calendar", "cme_margins"}
    assert {r["product"] for r in broker["datasets"]["cme_margins"]["rows"]} == {"EC"}
    # 17:00 America/Chicago: 22:00Z in summer time, 23:00Z in winter time (D-4)
    margins = {r["valid_from"]: r["margin"] for r in broker["datasets"]["cme_margins"]["rows"]}
    assert margins["2022-07-15T22:00:00.000000Z"] == 2650.0
    assert margins["2020-09-30T22:00:00.000000Z"] == 2500.0
    assert margins["2021-01-14T23:00:00.000000Z"] == 2000.0


def test_the_margin_zone_case_gives_trades() -> None:
    version = registry.STRATEGY_TYPES["margin_zone_e50"].version
    folder = MZ_CASE.parent / f"v{version}" / f"engine-{ENGINE_VERSION}"
    rows = json.loads((folder / "trades.json").read_text(encoding="utf-8"))
    assert len(rows) >= 1
    assert json.loads((folder / "metrics.json").read_text(encoding="utf-8"))["trades"] == len(rows)


@pytest.mark.slow
def test_the_harness_reads_the_months_the_period_touches(tmp_path: Path) -> None:
    # The case holds 2022-02 to 2022-04; a period reaching into 2022-05 needs a month it lacks,
    # so the run would ask the terminal, which the harness refuses.
    config = json.loads((MZ_CASE / "config.json").read_text(encoding="utf-8"))
    config["period"] = {"from": "2022-04-02", "to": "2022-05-10"}
    with pytest.raises(golden.TerminalBuilt):
        golden.run_case(MZ_CASE, tmp_path, config)
    config["period"] = {"from": "2022-03-02", "to": "2022-03-30"}
    trades, metrics = golden.run_case(MZ_CASE, tmp_path, config)
    assert metrics["trades"] == len(trades)  # one month of the case's bars is enough to run


# B1-mz-e50-chain AC-3: with `chain` off, version 1's output of the golden case stays as it was.

V1_PARAMS = {"take_profit": "mz0", "early_exit": True}
V1_TABLE_HASHES = {
    "orders": "fb5c638cf95bc8e9afb33fe83b76052bad9487fb80e4d174a4af98ca5295d420",
    "signals": "00a0c03f8da11295cb0bf73f751a297fa5353725bc89749f5f9985e5bee3d3f6",
    "elements": "d30a7bca3006f28ddee68514b110abf3e76b72e19b6403f41ff8d1b3a58a8bc2",
}


def _hash(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


@pytest.mark.slow
def test_chain_off_gives_the_version_1_result(tmp_path: Path) -> None:
    case = golden.ROOT / "margin_zone_e50" / "case"
    config = json.loads((case / "config.json").read_text(encoding="utf-8"))
    config["params"] = dict(V1_PARAMS)
    trades, metrics = golden.run_case(case, tmp_path, config)
    folder = case.parent / "v1" / "engine-4"
    expected = (
        json.loads((folder / "trades.json").read_text(encoding="utf-8")),
        json.loads((folder / "metrics.json").read_text(encoding="utf-8")),
    )
    assert golden._difference(expected, (trades, metrics)) is None
    outputs = golden.case_outputs(tmp_path)
    assert {name: _hash(rows) for name, rows in outputs.items()} == V1_TABLE_HASHES


# B1-mz-e50-chain AC-1, AC-21: version 2, and the case (chain on) makes chain zones.


@pytest.fixture(scope="module")
def case_run(
    tmp_path_factory: pytest.TempPathFactory,
) -> CaseRun:
    """A type's golden case run once per module with its own config: trades, metrics and
    `case_outputs`. Read only."""
    runs: dict[str, tuple[list[dict], dict, dict[str, list[dict]]]] = {}

    def run(type_id: str) -> tuple[list[dict], dict, dict[str, list[dict]]]:
        if type_id not in runs:
            out = tmp_path_factory.mktemp(type_id)
            trades, metrics = golden.run_case(golden.ROOT / type_id / "case", out)
            runs[type_id] = (trades, metrics, golden.case_outputs(out))
        return runs[type_id]

    return run


@pytest.mark.slow
def test_version_2_is_registered_and_the_case_makes_a_chain_zone(case_run: CaseRun) -> None:
    assert registry.STRATEGY_TYPES["margin_zone_e50"].version == 2
    trades, _, outputs = case_run("margin_zone_e50")
    signals = outputs["signals"]
    # Trades have no chain columns (D-7): a chain trade enters at a `chain cross` signal's time.
    crosses = {s["time"] for s in signals if s["name"] == "chain cross"}
    chain = [t for t in trades if t["entry_time"] in crosses]
    assert any(t["exit_reason"] == "take_profit" for t in chain)
    assert any(t["exit_reason"] == "stop_loss" for t in chain)
    assert any(s["name"] == "chain zone" and s["text"].startswith("depth 2, ") for s in signals)


# B1-independent-positions AC-2, D-6: a netting run gives the files it gave before the spec.
# `tests/data/pre_hedging/<type>/` holds each case's `orders` and `signals` rows as the code
# before the spec wrote them; its trades and metrics are the golden results above.

PRE_HEDGING = Path(__file__).parent / "data" / "pre_hedging"
# The types that existed before the spec; a type added later (`bt new-type`) has no snapshot.
# `atr_zone_e50`'s snapshot: `test_vd_ac4_version_2_with_the_defaults_trades_as_version_1`.
PRE_SPEC_TYPES = ("margin_zone_e50", "sample_ma_cross")


@pytest.mark.slow
@pytest.mark.parametrize("type_id", PRE_SPEC_TYPES)
def test_ip_ac2_the_pre_spec_columns_of_orders_and_signals_are_unchanged(
    type_id: str,
    case_run: CaseRun,
) -> None:
    fresh = case_run(type_id)[2]
    for name in ("orders", "signals"):
        want = json.loads((PRE_HEDGING / type_id / f"{name}.json").read_text(encoding="utf-8"))
        assert want, f"{type_id} {name}: no rows to compare"
        got = [{c: row.get(c) for c in want[0]} for row in fresh[name]]
        assert got == want, f"{type_id} {name}"
    assert ENGINE_VERSION == "4"


# B1-atr-zone-e50-variant-d AC-4, D-5: with `max_positions` 1 and `skip_anchor_updates` 0, version
# 2 trades as version 1 did; only signal texts, the Anchor marker text and tags differ.

UPDATE = re.compile(r" u\d+(?=:| |$)")


def _without_updates(rows: list[dict]) -> list[dict]:
    return [
        {**row, "text": UPDATE.sub("", row["text"]) if row["text"] else row["text"]} for row in rows
    ]


def _without_tag(rows: list[dict]) -> list[dict]:
    return [golden._without_null_new({k: v for k, v in row.items() if k != "tag"}) for row in rows]


@pytest.mark.slow
def test_vd_ac4_version_2_with_the_defaults_trades_as_version_1(case_run: CaseRun) -> None:
    # Also B1-independent-positions AC-2 for `atr_zone_e50`: its pre-spec orders and signals.
    trades, metrics, fresh = case_run("atr_zone_e50")
    v1 = golden.ROOT / "atr_zone_e50" / "v1" / "engine-4"
    want_trades = json.loads((v1 / "trades.json").read_text(encoding="utf-8"))
    want_metrics = json.loads((v1 / "metrics.json").read_text(encoding="utf-8"))
    assert trades, "the case makes no trade"
    assert all(t["tag"] for t in trades)
    assert _without_tag(trades) == _without_tag(want_trades)
    assert metrics == want_metrics
    for name in ("orders", "signals"):
        want = json.loads((PRE_HEDGING / "atr_zone_e50" / f"{name}.json").read_text("utf-8"))
        got = [{c: row.get(c) for c in want[0]} for row in fresh[name]]
        if name == "signals":
            got = _without_updates(got)
        assert got == want, name
