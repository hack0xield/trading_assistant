"""The job child: one job's run, started by the worker as
`python -m backtester.entrypoints.job_run <job_id> <run_id>` (B4-jobs AC-8, AC-10–AC-12, AC-20,
AC-29, plan 1.4; B4-launcher AC-22, AC-23, AC-27).

It writes one JSON object per line on stdout: `{"progress": <line>}`, `{"loaded": true}` once the
bars are loaded, then one outcome, `{"done": <run_id>, "reused": <bool>}` or
`{"failed": <error_code>, "error": <text>, "available_from": <day or null>}`. Anything else the
run prints goes to stderr. A run error the outcome does not cover ends the process with a
traceback, which the worker reports as `crashed`.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TextIO

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.app.backtest import FILL_MODEL, Replay, RunRequest, RunResult, ShortHistory
from backtester.app.engine import ENGINE_VERSION
from backtester.domain.runs.budget import too_large_text
from backtester.domain.runs.record import pins_from_record, version_changes
from backtester.domain.strategy.config import ConfigError, UnknownType, parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints import cli_data, run_exec


class TooLarge(Exception):
    """The run's estimate is above `RUN_MEMORY_MIB` (AC-20)."""


def memory_limit() -> int | None:
    """`RUN_MEMORY_MIB`; the worker refuses to start without a good one (AC-22)."""
    value = os.environ.get("RUN_MEMORY_MIB") or ""
    return int(value) if re.fullmatch(r"[1-9][0-9]*", value) else None


def reuse_from(
    index_path: Path, runs_root: Path, replay_of: str | None = None
) -> Callable[[list[str]], str | None]:
    """The newest indexed run whose `record_sha256` is a candidate and whose folder exists
    (AC-29); for a replay job only a replay of the same run (B3-drift-check AC-17)."""

    def reuse(shas: list[str]) -> str | None:
        index = SqliteRunIndex(index_path)
        try:
            ids = (
                index.with_records(shas)
                if replay_of is None
                else index.with_replays(replay_of, shas)
            )
        finally:
            index.close()
        return next((i for i in ids if (runs_root / i).is_dir()), None)

    return reuse


def _request(job_id: str) -> RunRequest:
    jobs = SqliteJobs(run_exec.db_path())
    try:
        job = jobs.get(job_id)
    finally:
        jobs.close()
    if job is None:
        raise ConfigError("job", f"no job {job_id}")
    parsed = parse_config(job.config, STRATEGY_TYPES)
    login, server = cli_data.account_from_env()
    rerun: dict = {}
    if job.rerun_of is not None:
        rerun = _rerun_facts(job.rerun_of, job.overrides, parsed.strategy.version)
    replay = None
    if job.replay is not None:
        replay = Replay(
            job.replay["run_id"],
            datetime.fromisoformat(job.replay["start_utc"]),
            datetime.fromisoformat(job.replay["cutoff_utc"]),
        )
    return RunRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        date.fromisoformat(job.from_day),
        date.fromisoformat(job.to_day),
        job.seed,
        login,
        server,
        job.accept_short_history,
        name=job.name,
        requester=job.requester,
        origin=job.origin,
        replay=replay,
        **rerun,
    )


def _rerun_facts(run_id: str, overrides: dict | None, strategy_version: object) -> dict:
    """`RunRequest` fields of a rerun job, as `bt rerun` sets them: the versions the run read,
    read when the job starts (plan 1.7), and the `warning:` lines for versions that changed. An
    overridden `datasets` keeps the month pins and drops the dataset pins (AC-23)."""
    reader = RunReader(run_exec.env_path("BT_RUNS_DIR", "runs"))
    try:
        record = reader.record(run_id)
    except (OSError, ValueError) as e:
        raise ConfigError("rerun_of", f"run {run_id} is gone or unreadable: {e}") from e
    pins = pins_from_record(record)
    if overrides is not None and "datasets" in overrides:
        pins = replace(pins, datasets={})
    current = {
        "engine_version": ENGINE_VERSION,
        "strategy_version": strategy_version,
        "fill_model_version": FILL_MODEL["version"],
        "app_version": os.environ.get("APP_VERSION") or "dev",
    }
    return {
        "rerun_of": run_id,
        "pins": pins,
        "warnings": tuple(version_changes(record, current)),
    }


def main(
    job_id: str,
    run_id: str,
    *,
    out: TextIO | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Run the job's try `run_id` and print its outcome; 0 once an outcome is printed."""
    if out is None:  # stdout carries only the JSON lines; stray prints go to stderr
        out, sys.stdout = sys.stdout, sys.stderr

    def emit(line: dict) -> None:
        print(json.dumps(line), file=out, flush=True)

    def failed(code: str, error: str, available_from: date | None = None) -> int:
        day = None if available_from is None else available_from.isoformat()
        emit({"failed": code, "error": error, "available_from": day})
        return 0

    limit = memory_limit()
    budget = None if limit is None else SqliteMemoryBudget(run_exec.db_path(), now, sleep)

    def progress(line: str) -> None:
        emit({"progress": line})

    def admit(estimate: int, n: int) -> None:
        assert limit is not None and budget is not None
        if estimate > limit:
            raise TooLarge(too_large_text(estimate, n, limit))
        budget.acquire(job_id, estimate, limit, progress)  # AC-17, AC-18

    try:
        request = _request(job_id)
        result = run_exec.execute(
            request,
            admit=None if budget is None else admit,
            loaded=lambda: emit({"loaded": True}),
            reuse=reuse_from(
                run_exec.db_path(),
                run_exec.env_path("BT_RUNS_DIR", "runs"),
                None if request.replay is None else request.replay.run_id,
            ),
            progress=progress,
            zone=None,
            now=now,
            run_id=run_id,
        )
    except TooLarge as e:
        return failed("too_large", str(e))
    except ShortHistory as e:
        return failed("short_history", str(e), e.available_from)
    except ConfigError as e:
        return failed("run_error", f"{e.field}: {e.message}")
    except (UnknownType, cli_data.DataError) as e:
        return failed("run_error", str(e))
    except Exception as e:
        text = run_exec.error_text(e, None)  # times in UTC (AC-12)
        if text is None:
            raise
        return failed("run_error", text)
    finally:
        if budget is not None:
            budget.release(job_id)
            budget.close()
    if isinstance(result, RunResult):
        run_exec.add_to_index(result.run_id)  # AC-10
        emit({"done": result.run_id, "reused": False})
    else:
        emit({"done": result.run_id, "reused": True})
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("usage: python -m backtester.entrypoints.job_run <job_id> <run_id>", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
