"""The fakes of the ports. The scripted model replays one script of `ModelEvent`s per call and
records each `ModelRequest` (plan 1.7); `FakeBacktester` answers from scripted values."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import AsyncIterator, Callable, Sequence
from datetime import datetime
from typing import Any

from assistant.app.ports import BacktesterError, ModelEvent, ModelRequest, ToolAnswer


class Gate:
    """A script step that waits until the test opens it; `reached` is set when the call is
    there."""

    def __init__(self) -> None:
        self.reached = asyncio.Event()
        self.opened = asyncio.Event()


Step = ModelEvent | Gate | BaseException


class ScriptedModel:
    def __init__(
        self,
        *scripts: Sequence[Step],
        provider: str = "anthropic",
        model: str = "claude-sonnet-5-6",
    ) -> None:
        self.provider = provider
        self.model = model
        self.scripts = list(scripts)
        self.requests: list[ModelRequest] = []
        self.closed = 0  # calls whose stream was closed

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(copy.deepcopy(request))
        script = self.scripts.pop(0)
        try:
            for step in script:
                if isinstance(step, Gate):
                    step.reached.set()
                    await step.opened.wait()
                elif isinstance(step, BaseException):
                    raise step
                else:
                    yield step
        finally:
            self.closed += 1


class FakeBacktester:
    """`backtester` from scripted values. `answers` scripts `call_tool` per tool name: each call
    takes the next `ToolAnswer` or raises the next `BacktesterError`. `jobs` and `summaries`
    are by ID, `feed` the events in `event_id` order; a `BacktesterError` as a value is raised.
    `lists` scripts the run list reads by `running` (the `running=true` read), `live` and
    `signal`; a read left out finds no run.
    `calls` records `(method, arguments, requester)` of every call; the REST reads have no
    requester. `timeouts` records each tool call's `timeout_s`; a tool call runs `took` (the
    test advances its clock there), then waits for `hold` when it is given. A summary read waits
    at `summary_gate` while one is set."""

    def __init__(
        self,
        *,
        answers: dict[str, list[ToolAnswer | BacktesterError]] | None = None,
        jobs: dict[str, dict[str, Any] | BacktesterError] | None = None,
        summaries: dict[str, dict[str, Any] | BacktesterError] | None = None,
        feed: list[dict[str, Any]] | None = None,
        lists: dict[str, dict[str, Any] | BacktesterError] | None = None,
        took: Callable[[str, dict[str, Any]], None] | None = None,
        hold: asyncio.Event | None = None,
    ) -> None:
        self.answers = answers or {}
        self.jobs = jobs or {}
        self.summaries = summaries or {}
        self.feed = feed or []
        self.lists = lists or {}
        self.took = took
        self.hold = hold
        self.calls: list[tuple[str, dict[str, Any], str | None]] = []
        self.timeouts: list[float] = []
        self.summary_gate: Gate | None = None

    async def call_tool(
        self, name: str, args: dict[str, Any], requester: str, timeout_s: float
    ) -> ToolAnswer:
        self.calls.append((name, copy.deepcopy(args), requester))
        self.timeouts.append(timeout_s)
        if self.took is not None:
            self.took(name, args)
        if self.hold is not None:
            await self.hold.wait()
        return _given(self.answers[name].pop(0))

    async def job(self, job_id: str) -> dict[str, Any]:
        self.calls.append(("job", {"job_id": job_id}, None))
        return _given(self.jobs.get(job_id, BacktesterError("HTTP 404", 404)))

    async def list_runs(self, params: dict[str, str]) -> dict[str, Any]:
        self.calls.append(("list_runs", dict(params), None))
        read = "running" if params.get("running") == "true" else params["mode"]
        return _given(self.lists.get(read, {"runs": [], "total": 0}))

    async def run_summary(self, run_id: str, since: datetime | None = None) -> dict[str, Any]:
        asked = {"run_id": run_id} | ({} if since is None else {"since": since})
        self.calls.append(("run_summary", asked, None))
        if self.summary_gate is not None:
            self.summary_gate.reached.set()
            await self.summary_gate.opened.wait()
        return _given(self.summaries.get(run_id, BacktesterError("HTTP 404", 404)))

    async def events(self, after: int, limit: int) -> dict[str, Any]:
        self.calls.append(("events", {"after": after, "limit": limit}, None))
        found = [e for e in self.feed if e["event_id"] > after][:limit]
        last = found[-1]["event_id"] if found else after
        return copy.deepcopy({"events": found, "last_event_id": last})


def _given(value: Any) -> Any:
    if isinstance(value, BacktesterError):
        raise value
    return copy.deepcopy(value)
