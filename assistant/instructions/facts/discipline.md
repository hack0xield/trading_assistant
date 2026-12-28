# Model facts: discipline checks

How the service checks traders' trades against their discipline rules, one fact per line, each with its source.

- Only trades and positions that arrive after the account was connected and discipline checks began are checked, a rule that is off is not checked, and `get_flags` does not list rules left unchecked for want of a value: no flags for a period does not prove that no rule was broken in it (`A2-discipline` AC-5, AC-17).
- A trader's rules and thresholds apply to all their accounts and cannot differ per account; each account is checked on its own (`A2-discipline` AC-4, AC-22).
- The service checks new trades by itself after Myfxbook shows them, never while the trader is placing them, and posts the result in the trader's chat Trade reviews, or in Discipline alerts when a severe rule was broken (`A2-discipline` AC-23 to AC-25, D-4).
