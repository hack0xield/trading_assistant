# Model facts: backtester

The limits of `backtester` on the server, one per line, each with its source.

- Jobs that run at once: 2 (`JOB_WORKERS` in `backtester/deploy/targets/server.env.example`); more jobs wait in the queue.
- Jobs that may wait in the queue: 20; a new job beyond that is refused (`MAX_QUEUED` in `backtester/src/backtester/domain/jobs/jobs.py`, answered as `queue full (20 jobs)` by `entrypoints/api_jobs.py`).
- Memory all runs share: 6300 MiB (`RUN_MEMORY_MIB` in `backtester/deploy/targets/server.env.example`); a run that needs more on its own fails with `error_code` `too_large`. A 5-year M1 run needs about 3100 MiB and fits; about 11 years of M1 does not (`B4-jobs` AC-20, D-3).
- A job that computes longer than 900 s fails with `error_code` `timeout` (`JOB_TIMEOUT_S` in `backtester/deploy/targets/server.env.example`, `B4-jobs` AC-23).
- A run covers one instrument (`B1-strategy-sdk` AC-3, D-1).
- History the price cache lacks is fetched from the single MT5 terminal, so a new long range is slow the first time (`B4-jobs` 8.3).
- A request with the same inputs as a stored run reuses that run: the job ends `done` with `reused` true and no new computing (`B4-jobs` AC-29).
- Drawdown figures count closed trades only, so the loss of a position while it was open can be deeper than they show, and they cannot prove that a prop firm's equity or daily loss limit was kept; a backtest starts with 100,000 USD, which its percentages are based on (`B1-run-store` D-6, `B1-walking-skeleton` AC-37).
- A job interrupted by a redeploy runs once more; interrupted twice, it fails with `error_code` `interrupted` (`B4-jobs` AC-15, AC-16).
