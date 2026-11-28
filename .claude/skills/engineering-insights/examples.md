# Examples: does it clear the bar?

**Illustrative only.** These show the shape of good and bad entries. They are NOT facts about this repo: the paths, numbers and errors are made up.

## Too vague → specific
❌ "MT5 can be slow under Wine"
- **YYYY-MM-DD**: The bridge's `copy_rates_range()` call times out after ~60 s when asked for more than ~2 years of M1 bars. Fetch in 6-month chunks and merge into the Parquet cache. Why: the RPC call has a fixed timeout. Ref: `backtester/src/backtester/adapters/mt5_bridge.py:42`

❌ "Be careful with symbols"
- **YYYY-MM-DD**: The demo broker names gold `XAUUSD.r`, not `XAUUSD`. Resolve symbols through `symbols.resolve()` before any MT5 call. Why: broker-specific suffixes. Ref: `backtester/src/backtester/adapters/symbols.py:17`

## Skip these
- "Use type hints and small functions." The model already knows it.
- "Live mode must refuse non-demo accounts." That's already in CLAUDE.md. If it bit you anyway, promote it instead of duplicating it.
- "B1.5 runner: added spread and commission to the fills." It's a task log; the git log and the dev spec hold it.
- "The OpenClaw MCP client probably caches tool lists." It's an unverified guess, so write it as an Open Question: "Unverified: OpenClaw seems to cache the MCP tool list until restart. Check after adding a tool."

## One shape per section
- What Doesn't Work: **YYYY-MM-DD**: Running the Windows `MetaTrader5` package under Wine with Python 3.13 fails to import. Stay on Windows Python 3.12 inside Wine. Why: no 3.13 wheel. Ref: `backtester/docker/wine/Dockerfile:8`
- Recurring Errors & Fixes: **YYYY-MM-DD**: `IPC timeout` on the first call after a container start. Wait for `terminal_info().connected` before any request. Why: the terminal logs in asynchronously. Ref: `backtester/src/backtester/adapters/mt5_bridge.py:30`
