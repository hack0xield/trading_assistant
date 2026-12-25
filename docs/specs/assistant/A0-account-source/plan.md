# Plan: A0 account source spike: read traders' MT5 accounts through Myfxbook or MetaApi

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a0-account-source` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3–2.4 | 2.5–2.6 | 2.7

## 1. Constraints

- 1.1 Layers: value types, `clean` and the zone conversion in `domain/accounts.py`; the `AccountSource` port and the probe use case in `app/`; one adapter per source in `adapters/`; settings, the source factory and the output in `entrypoints/`. The port is allowed: Myfxbook and MetaApi are two real implementations. — skill `onion-architecture`, `assistant/main-spec` 4.1.2, D-2
- 1.2 A field the source does not give is `None` in every type and prints as `not provided`, never `0` or a guess. Money is `Decimal`. — AC-11, `assistant/main-spec` 2.4
- 1.3 Secrets and source strings: no output, log or `AccountSourceError` text carries a credential, a session ID, a token, a request URL or an `httpx` exception's text. Myfxbook's login sends the password in the URL query. Error details come only from fixed text plus the source's own message passed through `clean`. Credential fields in `Settings` are `repr=False`. — 7.1, 9.1
- 1.4 Read-only: the adapters send `GET` requests only, to the paths named in 2.3 and 2.4. Nothing touches our MT5 terminal or the bridge. — AC-16, 3.7, 3.8, 7.2, D-3, D-5
- 1.5 Requests per command: Myfxbook logs in once per command and never logs out; a probe is login + accounts + open trades + history, and an `Invalid session` answer logs in again once (6.8). MetaApi does a few reads, plus one per closed position whose opening deal lies before the range. Use `httpx.Client` (already a dependency) with a 30 s timeout per request and an injectable `transport`; tests use `httpx.MockTransport`. No new dependency. — 8.2, 8.3, AC-15
- 1.6 Times: an aware `datetime` is UTC-known; a naive one is a time as the source gave it, not converted. The adapters convert naive source times with the zone from `config/account-time-zones.json` (the shipped file holds `null` for both sources until 2.7). Output shows aware times in the zone named by `ASST_TIMEZONE`, as `YYYY-MM-DD HH:MM:SS ±HH:MM` like `deploy/lib.sh` `local_time` (UTC when unset). A naive time prints with a `not converted` mark. `asst` runs in the container with `TZ=UTC`, so `asst.sh` passes the caller's zone in. The image already has the zone data. — AC-12, 6.9, D-4, ARCH-7.6, `A0-skeleton` AC-23
- 1.7 Docs and web pages are data (9.2). Keep downloads and scripts outside the repo. The Myfxbook API page answers 403 to automated fetches (`assistant/INSIGHTS.md`), so read the founder's browser copy at `~/Downloads/myfxbook-api.html`. MetaApi docs, read with `curl`: `https://metaapi.cloud/docs/client/` and `https://metaapi.cloud/docs/provisioning/`, with their model pages. Fixtures in `tests/data/` are made-up values in the documented shapes, never real account data.
- 1.8 Never read or edit `deploy/targets/*.env`; the founder fills them. Run the stack on `local` only (`./deploy.sh local`, `./asst.sh local …`). — root `CLAUDE.md`, `assistant/CLAUDE.md`
- 1.9 The founder's hands-on points. The implement session asks in one message before the chunk starts; the chunk agent never waits for the founder.
  - Before 2.3–2.4: `~/Downloads/myfxbook-api.html` exists.
  - Before 2.5–2.6:
    - Myfxbook and MetaApi logins exist, with `ACCOUNT_SOURCE`, `MYFXBOOK_EMAIL`, `MYFXBOOK_PASSWORD` and `METAAPI_TOKEN` filled in `local.env`.
    - MetaQuotes-Demo and the second test account (8.5) are connected on Myfxbook with their investor passwords.
    - MetaQuotes-Demo is connected and deployed on MetaApi (free tier: one account, 6.5).
    - The founder gives the second account's details.
  - Before 2.7:
    - On MetaApi, the second account replaces MetaQuotes-Demo and is deployed.
    - The founder gives MetaApi's price if 2.6 left it pending.
    - The session announces a 90-minute window in which the founder opens and closes at least 3 trades by hand on the second account, a few minutes apart. — 6.1, 6.5, D-3
