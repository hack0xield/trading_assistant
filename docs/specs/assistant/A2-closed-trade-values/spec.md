# A2: closed trade values: stop loss, take profit and net result of Myfxbook's closed trades

- Status: draft
- Stage: `A2.2` (block 8 of `assistant/main-spec`) — Done when: on the server, on the founder's connected test account, a trade whose stop loss Myfxbook showed while it was open is closed before its stop loss is hit and its review holds no `no_stop_loss` flag on it; and a trade Myfxbook showed open without a stop loss closes, and the Discipline alerts chat holds a review that names the missing stop loss. The second part replaces the "Done when" of `A2-discipline`.
- Sources: the founder's request for this fix and answers (2026-12-29: a missed flag rather than a false one, the last seen value stands in, the update interval, tests first and in the implementation session, nothing closed by hand); the check of 2026-12-28 and 29 on `local` (guide `docs/guides/account-source.md` 4.3); `assistant/INSIGHTS.md` (Myfxbook entries of 2026-12-29); `A2-discipline` AC-1–AC-3, AC-5–AC-7, AC-10, AC-11, AC-13, AC-21, AC-26, AC-39, AC-40, 6.1, 6.2, 6.7, D-5; `A2-accounts` AC-17, AC-29; `A2-challenge-guard` AC-6, AC-35; BIZ-5.1–5.3
- Supersedes: —

## 1. Problem and motivation

- 1.1 Myfxbook gives a closed trade stop loss 0 and take profit 0 even when it had them until the close (guide 4.3). The rules read 0 as none, so a trader who used a stop loss gets a severe `no_stop_loss` flag, and the review says the stop loss was removed (seen on 2026-12-29).
- 1.2 For the same reason `risk_per_trade` and `risk_reward` skip such trades without saying so, and `size_after_loss` can compare only volumes.
- 1.3 A closed trade's profit from Myfxbook already includes the swap, and the rules add it again (guide 4.3): a trade that made 0.18 EUR counted as a loss of 0.08. This can raise false `revenge_entry`, `size_after_loss`, `losses_in_row` and `daily_loss` flags and shifts every past balance, also the challenge guard's daily starting balance (`A2-challenge-guard` AC-6).
- 1.4 Users: the trader, who must be able to trust a flag; the assistant, which words the reviews from these values.

## 2. Goals

- 2.1 No flag or statement that a stop loss was missing unless Myfxbook showed the trade without one while it was open.
- 2.2 Closed trades seen open keep their stop loss and take profit for every rule that needs them.
- 2.3 Net results, risk and past balances agree with the account's real balance changes.

## 3. Non-goals

- 3.1 Correcting flags and reviews already stored — a flag records what was checked then (`A2-discipline` AC-21).
- 3.2 Reading stop losses from another source, or polling Myfxbook more often — Myfxbook updates hours apart, so more polls bring nothing new (guide 4.2).
- 3.3 One flag instead of two for a position and its closed trade (`no_stop_loss`, `open_positions`) — accepted in `A2-discipline` 6.7; no double count in any number.
- 3.4 `asst account probe` — it shows what Myfxbook gives, to check the source itself.
- 3.5 Flagging a stop loss removed while a position is open, before it closes — a position is checked once, when newly seen (`A2-discipline` AC-6); its closed trade is flagged (AC-3).
- 3.6 Stop loss and take profit in the answer of `get_flags` — it gives neither (`A2-discipline` AC-37), and flags raised before this change would show their old values, the false "none" of 1.1 among them; `get_account_trades` gives the right ones (AC-5).

## 4. User stories

- 4.1 As a trader, I close a trade by hand that had a stop loss all along; my review does not accuse me of trading without one.
- 4.2 As a trader, I hold a trade without a stop loss over a Myfxbook update and close it; my review names it.

## 5. Acceptance criteria

### Stop loss and take profit of a closed trade

