# Model facts: account source (Myfxbook)

The limits of the data on connected trading accounts, which comes from Myfxbook, one per line, each with its source.

- Myfxbook updates an account on its own schedule, 3.5–4.5 h apart, so a trade or a balance change can take that long to show (guide `docs/guides/account-source.md` 4.2).
- Myfxbook gives no leverage for an account (guide `docs/guides/account-source.md` section 1).
- That Myfxbook shows open positions is not confirmed: an empty list of them does not prove that none is open (guide `docs/guides/account-source.md` 4.3).
- Of the history before the account was connected, at most the last 50 entries (closed trades, deposits, withdrawals) are known (`A0-account-source` AC-23).
- Myfxbook gives trade and transfer times in the broker's server time, without a zone; they are converted to UTC only for an account whose broker zone is set (`A0-account-source` D-4).
- A converted time may be an hour off near a DST change (`A2-accounts` 6.4).
- Myfxbook gives a stop loss or take profit of 0 when none was set, shown as `none`; trades stored before discipline checks began have them as `not provided`, so for those a missing stop loss cannot be told apart (`A2-discipline` AC-39, AC-40).
- Of a closed trade only the stop loss at its close is known, so one that was moved or removed while the trade was open cannot be seen (`A2-discipline` 6.1, 6.2).
- Myfxbook gives no ticket, so an open position and its later closed trade are matched by symbol, side, volume, open time and open price; a position seen without a stop loss and its closed trade can each carry a `no_stop_loss` flag (`A2-discipline` 6.7).