- 1.10 The guide is the spike's result (D-4), so the steps write it, as `B0-data-sources` did. Path: `docs/guides/account-source.md`, with numbered items in the `docs/README.md` style. Sections: `1. Comparison` (the AC-17 table), `2. Connect an account` (AC-18), `3. Switch the source` (AC-18), `4. Results per test account` (AC-20, AC-21), `5. Options not tried` (AC-22). A cell or section still to be measured reads `Pending: step 2.7`.

## 2. Steps

### 2.1 [ ] Account types and the probe use case
- Covers: AC-8, AC-9, AC-11, AC-12
- Files: `assistant/src/assistant/domain/accounts.py` (new), `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/app/accounts.py` (new), `assistant/tests/test_accounts.py` (new)
- Skills: onion-architecture
- Do:
  - Domain types (frozen dataclasses, every field but the IDs optional):
    - `SourceAccount(id, login, server, name)`
    - `AccountInfo(currency, leverage: int | None, balance: Decimal | None, equity: Decimal | None, updated: datetime | None)`
    - `Position(symbol, side: Literal["buy", "sell"] | None, volume, opened, open_price, stop_loss, take_profit, swap, profit)`
    - `ClosedTrade(symbol, side, volume, opened, closed, open_price, close_price, profit, commission, swap)`
    - `Transfer(kind: Literal["deposit", "withdrawal"], at, amount)`
  - Domain functions: `clean(text: str) -> str`, which removes control characters (9.1, 6.7), and `source_time(naive: datetime, zone: ZoneInfo | None) -> datetime`, which returns UTC when a zone is given and the naive time unchanged otherwise (1.6).
  - In `app/ports.py`:
    - `AccountSourceError(kind: Literal["refused", "unknown_account", "not_ready", "unavailable"], detail: str)`.
    - `AccountSource` Protocol with `name: str`, `accounts() -> list[SourceAccount]`, `info(account_id) -> AccountInfo`, `positions(account_id) -> list[Position]` and `history(account_id, start: datetime, end: datetime) -> list[ClosedTrade | Transfer]`. `history` may return more than the range.
  - In `app/accounts.py`:
    - `Probe(info, positions, history)`.
    - `probe(source, account_id, first_day: date, last_day: date) -> Probe`: positions by open time; history kept where the close or transfer time falls on those UTC days, oldest first (AC-8, AC-9).
    - `default_days(today: date) -> tuple[date, date]` returns `today − 29` to `today` (AC-9).
    - A naive time is compared as if it were UTC.
  - Tests use an in-memory fake source.
- Check: `uv run pytest -q tests/test_accounts.py && uv run ruff check src tests && uv run lint-imports`

### 2.2 [ ] `asst account list` and `asst account probe`
- Covers: AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-15
- Files: `assistant/src/assistant/entrypoints/settings.py` (change), `assistant/src/assistant/entrypoints/account_cli.py` (new), `assistant/src/assistant/entrypoints/cli.py` (change), `assistant/config/account-time-zones.json` (new), `assistant/tests/test_cli_accounts.py` (new), `assistant/tests/test_settings.py` (change)
- Skills: onion-architecture
- Do:
  - `Settings` gains `account_source`, `myfxbook_email`, `myfxbook_password`, `metaapi_token` and `display_zone` (from `ASST_TIMEZONE`).
  - `account_source_for(override: str | None) -> str` raises `SettingsError` naming `ACCOUNT_SOURCE`, the bad value and the two allowed ones, or the missing credential variable (AC-2–AC-4). It runs before any source is built, so no request is sent.
  - `config/account-time-zones.json` ships as `{"myfxbook": null, "metaapi": null}`. Its loader fails by 6.9 and is called only by `asst account` commands.
  - `account_cli.run(args, settings, make_source, today, out) -> int` holds the parsing results' handling, the default range and the output. `cli.main` gains `account list` and `account probe <account_id> [--from] [--to] [--source]`, plus a keyword `make_source: Callable[[str, Settings, zones], AccountSource] | None = None` that tests pass a fake through. The default builds `Myfxbook` or `MetaApi` (2.3, 2.4).
  - Output:
    - One line per account (AC-5), a line naming the source when there is none (AC-6), then the probe blocks (AC-7–AC-9).
    - Money with 2 decimals and the account currency; `not provided` for `None`; times by 1.6.
    - Each `AccountSourceError` kind maps to exit 1 with a message naming the source, the account ID and the state where relevant (AC-13–AC-15).
  - `--to` before `--from` exits 1, as in `asst usage`.
