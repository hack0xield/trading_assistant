"""The `backtester` REST client. Its code is never imported (ARCH-1.6)."""

from __future__ import annotations

import asyncio

import httpx

PROBE_PATH = "/api/v1/strategy-types"  # a read that needs no MT5; never `/api/v1/health`
PROBE_TIMEOUT = 2.0  # seconds for the whole request (A0-skeleton AC-7)


async def reachable(base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> bool:
    """True on a 2xx answer within `PROBE_TIMEOUT`; only the status code is read."""
    try:
        async with asyncio.timeout(PROBE_TIMEOUT):
            async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
                async with client.stream("GET", base_url.rstrip("/") + PROBE_PATH) as response:
                    return response.is_success
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, OSError):
        return False
