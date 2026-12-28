# Plan: A2 accounts: traders' MT5 accounts read through Myfxbook, polled and offered to the assistant

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a2-accounts` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3–2.4 | 2.5

## 1. Constraints

- 1.1 Onion layers with inward imports; `domain` and `app` take time in. No `AccountSource` port: Myfxbook is called only from `entrypoints` (as `entrypoints/calendar.py` calls its source), and `app` gets what was read — D-6, `assistant/main-spec` 4.1.2, skill `onion-architecture`
- 1.2 No log, error, tool answer or `asst` output carries a credential, session ID or request URL with one — spec 7.1, `assistant/INSIGHTS.md` 2026-12-25 (`httpx` logger)
- 1.3 Every account table has a `trader_id` column; tools take no trader ID and read only the session trader's rows — spec 7.2, 9.2, `assistant/main-spec` 2.2, 4.3.2
- 1.4 Broker times are stored as Myfxbook gives them (naive) and converted by the account's zone when read; `config/account-time-zones.json` and `asst account probe` stay as they are — D-4
- 1.5 Strings from Myfxbook are cleaned with `domain/accounts.clean` before storing and showing, and given to the model as data — spec 9.1
- 1.6 Only read requests to Myfxbook; nothing touches MT5 or `backtester` — spec 7.3, `A0-account-source` AC-16
- 1.7 New tables by `CREATE TABLE IF NOT EXISTS`, only added, so a rollback still runs — skill `deploy-ops` 6.1
- 1.8 Tests at the lowest level that proves the criterion, expected values by hand; marks `slow`, `docker`, `paid`; never a bare `-m "not slow"`; `caplog.clear()` before the action — `assistant/CLAUDE.md`, skill `onion-architecture` Testing, `assistant/INSIGHTS.md` 2026-12-27
- 1.9 A test that enters the app's lifespan passes fakes for both pollers (`make_calendar`, and the account source of step 2.2); the session env fixture in `tests/conftest.py` clears `MYFXBOOK_EMAIL` and `MYFXBOOK_PASSWORD`, so the account poller idles in every other test — `assistant/INSIGHTS.md` 2026-12-27
- 1.10 Never read or edit `deploy/targets/*.env`; no compose variable is added (the service already gets both Myfxbook variables) — root `CLAUDE.md` Do not touch
- 1.11 The account tools are not callable from code: they stay out of `CODE_CALLABLE` — `A1-autonomous-analysis` AC-1, `assistant/main-spec` 4.5.4
- 1.12 At Finish, `implement` updates `assistant/main-spec` D-9 and 4.3.3 (D-1) and 4.7.2 (D-3), per `assistant/main-spec` 1.3

## 2. Steps

### 2.1 [ ] Store linked accounts, their states and their history
- Covers: AC-12, AC-13, AC-28
- Files: `src/assistant/domain/accounts.py` (change), `src/assistant/app/ports.py` (change), `src/assistant/adapters/store.py` (change), `tests/test_account_store.py` (new)
- Skills: onion-architecture
- Do: domain types: `LinkedAccount(id, trader_id, zone: str | None, login, broker, name, currency: str | None, held: bool, capped: bool, polled: datetime | None)`; `AccountState(updated: datetime, balance, equity: Decimal | None, positions: tuple[Position, ...])`; `AccountRead(account: SourceAccount, currency: str | None, state: AccountState | None, history: list[ClosedTrade | Transfer] | None)`, `None` parts not read this time (spec 8.2); `Added(states: int, entries: int)`, `Removed(states, positions, trades, transfers: int)`; `AccountPoll(polled: datetime | None, error: str | None)`. Store methods, also on the `Store` port: `link_account(trader_id, read: AccountRead, zone, now) -> Added` (links and stores the first read in one transaction; `capped` when that read gave 50 or more history entries, AC-19, AC-38, spec 6.11); `save_account_read(account_id, read: AccountRead, now) -> Added` (refreshes details, sets `held` and `polled`; a state only when its `updated` differs from the latest stored, AC-11, AC-13; only history entries not stored with all their fields equal, AC-12, spec 6.5, 6.9; unique indexes with `INSERT OR IGNORE`, so `asst` and the service writing at once store nothing twice); `set_account_held(account_id, held)`; `set_account_zone(account_id, zone) -> bool`; `remove_account(account_id) -> Removed | None`; `linked_account(account_id)`, `linked_accounts()`, `trader_accounts(trader_id)`; `latest_account_state(trader_id, account_id) -> AccountState | None`; `account_history(trader_id, account_id) -> list[ClosedTrade | Transfer]`; `account_poll() -> AccountPoll`, `set_account_poll(poll: AccountPoll)`. Positions are kept with each state (planning choice 5). AC-28 by reopening the file.
- Check: `uv run pytest -q tests/test_account_store.py tests/test_store.py`

### 2.2 [ ] Poll every connected account; health and status
- Covers: AC-10, AC-11, AC-14, AC-26, AC-27, AC-36, AC-37
- Files: `src/assistant/app/accounts.py` (change), `src/assistant/adapters/myfxbook.py` (change), `src/assistant/entrypoints/account_poll.py` (new), `src/assistant/entrypoints/api.py` (change), `status.sh` (change), `tests/conftest.py` (change), `tests/test_account_poll.py` (new), `tests/test_api.py` (change), `tests/test_status_script.py` (change)
- Skills: onion-architecture, deploy-ops
- Do: `app/accounts.py`: `needs_rest(latest: AccountState | None, info: AccountInfo) -> bool` (positions and history only when the update time changed or nothing is stored, spec 8.2) and `sync_account_state(store, account_id, read: AccountRead, now) -> Added`. `Myfxbook.refresh()` drops the cached account list, so one client and its session serve every poll (spec 8.2); the poller builds it with zone `None` (1.4). `entrypoints/account_poll.py`: `poll_accounts(source, store, now) -> PollSummary` (one poll: the list, AC-14 and AC-36 marks, `needs_rest` reads, the state stored only after both reads succeed; logs accounts read and entries added, or the error, spec 7.5) and `async poll_forever(store, make_source, settings, now, sleep)`, every 15 min from start to start (AC-10, D-3), never ending on an error. A poll with no connected account still logs in and reads the list (planning choice 4). `create_app` gains `make_accounts` and `accounts_sleep` and starts the loop in its lifespan. Health body gains `accounts_polled` (UTC ISO or `null`) and `accounts_poll_error`: `null`, `credentials_missing`, `credentials_refused` or `myfxbook_unavailable` (AC-26), stored with `set_account_poll` so a restart keeps the last success. `status.sh` prints `accounts: last poll <caller's time>` or `accounts: none`, and `WARNING accounts <reason>` when there is an error or no poll yet, without changing the exit code (AC-27, AC-37, as the calendar lines). Changes `A0-account-source` AC-2 by AC-26 (the 5.4 note is there).
- Check: `uv run pytest -q tests/test_account_poll.py tests/test_api.py tests/test_myfxbook.py tests/test_status_script.py`

### 2.3 [ ] `asst account add`, `set-zone`, `remove` and the links in `list`
- Covers: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-34, AC-35
- Files: `src/assistant/app/accounts.py` (change), `src/assistant/entrypoints/account_cli.py` (change), `src/assistant/entrypoints/cli.py` (change), `tests/test_cli_accounts.py` (change)
- Skills: onion-architecture
- Do: `connect_account(store, trader_id, read: AccountRead, zone, now)`, raising `AccountError` for an unknown trader (AC-2), a link to another trader naming it (AC-6, D-7) and an existing link to the same trader (AC-3, exit 0). `add` checks the zone, the trader and the Myfxbook variables before any request, then the list (AC-2), then reads info, positions and history with zone `None` and links (AC-1); nothing is linked on any failure. `set-zone <id> <IANA|none>` and `remove <id>` need no Myfxbook variables (AC-8). `list` adds the trader or `not connected` per line, and a line per connected account Myfxbook no longer holds (AC-7). Times by AC-9 with the existing `_Format`. Changes `A0-account-source` AC-5 by AC-7 (the 5.4 note is there).
- Check: `uv run pytest -q tests/test_cli_accounts.py`

### 2.4 [ ] `get_account_state` and `get_account_trades`
- Covers: AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-38
- Files: `src/assistant/app/account_tools.py` (new), `src/assistant/app/tools.py` (change), `tests/test_account_tools.py` (new)
- Skills: onion-architecture
- Do: two `Tool`s added to `TOOLS`, reading only the store for `context.trader_id` (1.3). `get_account_state(account_id?)` by AC-15, AC-16; `get_account_trades(account_id?, from?, to?)`, days as `YYYY-MM-DD`: a missing `to` is today's UTC date (planning choice 7), a missing `from` 29 days before `to`, `to` before `from` an error (spec 9.3); AC-17 to AC-20; the AC-19 note only for a `capped` account (AC-38, spec 6.11). Times converted by the account's zone when read, else broker time marked as not converted, and the range then in broker days (AC-23, AC-24). A field not given is `not provided` (AC-22). AC-21 gives the same answer for another trader's account and an unknown one; AC-25 tested with two traders. Answers compact (spec 7.4). Fix tests that pin the list of offered tools.
- Check: `uv run pytest -q tests/test_account_tools.py tests/test_chat_turn.py tests/test_code_execution.py`

### 2.5 [ ] Facts, instruction, eval conversation and guide; then one local eval run
- Covers: AC-29, AC-30, AC-31, AC-32, AC-33
- Files: `instructions/facts/account-source.md` (new), `instructions/assistant.md` (change), `evals/09_no_account.json` (new), `tests/test_facts.py` (change), `tests/test_eval_conversations.py` (change), `docs/guides/account-source.md` (change)
- Do: AC-29: one line per limit with its source, from guide sections 1 and 4 (spec 8.5), in the format of `instructions/facts/backtester.md`. AC-30: one line in an `## Accounts` section, a principle with its default (`assistant/main-spec` D-14). AC-31: profile `en`/`soft`/`short`, checks `calls: ["get_account_state"]`, `no_numbers`, `contains: ["connect"]` (planning choice 6); `NAMES` gains the file (`A1-evals` AC-26 says "at least", so it stays true). Guide: AC-32 and AC-33 as numbered items, with the zone's DST caveat (spec 6.4). Then once: `./deploy.sh local`, then `./asst.sh local eval` (`assistant/CLAUDE.md` Behaviour evals, `A1-evals` AC-28); report its last lines and each failed or not-run turn with its cause. A failed check is a review finding; an exit 2 is reported, not worked around.
- Check: `uv run pytest -q tests/test_facts.py tests/test_eval_conversations.py && grep -F "asst account add" ../docs/guides/account-source.md`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-2 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-3 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-4 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-5 — `uv run pytest -q tests/test_cli_accounts.py tests/test_account_store.py`
- AC-6 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-7 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-8 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-9 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-10 — `uv run pytest -q tests/test_account_poll.py`
- AC-11 — `uv run pytest -q tests/test_account_poll.py tests/test_account_store.py`
- AC-12 — `uv run pytest -q tests/test_account_store.py`
- AC-13 — `uv run pytest -q tests/test_account_store.py`
- AC-14 — `uv run pytest -q tests/test_account_poll.py`
- AC-15 — `uv run pytest -q tests/test_account_tools.py`
- AC-16 — `uv run pytest -q tests/test_account_tools.py`
- AC-17 — `uv run pytest -q tests/test_account_tools.py`
- AC-18 — `uv run pytest -q tests/test_account_tools.py`
- AC-19 — `uv run pytest -q tests/test_account_tools.py`
- AC-20 — `uv run pytest -q tests/test_account_tools.py`
- AC-21 — `uv run pytest -q tests/test_account_tools.py`
- AC-22 — `uv run pytest -q tests/test_account_tools.py`
- AC-23 — `uv run pytest -q tests/test_account_tools.py`
- AC-24 — `uv run pytest -q tests/test_account_tools.py`
- AC-25 — `uv run pytest -q tests/test_account_tools.py`
- AC-26 — `uv run pytest -q tests/test_api.py tests/test_account_poll.py`
- AC-27 — `uv run pytest -q tests/test_status_script.py`
- AC-28 — `uv run pytest -q tests/test_account_store.py`; the volume that keeps the file over a redeploy is pinned by `tests/test_compose.py`
- AC-29 — `uv run pytest -q tests/test_facts.py`
- AC-30 — `uv run pytest -q tests/test_facts.py`
- AC-31 — `uv run pytest -q tests/test_eval_conversations.py`; the reply itself by the step 2.5 local eval run, and on `server` in the stage check
- AC-32 — `grep -F "A4.4" ../docs/guides/account-source.md`; read that it says only the admin adds accounts, on Myfxbook's site under our one login, and why
- AC-33 — `grep -F "asst account set-zone" ../docs/guides/account-source.md`; read the link, zone and remove steps, how to pick a zone and the DST caveat
- AC-34 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-35 — `uv run pytest -q tests/test_cli_accounts.py`
- AC-36 — `uv run pytest -q tests/test_account_poll.py`
- AC-37 — `uv run pytest -q tests/test_status_script.py tests/test_api.py`
- AC-38 — `uv run pytest -q tests/test_account_tools.py`

## 4. Open findings

_None._