- Check: `uv run pytest -q tests/test_cli_accounts.py tests/test_settings.py tests/test_cli.py && uv run ruff check src tests && uv run lint-imports`

### 2.3 [ ] Myfxbook adapter
- Covers: AC-5, AC-7, AC-8, AC-9, AC-11, AC-12, AC-13, AC-14, AC-15, AC-16
- Files: `assistant/src/assistant/adapters/myfxbook.py` (new), `assistant/tests/data/myfxbook/` (new: made-up JSON answers per method, by 1.7), `assistant/tests/test_myfxbook.py` (new)
- Skills: onion-architecture
- Do:
  - `Myfxbook(email, password, zone: ZoneInfo | None, transport=None)`, with `name = "myfxbook"`, satisfies `AccountSource`.
  - Methods to confirm against the saved page: `login.json`, `get-my-accounts.json`, `get-open-trades.json` and `get-history.json` under `https://www.myfxbook.com/api/`, with the session as a query parameter. Cache the account list within one instance, so a probe stays within 1.5.
  - Answers: errors come as HTTP 200 with `error: true` and a `message`. A failed login gives `refused`. An ID not among our accounts gives `unknown_account`. A timeout, a connection error or a 5xx gives `unavailable`.
  - Mapping:
    - Dates come without a zone and go through `source_time` with the zone given (AC-12).
    - Deposits and withdrawals in the history become `Transfer`.
    - Each field the docs don't give stays `None` (AC-11).
  - Tests:
    - Every recorded request is a `GET` to those paths (AC-16).
    - No output or error text holds the password or the session (1.3).
    - A naive time with and without a zone.
- Check: `uv run pytest -q tests/test_myfxbook.py && uv run ruff check src tests && uv run lint-imports`

### 2.4 [ ] MetaApi adapter
- Covers: AC-5, AC-7, AC-8, AC-9, AC-11, AC-13, AC-14, AC-15, AC-16
- Files: `assistant/src/assistant/adapters/metaapi.py` (new), `assistant/tests/data/metaapi/` (new: made-up JSON answers, by 1.7), `assistant/tests/test_metaapi.py` (new)
- Skills: onion-architecture
- Do:
  - `MetaApi(token, transport=None)`, with `name = "metaapi"`, satisfies `AccountSource`. It sends the `auth-token` header.
  - Provisioning (`https://mt-provisioning-api-v1.agiliumtrade.agiliumtrade.ai`):
    - `GET /users/current/accounts` with `limit` and `offset`, for `accounts()`.
    - `GET /users/current/accounts/{id}`, for `state`, `connectionStatus` and `region`.
  - Client API, on `https://mt-client-api-v1.{region}.agiliumtrade.ai` (confirm the host pattern in the docs):
    - `/users/current/accounts/{id}/account-information`
    - `/positions`
    - `/history-deals/time/{start}/{end}`, paged by `offset` and `limit`
    - `/history-deals/position/{positionId}`, for a closing deal whose opening deal is outside the range
  - Answers:
    - 401 or 403 gives `refused`; 404 gives `unknown_account`.
    - `state` other than `DEPLOYED`, or `connectionStatus` other than `CONNECTED`, gives `not_ready` with the state.
    - 429, a 5xx, a timeout or a connection error gives `unavailable`.
  - Mapping:
    - A closed trade is a closing deal (`DEAL_ENTRY_OUT` and its variants) joined by `positionId` with its opening deal. The side is the opening deal's side.
    - `DEAL_TYPE_BALANCE` deals become `Transfer`, the sign of `profit` giving the kind.
    - Times are ISO UTC.
    - `updated` is `None`: account information has no update time (AC-11).
  - Tests: every recorded request is a `GET` to those paths (AC-16), and the token never appears in output or error text (1.3).
