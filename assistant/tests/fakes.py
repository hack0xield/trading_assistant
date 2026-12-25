"""The scripted fake model: replays one script of `ModelEvent`s per call and records each
`ModelRequest` (plan 1.7)."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import AsyncIterator, Sequence

from assistant.app.ports import ModelEvent, ModelRequest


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
