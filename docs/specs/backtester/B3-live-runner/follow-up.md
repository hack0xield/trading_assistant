# B3-live-runner: follow-up

Known issues left open when the spec was finished (founder, 2026-12-14), for a follow-up fix spec. Paths are under `backtester/`.

## 1. Review findings left open

- 1.1–1.3 *Dropped*: fixed in review round 8 (2026-12-14).

## 2. Not handled

- 2.1 A deal stamped at or before the resume cut but made after the last read, with a crash before the next poll (about 2 s), is dropped on resume: its exit event and trade are filtered by time. Needs matching by deal ticket, which stored order events don't carry. — `src/backtester/app/live.py` `_Rejoin`
- 2.2 `_restop` and `_close_strays` resend once per poll while MT5 keeps refusing (e.g. a stop loss the price has passed, or a market closed), with no backoff; spec 3.2 leaves retries and requotes to `B3-live-events`. — `src/backtester/app/live_broker.py` `_reconcile`
- 2.3 On a resume where the run's MT5 legs hold different stops (a crash in the middle of `set_stops`), adopting the second leg sets the run's stops from it, and `_restop` writes them onto the first leg; a refusal records a `rejected` event the strategy never asked for.

## 3. Behaviour choices beyond the spec, to confirm

- 3.1 Stops changed by hand on MT5 are put back to the run's stops at the next read; a pending order changed by hand on MT5 is taken over with a `changed` event, reason `external`. Spec 6.4 covers only closes and cancels made by hand.
- 3.2 A live run failed because it can't resume (`fail_stored`) doesn't cancel or close its MT5 orders and positions, since it can't be rebuilt; its error text says they were left (magic N).
- 3.3 `bt live stop` waits up to 190 s for the run's end after the stop is taken (60 s close-out plus the worst case of one close and its read on a hung bridge).

## 4. Unverified on a real terminal (check during AC-51)

- 4.1 A position closed by hand gives its out deal magic 0; the bridge `deals` op returns deals of positions a deal with the run's magic opened. Check that such a close reaches the run as a trade.
- 4.2 `_settle_orders` compares expiry exactly; a server that rounds `time_expiration` would give each order a spurious `changed`/`external` event at its first read.
- 4.3 A close answered `10010` (partial) at a stop, and a pending order that fills between the `positions` and `deals` reads of one `_read_once`.
