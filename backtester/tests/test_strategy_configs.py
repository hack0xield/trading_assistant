"""Every file under `strategies/` is a valid config at `strategies/<type>/<name>.json`
(B1-strategy-sdk AC-7)."""

import json
from pathlib import Path

import pytest

from backtester.domain.strategy.config import config_file_problem
from backtester.domain.strategy.registry import STRATEGY_TYPES

PROJECT = Path(__file__).resolve().parent.parent
GOOD = {
    "type": "sample_ma_cross",
    "instruments": ["EURUSD"],
    "timeframes": ["H1"],
    "costs": {"spread_points": 10},
    "params": {},
}


def problems(root: Path) -> list[str]:
    """One line per bad file under `root/strategies`, naming it."""
    out = []
    for path in sorted((root / "strategies").rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            out.append(f"{rel}: not a readable JSON file: {e}")
            continue
        problem = config_file_problem(rel, data, STRATEGY_TYPES)
        if problem is not None:
            out.append(problem)
    return out


def test_every_committed_config_is_valid() -> None:
    assert problems(PROJECT) == []
    assert (PROJECT / "strategies" / "sample_ma_cross" / "eurusd_h1.json").is_file()


def put(root: Path, rel: str, data: object) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data))


@pytest.mark.parametrize(
    ("rel", "data", "expected"),
    [
        ("strategies/x.json", GOOD, "strategies/x.json: not at strategies/<type>/<name>.json"),
        (
            "strategies/sample_ma_cross/Bad.json",
            GOOD,
            "strategies/sample_ma_cross/Bad.json: not at strategies/<type>/<name>.json",
        ),
        (
            "strategies/sample_ma_cross/_x.json",
            GOOD,
            "strategies/sample_ma_cross/_x.json: not at",
        ),
        (
            "strategies/sample_ma_cross/a/b.json",
            GOOD,
            "strategies/sample_ma_cross/a/b.json: not at",
        ),
        ("strategies/sample_ma_cross/README.md", "# notes", "strategies/sample_ma_cross/README.md"),
        (
            "strategies/other/x.json",
            GOOD,
            "strategies/other/x.json: type sample_ma_cross is not its folder other",
        ),
        (
            "strategies/sample_ma_cross/x.json",
            GOOD | {"symbol": "EURUSD"},
            "strategies/sample_ma_cross/x.json: symbol: Extra inputs are not permitted",
        ),
        (
            "strategies/sample_ma_cross/x.json",
            GOOD | {"instruments": ["EURUSD", "GBPUSD"]},
            "strategies/sample_ma_cross/x.json: instruments: one instrument per run",
        ),
        (
            "strategies/sample_ma_cross/x.json",
            GOOD | {"timeframes": ["H1", "D1"]},
            "strategies/sample_ma_cross/x.json: timeframes: sample_ma_cross takes exactly 1",
        ),
        (
            "strategies/nope/x.json",
            GOOD | {"type": "nope"},
            "strategies/nope/x.json: unknown strategy type: nope",
        ),
        ("strategies/sample_ma_cross/x.json", "{", "strategies/sample_ma_cross/x.json: not a"),
    ],
)
def test_a_bad_file_is_named(tmp_path: Path, rel: str, data: object, expected: str) -> None:
    put(tmp_path, "strategies/sample_ma_cross/good_1.json", GOOD)
    put(tmp_path, rel, data)
    [problem] = problems(tmp_path)
    assert problem.startswith(expected), problem


def test_a_good_tree_has_no_problems(tmp_path: Path) -> None:
    put(tmp_path, "strategies/sample_ma_cross/eurusd_h1.json", GOOD)
    put(tmp_path, "strategies/sample_ma_cross/9x.json", GOOD)
    assert problems(tmp_path) == []