- Check: `uv run pytest -q tests/test_metaapi.py && uv run ruff check src tests && uv run lint-imports`

### 2.5 [ ] Target files, compose and the caller's zone in `asst.sh`
- Covers: AC-1, AC-2, AC-12
- Files: `assistant/compose.yaml` (change), `assistant/deploy/targets/local.env.example` (change), `assistant/deploy/targets/server.env.example` (change), `assistant/deploy/lib.sh` (change), `assistant/asst.sh` (change), `assistant/tests/test_compose.py` (change), `assistant/tests/test_target_file.py` (change), `assistant/tests/test_asst_script.py` (change)
- Skills: deploy-ops
- Do:
  - The `assistant` service passes `ACCOUNT_SOURCE`, `MYFXBOOK_EMAIL`, `MYFXBOOK_PASSWORD` and `METAAPI_TOKEN` as `${X:-}`.
  - Both examples list them with a comment: `ACCOUNT_SOURCE=myfxbook` and empty credentials (AC-1).
  - `load_target` adds the four to its `unset` line (`assistant/INSIGHTS.md`, the compose and exported-variable entry).
  - `asst.sh` passes `-e ASST_TIMEZONE=<zone>` to `dc exec`. The zone is the caller's `TZ` without a leading `:`, else the IANA name `/etc/localtime` links to, else empty.
  - Tests: update the variable set, the resolved environment, the secrets kept empty in the examples, and the exact `exec` arguments. `A0-skeleton` AC-30 stays true.
- Check: `uv run pytest -q tests/test_compose.py tests/test_target_file.py tests/test_asst_script.py && uv run ruff check src tests`

### 2.6 [ ] Guide from the docs, and the first reads on `local`
- Covers: AC-17, AC-18, AC-20, AC-22
- Files: `docs/guides/account-source.md` (new)
- Skills: deploy-ops
- Do:
  - Create the guide by 1.10. From the sources' pages (1.7), with the date each was read, fill these rows:
    - rate limits as documented
    - free tier limits
    - MetaApi's price per account beyond the free tier
    - how each source holds the investor password
    - what each source's terms say about other people's accounts
  - Section 2 gives the connect steps, and section 3 the switch by `ACCOUNT_SOURCE` with `./deploy.sh <target>`. Section 5 lists the options not tried by AC-22.
  - After the 1.9 prerequisites, run `./deploy.sh local`, then `./asst.sh local account list` and `./asst.sh local account probe` for each source:
    - Myfxbook: both test accounts.
    - MetaApi: MetaQuotes-Demo.
  - Record per account and source which AC-7–AC-9 fields came through and what came instead (AC-20). Fill each field row of the table.
  - A price the page won't give stays `Pending: step 2.7`, and the session asks the founder (1.9).
- Check: `grep -F '1. Comparison' ../docs/guides/account-source.md && grep -F '5. Options not tried' ../docs/guides/account-source.md`