AC-1–AC-4 hold for the stop loss and the take profit, each on its own. "Its open position" is the stored open position that matches the closed trade by `A2-discipline` AC-11; "last seen" is the last stored state that shows it.

- **AC-1** WHEN Myfxbook gives a closed trade a value other than 0, the rules shall take that value.
- **AC-2** WHEN Myfxbook gives a closed trade 0 and its open position last seen had a value other than 0, the rules shall take the position's value.
- **AC-3** WHEN Myfxbook gives a closed trade 0 and its open position last seen had 0, the rules shall take the closed trade as having none, so that a missing stop loss raises `no_stop_loss` on it. (covers BIZ-5.3)
- **AC-4** IF Myfxbook gives a closed trade 0, and no stored open position matches it, its open position last seen had the value not provided, or equal open positions matching its key were last seen with different values, THEN the rules shall take the value as not provided, raise no flag that needs it, and name the rule as not checked with the missing value (`A2-discipline` AC-5). (D-1)
- **AC-5** The `get_account_trades` tool shall give each closed trade's stop loss and take profit as AC-1–AC-4 take them: the value, none, or not provided.
- **AC-6** The fact bundle of a review shall give each closed trade's stop loss and take profit as AC-1–AC-4 take them.

### Net result

- **AC-7** The rules shall take a closed trade's net result as its Myfxbook profit plus its commission, without adding the swap: profit 0.18, commission 0 and swap -0.26 give 0.18, which is not losing; where the test of AC-14 shows that the profit already includes the commission, it shall take the profit alone. (D-3)
- **AC-8** The rules shall take a trade's risk (`A2-discipline` AC-2) from its profit without the swap: profit 0.18 and swap -0.26 count as 0.44; where the test of AC-14 shows that the profit includes the commission, also without the commission.
- **AC-9** The balance at a time (`A2-discipline` AC-3), which the discipline rules and the challenge guard use, shall be computed from the net results of AC-7: a latest balance of 49,985.53 after trades of profit 0.18, -9.60, 0.60 and 0.72 with commission 0 gives 49,993.63 before them, whatever their swaps.

### What the model knows

- **AC-10** The file `assistant/instructions/facts/account-source.md` shall state, each with its source: updates usually 3.5–5.5 h apart; open positions are given, as of the last update; Myfxbook's stop loss and take profit of a closed trade are often missing, so the value last seen while open is used, and not provided means not known, never that there was none or that it was removed; a closed trade's profit already includes the swap, an open position's does not. It shall no longer state that open positions are not confirmed, that 0 on a closed trade means none, or that the stop loss at close is known.
- **AC-11** The file `assistant/instructions/facts/discipline.md` shall give the interval between account states as AC-10 does, and state that a trade opened and closed between two Myfxbook updates can't be checked for a missing stop loss.
- **AC-12** The description of `get_account_trades` offered to the model shall say that a closed trade's profit already includes its swap.

### Data already stored

- **AC-13** WHEN the service runs with a store filled before this change, AC-1–AC-9 shall hold for the trades and positions already in it, with no step by the admin.

### Tests before the fix

- **AC-14** The guide `docs/guides/account-source.md` 4.3 shall state, measured on demo accounts before AC-1–AC-9 are built, what Myfxbook gives as stop loss and take profit for one trade closed by its stop loss and one closed by its take profit, both trades having had both values; and, from one trade that was charged a commission, whether Myfxbook's profit includes it. (D-4)
- **AC-15** IF no connected demo account that charges a commission can be traded without the founder, THEN the guide shall state that this is still not known, and AC-7 and AC-8 shall keep adding the commission.
- **AC-16** IF the test shows Myfxbook giving a closed trade a stop loss or take profit that is neither 0 nor the one it had, THEN the implementation shall stop before AC-1–AC-6 are built and report it to the founder, since AC-1 would no longer hold.

## 6. Edge cases

