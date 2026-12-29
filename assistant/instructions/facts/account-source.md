# Model facts: account source (Myfxbook)

The limits of the data on connected trading accounts, which comes from Myfxbook, one per line, each with its source.

- Myfxbook updates an account on its own schedule, usually 3.5–5.5 h apart, so a trade or a balance change can take that long to show (guide `docs/guides/account-source.md` 4.2, 4.3).
- Myfxbook gives no leverage for an account (guide `docs/guides/account-source.md` section 1).
- Myfxbook gives open positions of an account as of its last update (guide `docs/guides/account-source.md` 4.3).
- Of the history before the account was connected, at most the last 50 entries (closed trades, deposits, withdrawals) are known (`A0-account-source` AC-23).
- Myfxbook gives trade and transfer times in the broker's server time, without a zone; they are converted to UTC only for an account whose broker zone is set (`A0-account-source` D-4).
- A converted time may be an hour off near a DST change (`A2-accounts` 6.4).
- Myfxbook's stop loss and take profit of a closed trade are often missing, so the value last seen while the position was open is used; `not provided` means not known, never that there was none or that it was removed (guide `docs/guides/account-source.md` 4.3, `A2-closed-trade-values` AC-2, AC-4).
- A closed trade's profit already includes the swap and the commission, so don't add either again; an open position's does not include the swap (guide `docs/guides/account-source.md` 4.3).
- Myfxbook gives no ticket, so an open position and its later closed trade are matched by symbol, side, volume, open time and open price; a position seen without a stop loss and its closed trade can each carry a `no_stop_loss` flag (`A2-discipline` 6.7).