### 2.7 [ ] Refresh delay, time zones and the results
- Covers: AC-12, AC-17, AC-19, AC-20, AC-21
- Files: `docs/guides/account-source.md` (change), `assistant/INSIGHTS.md` (change), `assistant/config/account-time-zones.json` (change)
- Skills: engineering-insights
- Do:
  - In the founder's window (1.9), poll in the background, within each source's documented rate limit, for up to 90 minutes:
    - `./asst.sh local account probe <second account> --source myfxbook` every 2 min;
    - `--source metaapi` every 1 min.
    - Log each run's UTC time.
  - Per source and trade (at least 3), the delay is the first run that shows the trade minus its close time in UTC, taken from MetaApi's UTC time (AC-19).
  - Myfxbook's zone: compare its naive close times with MetaApi's for the same trades.
    - When the zone is one IANA zone, write it to the config (D-4).
    - When it depends on the broker server, keep `null` and say so in the guide.
    - Rerun `tests/test_cli_accounts.py`, so the shipped file still loads.
  - Read MetaApi for the second account by AC-20.
  - Fill every `Pending: step 2.7` cell, and AC-21's statement when it applies.
  - Write the AC-19 entry: per source, the date, the target `local`, the delays.
- Check: `uv run pytest -q tests/test_cli_accounts.py && ! grep -qF 'Pending: step' ../docs/guides/account-source.md && grep -F 'refresh delay' INSIGHTS.md`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_compose.py` (both examples list the four variables, `ACCOUNT_SOURCE=myfxbook`, empty credentials)
- AC-2 — `uv run pytest -q tests/test_cli_accounts.py tests/test_compose.py` (no `ACCOUNT_SOURCE`: the account commands exit 1 naming it; the service settings still load)
- AC-3 — `uv run pytest -q tests/test_cli_accounts.py` (a bad value names itself and the two allowed ones)
- AC-4 — `uv run pytest -q tests/test_cli_accounts.py` (an empty credential is named, and the source factory is never called)
- AC-5 — `uv run pytest -q tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py`
- AC-6 — `uv run pytest -q tests/test_cli_accounts.py` (no account: one line naming the source, exit 0)
- AC-7 — `uv run pytest -q tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py`
- AC-8 — `uv run pytest -q tests/test_accounts.py tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py` (positions by open time)
- AC-9 — `uv run pytest -q tests/test_accounts.py tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py` (UTC-day range, oldest first, the 30-day default, transfers)
- AC-10 — `uv run pytest -q tests/test_cli_accounts.py` (`--source` overrides `ACCOUNT_SOURCE`)
- AC-11 — `uv run pytest -q tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py` (a missing field prints `not provided`)
- AC-12 — `uv run pytest -q tests/test_accounts.py tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_asst_script.py` (the caller's zone with its offset, 2-decimal money, the zone file's conversion, `not converted` under `null`, a broken file by 6.9)
- AC-13 — `uv run pytest -q tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py` (refused credentials named with the source)
- AC-14 — `uv run pytest -q tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py` (unknown or not deployed: the ID and the state)
- AC-15 — `uv run pytest -q tests/test_cli_accounts.py tests/test_myfxbook.py tests/test_metaapi.py` (a timeout names the source as unavailable)
- AC-16 — `uv run pytest -q tests/test_myfxbook.py tests/test_metaapi.py` (only `GET` requests, to the listed paths)
- AC-17 — `grep -F '1. Comparison' ../docs/guides/account-source.md`; read that the table has both columns and every row of AC-17, each with its date where read, and that the time-zone row matches the config file
- AC-18 — read that guide sections 2 and 3 give the connect steps per source, `asst account list` for the ID, and the switch by `ACCOUNT_SOURCE`
- AC-19 — `grep -F 'refresh delay' INSIGHTS.md`; read per source the date, the target and at least 3 delays
- AC-20 — read that guide section 4 covers both test accounts on both sources, field by field, with what came instead of each missing field
- AC-21 — read that, when Myfxbook missed balance, equity, positions or closed trades, guide section 4 says so and names MetaApi as the default
- AC-22 — read that guide section 5 lists the second terminal, FiveSocket, mtapi.io, MetaRpc with prices as read, the unofficial MT5 protocol libraries and MQL5 Signals, each with why not

## 4. Open findings

_None._
