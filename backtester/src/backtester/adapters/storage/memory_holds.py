"""The `memory_holds` table and the wait for memory (B4-jobs AC-17–AC-19, plan 1.5). One row per
run; a waiter polls `admit` every second and a thread renews the row every 10 s."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from backtester.adapters.storage.catalog import connect
from backtester.domain.market.broker import iso_utc
from backtester.domain.runs.budget import Admitted, Hold, admit, waiting_line

POLL_S = 1.0
RENEW_S = 10.0


class SqliteMemoryBudget:
    def __init__(
        self,
        path: Path,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
        renew_every: float = RENEW_S,
    ) -> None:
        self._path = path
        self._now = now
        self._sleep = sleep
        self._renew_every = renew_every
        self._db = connect(path)
        self._renewers: dict[str, tuple[threading.Event, threading.Thread]] = {}

    def holds(self) -> list[Hold]:
        rows = self._db.execute(
            "SELECT hold_id, estimate_mib, state, since_utc, renewed_utc FROM memory_holds"
        )
        return [
            Hold(r[0], r[1], r[2], datetime.fromisoformat(r[3]), datetime.fromisoformat(r[4]))
            for r in rows
        ]

    def acquire(
        self, hold_id: str, estimate: int, limit: int, on_wait: Callable[[str], None]
    ) -> None:
        """Wait until `admit` lets the run start, then mark its row `held`. Calls `on_wait` once
        with the waiting line when the run has to wait. Drops the row if interrupted."""
        now = self._now()
        self._db.execute(
            "INSERT OR REPLACE INTO memory_holds "
            "(hold_id, estimate_mib, state, since_utc, renewed_utc) "
            "VALUES (?, ?, 'waiting', ?, ?)",
            (hold_id, estimate, iso_utc(now), iso_utc(now)),
        )
        self._start_renewer(hold_id)
        told = False
        try:
            while True:
                waiting = self._try_admit(hold_id, limit)
                if waiting is None:
                    return
                if not told:
                    told = True
                    on_wait(waiting_line(estimate, waiting[0], limit, waiting[1]))
                self._sleep(POLL_S)
        except BaseException:
            self.release(hold_id)
            raise

    def _try_admit(self, hold_id: str, limit: int) -> tuple[int, int] | None:
        """None once admitted and held, else (held MiB, holders)."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            holds = self.holds()
            me = next(h for h in holds if h.hold_id == hold_id)
            verdict = admit(holds, me, limit, self._now())
            if isinstance(verdict, Admitted):
                self._db.execute(
                    "UPDATE memory_holds SET state = 'held' WHERE hold_id = ?", (hold_id,)
                )
                return_value = None
            else:
                return_value = (verdict.held_mib, verdict.others)
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")
        return return_value

    def _start_renewer(self, hold_id: str) -> None:
        stop = threading.Event()

        def renew() -> None:
            db = connect(self._path)
            try:
                while not stop.wait(self._renew_every):
                    db.execute(
                        "UPDATE memory_holds SET renewed_utc = ? WHERE hold_id = ?",
                        (iso_utc(self._now()), hold_id),
                    )
            finally:
                db.close()

        thread = threading.Thread(target=renew, name=f"hold-{hold_id}", daemon=True)
        self._renewers[hold_id] = (stop, thread)
        thread.start()

    def release(self, hold_id: str) -> None:
        renewer = self._renewers.pop(hold_id, None)
        if renewer is not None:
            renewer[0].set()
            renewer[1].join(timeout=2.0)
        self._db.execute("DELETE FROM memory_holds WHERE hold_id = ?", (hold_id,))

    def close(self) -> None:
        for hold_id in list(self._renewers):
            self.release(hold_id)
        self._db.close()