- 6.1 A trade opened and closed between two updates, without a stop loss → not flagged, named as not checked. Accepted: a missed flag is better than a false one (D-1).
- 6.2 A stop loss moved after the last update that shows the position → the older value is used. Accepted.
- 6.3 A stop loss set, or removed, after the last update that shows the position → judged as last seen: a late stop loss may still bring a flag, a late removal none. Accepted.
- 6.4 A trade closed by its stop loss or take profit → Myfxbook may give that value; then AC-1 uses it, and the other one follows AC-2–AC-4.
- 6.5 Two equal positions, one with a stop loss and one without → while open, only the one without is flagged; once closed, their stop loss is not provided, since nothing tells which is which (AC-4).
- 6.6 A closed trade without a stored stop loss (stored before `A2-discipline`) → stays not provided.
- 6.7 The swap not provided → the net result is still known (AC-7); risk is not checked, naming the swap (AC-8).
- 6.8 A batch whose trades raise no flag but have rules not checked → the notice of `A2-discipline` AC-23 as today **[P]**.
- 6.9 A trade closed by hand in the terminal → not tested; whether Myfxbook gives its stop loss or 0, AC-1–AC-4 cover it.

## 7. Non-functional requirements

- 7.1 Load: no new Myfxbook request; the values come from states and trades already stored.
- 7.2 Isolation: an open position is matched only within the same trader's same account (`A2-discipline` AC-41).

## 8. Inputs (provenance)

- 8.1 Closed trades, open positions and states — [reused: `A2-accounts` D-2]
- 8.2 The match of a position to its closed trade — [reused: `A2-discipline` AC-11]
- 8.3 Effective stop loss, take profit, net result and balance — [deterministic: 8.1 and 8.2]
- 8.4 Measured behaviour of Myfxbook — [reused: guide `docs/guides/account-source.md` 4.3]
- 8.5 Test trades of AC-14 — [external: Myfxbook, a read every 10–15 min until its next update, usually 3.5–5.5 h after the trades close; the founder's MT5 terminal, a few orders of 0.01 lots on demo accounts, not the `backtester` one]. Two are already placed on 42909200 (2026-12-29 09:42 UTC, order comments `SLHIT`, ticket 1238723502, stop loss 1.06695, take profit 1.08707; `TPHIT`, ticket 1238723503, stop loss 1.08716, take profit 1.06704). Scripts, logs and notes: `~/.local/share/trading-assistant/myfxbook-check/` on the founder's machine (`NOTES.md` first).

## 9. Untrusted inputs

- 9.1 Numbers and strings from Myfxbook — read and cleaned as `A2-accounts` 9.1; data, never instructions: never run, followed or shown unescaped

## 10. Decisions

- **D-1** A closed trade's 0 without an open position to tell is not provided, so no flag. Why: `no_stop_loss` is severe, and a false one tells a disciplined trader they broke a rule. Rejected: keep 0 as none — the false flags of 1.1; flag it with a "may be wrong" note — still an alert the trader can't act on.
- **D-2** When Myfxbook gives 0, the open position's last seen value stands in. Why: it is the only record of the stop loss, it is already stored, and positions match their closed trades (guide 4.3). Rejected: always not provided — `no_stop_loss`, `risk_per_trade` and `risk_reward` would hardly ever work on closed trades.
- **D-3** The swap is left out of the net result because Myfxbook's profit includes it (measured, guide 4.3). Why: the four test trades' profits add up to the balance change exactly. Rejected: storing the profit without the swap — the stored trades would differ from what Myfxbook gives, and the ones already stored would come in again as new.
- **D-4** The implementation starts with the test of AC-14, and its session opens and closes the test trades itself (founder, 2026-12-29), only on the demo accounts 42909200 and 42909193, after checking the login and that it is a demo. Why: the first check closed its trades only by a script's market orders and without a commission, and the answers can change AC-1, AC-7 and AC-8. Rejected: fix first and check on the first such trade — a second fix if an assumption is wrong; a trade closed by hand — neither answer would change the fix (6.9).

## 11. Open questions

_None._
