"""Marks on the jobs whose ends wake the model (`A1-autonomous-analysis` AC-8–AC-19)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from assistant.domain.chats import CodeCall, Part, ToolPart
from assistant.domain.traders import ModelChoice

# A mark waits until it wakes the model, is cancelled or is ended by the budget
MarkState = Literal["waiting", "woke", "cancelled", "budget"]


@dataclass(frozen=True)
class MarkJob:
    job_id: str
    status: str | None  # None until the job ended
    run_id: str | None
    link: str | None  # as `backtester` gave it
    error: str | None


@dataclass(frozen=True)
class Mark:
    id: str
    trader_id: str
    chat_id: str
    reply_id: str  # that made it
    note: str
    choice: ModelChoice  # of its wake-up turn (AC-12)
    jobs: tuple[MarkJob, ...]
    state: MarkState
    made_at: datetime
    ended_at: datetime | None  # when it left `waiting`

    @property
    def due(self) -> bool:
        """It waits and every job ended."""
        return self.state == "waiting" and all(job.status is not None for job in self.jobs)


def returned_jobs(messages_parts: Iterable[Sequence[Part]]) -> set[str]:
    """Every `job_id` string in a done tool result of the messages' parts, the model's own
    calls and those from code (AC-9)."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("job_id"), str):
                found.add(value["job_id"])
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for parts in messages_parts:
        for part in parts:
            calls: Sequence[ToolPart | CodeCall] = ()
            if part["type"] == "tool":
                calls = (part,)
            elif part["type"] == "code":
                calls = part["calls"]
            for call in calls:
                if call["status"] == "done":
                    walk(call["result"])
    return found
