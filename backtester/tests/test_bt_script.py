"""`./bt.sh <target> <bt arguments>` against the fake `docker` (B1-walking-skeleton AC-43, 44)."""

from pathlib import Path

import pytest
from scripts import project_copy, run_script

pytestmark = pytest.mark.slow

ARGS = ("run", "strategies/sample_ma_cross/eurusd_h1.json", "--from", "2025-01-01")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("TZ", raising=False)
    monkeypatch.setenv("BT_LOCALTIME", str(tmp_path / "no-such-localtime"))
    return project_copy(tmp_path)


def zoneinfo_link(tmp_path: Path, zone: str) -> Path:
    """A link like /etc/localtime that points into a `zoneinfo` folder."""
    target = tmp_path / "usr/share/zoneinfo" / zone
    target.parent.mkdir(parents=True)
    target.write_text("TZif")
    link = tmp_path / "localtime"
    link.symlink_to(target)
    return link


def compose(project: Path, target: str, context: str, *rest: str) -> list[str]:
    env_file = str(project / f"deploy/targets/{target}.env")
    return ["docker", "--context", context, "compose", "--env-file", env_file, *rest]


# AC-43


def test_runs_bt_in_app_with_the_zone_from_tz(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TZ", "America/New_York")
    result, calls = run_script(project, "bt.sh", "server", *ARGS)
    assert result.returncode == 0, result.stderr
    argv = compose(
        project, "server", "server", "run", "--rm", "-e", "BT_TIMEZONE=America/New_York"
    ) + ["app", "bt", *ARGS]
    assert calls == [argv]
    assert result.stderr == "+ " + " ".join(argv) + "\n"


def test_zone_from_the_localtime_link(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BT_LOCALTIME", str(zoneinfo_link(tmp_path, "Europe/Kyiv")))
    result, calls = run_script(project, "bt.sh", "local", "mt5", "info")
    assert result.returncode == 0, result.stderr
    assert calls == [
        compose(project, "local", "default", "run", "--rm", "-e", "BT_TIMEZONE=Europe/Kyiv")
        + ["app", "bt", "mt5", "info"]
    ]


def test_tz_that_is_not_a_zone_name_falls_back_to_localtime(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TZ", ":/etc/localtime")
    monkeypatch.setenv("BT_LOCALTIME", str(zoneinfo_link(tmp_path, "Asia/Tokyo")))
    _result, calls = run_script(project, "bt.sh", "local", "mt5", "info")
    assert "BT_TIMEZONE=Asia/Tokyo" in calls[0]


@pytest.mark.parametrize("code", [1, 2, 143])
def test_exits_with_bts_exit_code(project: Path, code: int) -> None:
    scenario = [{"match": ["run", "--rm", "app", "bt"], "exit": code}]
    result, _calls = run_script(project, "bt.sh", "local", *ARGS, scenario=scenario)
    assert result.returncode == code


def test_missing_target_file_runs_no_docker(project: Path) -> None:
    result, calls = run_script(project, "bt.sh", "staging", *ARGS)
    assert result.returncode == 1
    assert "missing deploy/targets/staging.env" in result.stderr
    assert calls == []


# AC-44


def test_unknown_zone_says_so_and_runs_without_bt_timezone(project: Path) -> None:
    result, calls = run_script(project, "bt.sh", "local", *ARGS)
    assert result.returncode == 0, result.stderr
    assert result.stderr.splitlines()[0] == "local time zone unknown, showing UTC"
    assert calls == [compose(project, "local", "default", "run", "--rm", "app", "bt", *ARGS)]


def test_localtime_outside_zoneinfo_is_unknown(project: Path, tmp_path: Path, monkeypatch) -> None:
    plain = tmp_path / "localtime-copy"
    plain.write_text("TZif")
    monkeypatch.setenv("BT_LOCALTIME", str(plain))
    result, calls = run_script(project, "bt.sh", "local", *ARGS)
    assert "local time zone unknown, showing UTC" in result.stderr
    assert not any(arg.startswith("BT_TIMEZONE=") for arg in calls[0])


# B1-run-memory-warning AC-13


def test_exit_137_names_the_kill(project: Path) -> None:
    scenario = [{"match": ["run", "--rm", "app", "bt"], "exit": 137}]
    result, _calls = run_script(project, "bt.sh", "local", *ARGS, scenario=scenario)
    assert result.returncode == 137
    assert result.stderr.splitlines()[-1] == "bt was killed (exit 137): out of memory?"


def test_other_exit_codes_print_no_kill_line(project: Path) -> None:
    scenario = [{"match": ["run", "--rm", "app", "bt"], "exit": 1}]
    result, _calls = run_script(project, "bt.sh", "local", *ARGS, scenario=scenario)
    assert result.returncode == 1
    assert "killed" not in result.stderr
