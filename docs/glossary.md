# Glossary

Terms used across docs, specs and code. Code names follow these terms.

## People

- **Trader**: a prop-firm trader who uses the assistant. Each trader's accounts, rules and memory are private (BIZ-1.2).
- **Admin**: the founder, for now the only user (BIZ-1.7). Adds strategies and data, runs backtests, starts and stops live runs (BTS-1.23).
- **Requester**: the trader or admin a run was started for. Every run records it (B4.7).
- **Trader ID**: a trader's stable ID, matching `^[a-z0-9_-]{1,64}$`, assigned by the admin; sent to `backtester` as the requester (`assistant/main-spec` 3.1.2).
- **Login session**: a trader's signed-in browser session in the chat app; the only source of the trader ID for chats and tools (`A0-runtime` D-3).
- **User profile**: an Anthropic user profile (`uprof_` ID) per trader, sent with that trader's requests so a restriction applies to that trader only (`A0-runtime` D-5).

## Assistant

- **Chat**: one conversation of one trader in the chat app: messages, replies, thinking summaries and tool calls (`A0-runtime` D-8).
- **Usage ledger**: one entry per model call: trader, purpose (`chat`, `alert`, `brief`, `eval`, `review`), model, tokens, cost, request ID and time (`A0-runtime` D-7, `A2-discipline` D-7).
- **Proactive message**: a message the assistant sends first, without a trader's message, added to one of the trader's chats (`assistant/main-spec` 3.5.1).
- **Fact bundle**: the data the service hands the model for one proactive message: the numbers, links and texts it may quote, and nothing else (`assistant/main-spec` 3.5.2).
- **Discipline rule**: a check in code over a trader's trades against a risk rule (such as a missing stop loss or too many trades a day), with a default threshold the trader can change or turn off in chat (`assistant/main-spec` 3.3.1, `A2-discipline` D-1).
- **Severe flag**: a flag of `no_stop_loss`, `risk_per_trade` or `daily_loss`; a batch with one is reviewed in the trader's Discipline alerts chat, other flags are minor (`A2-discipline` D-3).
- **Trade review**: the assistant's message about one batch of new closed trades and positions of one account, as one poll stores them (`A2-discipline` D-2).
- **Assistant instructions**: our default instructions, the same for every trader and first in every model request; a trader's own instructions follow them (`A0-runtime` D-10, `assistant/main-spec` D-10).

## Trading

- **Prop firm**: a firm that funds traders who pass its challenge.
- **Challenge rules**: per-account limits set by the prop firm, as the trader states them: starting balance, daily drawdown with its daily base (the starting balance or the day's starting balance) and reset zone, max drawdown, profit target, news restrictions, and the warning levels (BIZ-2.4, `A2-challenge-guard` D-7).
- **Drawdown floor**: the equity below which a challenge limit is broken: a fixed max floor from the starting balance, and a daily floor from the day's starting balance (`A2-challenge-guard` D-2, D-7).
- **Warning level**: a share of a challenge limit used at which the challenge guard warns, by default 50, 75 and 90 % (`A2-challenge-guard` D-3, D-7).
- **Investor password**: read-only MT5 access to a trader's account. Never used to place orders (BIZ-1.4).
- **Account source**: the outside service that reads a trader's MT5 account read-only through its investor password: Myfxbook for now; a paid source such as MetaApi later (`assistant/main-spec` 8.5.5). Never our MT5 terminal (ARCH-3.7, `A0-account-source` D-1).
- **Demo account**: our single MT5 demo account. Used for live runs and as the price history source (ARCH-3).
- **Run account**: the simulated USD account of a historical run, with the balance and leverage from the run's config; it pays the run's costs and limits entries by margin. Not the demo account (`B1-costs-margin` D-5).
- **Broker profile**: the settings of one broker, in `backtester/brokers/<id>.json`: its MT5 server, server time rule, symbol names, demo expiry rule and daily close time. Each MT5 account (login, server) is stored with its profile, so `bt run` finds it without the terminal; a new account gets the profile whose MT5 server matches. Every run records it (B0-mt5-bridge D-3, B1-walking-skeleton D-3, B1.27, B1-mz-e50-core D-2).
- **Economic calendar**: scheduled macro releases (such as NFP, CPI, rate decisions) and holidays, owned by `assistant` (ARCH-5.5). Not the trading calendar.
- **Calendar event**: one economic calendar entry: time UTC (or all-day or tentative), currency, impact (`high`, `medium`, `low`, `holiday`, `unknown`), title, forecast and previous, as the calendar source gives them (`assistant/main-spec` 3.4.1, `A0-calendar` AC-8).
- **Market date**: an option or futures expiration, a quarter, half-year or year end, a holiday or a bank holiday (BIZ-4.2). Holidays come from the calendar source; the rest from fixed rules (`A0-calendar` D-2).

## Strategies and runs

- **Strategy type**: one Python class with a config schema and a version. The same class runs in every mode (B1.13, B1.17, B1.18).
- **Strategy**: one named JSON config of a strategy type, at `strategies/<type>/<name>.json`. Saved from the UI or written by hand (B1.16, BTS-1.40).
- **Run**: one execution of a strategy. Kinds: historical run, live run, signal run.
- **Historical run** (backtest): a run on cached past price data.
- **Live run**: a run that trades on the demo account (B3.1).
- **Signal run**: a live run that sends trade signals and places no orders (B3.1).
- **Signal**: an event a strategy records when one of its rules fires (a level crossed, a warning reset, a pending order decided), with its time and an optional price and text. Every run stores its signals, so a run can be debugged against the strategy's rules (B1.36, BTS-1.35). A run that sends trade signals also sends its signals to `assistant`, as `strategy_signal` events; `assistant` decides what reaches a trader (`B3-live-events` D-1).
- **Trade signal**: what a signal run, or a live run started with signals on, sends to `assistant` for each event of its orders (placed, changed, filled, cancelled, expired, rejected), as a `trade_signal` event: strategy and its version, instrument, timeframes, direction, entry, stop, target, time and links (B3.8, `B3-live-events` D-1, D-2). Roadmap items B3.1, B3.7, B3.8, B3.10 and B4.12 say "signal" for it.
- **Run record**: the versions a run ran on: broker profile, engine, strategy type, code commit, config hash, data snapshot, reference datasets, same-bar rule, seed (B1.27).
- **Rerun**: a new run made from a stored run's config, period, seed and data versions, with only the changes named; its record names the run it came from (`rerun_of`) (BTS-1.40, `B1-run-store` D-3).
- **Run period**: the range of a historical run, in broker trading days (broker server time), so the same request picks the same bars whoever sends it. Shown in broker time and the person's local time together (B1-walking-skeleton D-2).
- **Data snapshot**: a version of the cached price data. A re-download that changes stored bars creates a new one (B1.6).
- **Reference dataset**: named, versioned data beyond prices: instrument specs history, events, other series (B1.7).
- **Dataset definition**: the file `backtester/datasets/<name>.json` that declares a reference dataset: its kind (effective-dated, events or series), its scope (global, or per broker profile), its key and its typed columns (B1-reference-data D-2, D-4).
- **Dataset version**: one immutable import of a whole reference dataset, cited as `<name>@<n>`, numbered per dataset and, for a broker dataset, per broker profile. A run records the versions it read (B1.9, B1-reference-data D-3, D-11).
- **As-of view**: the only way a strategy reads reference data: what a dataset says at the bar's known time, using only values available by then (B1.11, ARCH-7.5). The one exception: the instrument specs' earliest values also apply before their date (B1-reference-data D-6).
- **Trading calendar**: per instrument and broker day, whether the market is open, closed or unknown, and its daily break; inferred from the broker's M1 bars. It tells a gap from a closure (BTS-1.41, B1-reference-data D-8).
- **Daily close**: the close of the last M1 bar before the broker's daily rollover, set per broker profile (`daily_close`; 17:00 New York for `MetaQuotes-Demo`). It is known at the rollover, and invalid when the day is not open or its last bar is too far before the rollover (B1-mz-e50-core D-2, AC-8, AC-9).
- **ZigZag candidate**: the newest point of the ZigZag (MT5's `Examples\ZigZag`, computed on the H4 bars closed so far). It can still move or vanish, and each change of its price or kind is a new candidate version (B1.37, B1-mz-e50-core D-1).
- **Margin zone**: the price band of `margin_zone_e50` below a ZigZag candidate high or above a low: its near edge MZ0 at `dFMZ = MM / contract unit` from the candidate and its far edge MZ100 at `1.1 × dFMZ`, with MM the CME maintenance margin of the instrument's futures contract (B1-mz-e50-core D-3–D-5).
- **E50**: the level halfway from the ZigZag candidate to the middle of its margin zone; two consecutive daily closes crossing it toward the zone give an entry (B1-mz-e50-core AC-13, AC-17).
- **Validated**: a strategy with at least one completed historical run. Only validated strategies feed pattern alerts (BTS-1.18).
- **Tier**: untested, rare or popular, by number of completed runs (BTS-1.19).
- **Chart element**: something a strategy type draws on the run chart: an indicator, level, zone, marker or pending order (B1.34).
- **Strategy context**: the strategy's only window on the run: its parameters, closed bars, position, orders, as-of datasets, random generator and element recording. It is the same in every run kind (B1-strategy-sdk D-2).
- **Step**: one moment at which bars of the run close; the strategy gets all bars closing then in one call, lowest timeframe first (B1-strategy-sdk D-3).
- **Used value**: a chart element's value as the strategy used it to decide at a step (B1.35, B1-strategy-sdk D-11).
- **Final value**: what a chart element's value at a step turned out to be, stored only where it differs from the used value (B1.35, B1-strategy-sdk D-11).
- **Refused order**: an order or position change (an SL/TP modify) that the broker turned down, stored in the run's `orders.parquet` as a `rejected` event with its reason (e.g. `insufficient_margin`). The run viewer and the run endpoint count them per reason (`refused_orders`, B6-crowded-markers AC-10, AC-12).

## Outputs

- **Web UI**: the `backtester` website: run viewer, control panel and data view (BTS-1.29).
- **Run link**: a web UI link that opens one run, with its run ID in the path (BTS-1.11).
- **Live view**: the run viewer showing a live or signal run, updating on its own while it runs (B3.9).
- **Pattern alert**: a message to a trader when a validated pattern forms, with its backtest stats (BIZ §3).
- **Morning brief**: the daily message with key events, holidays and expected volatility (BIZ-4.1), and the platform's demo runs with their figures since the last brief. Expected volatility is said in words: the currencies the calendar's high-impact events of the next 24 h touch, and when, with no figure (`A3-morning-brief` D-2).
- **News warning**: a message in the trader's Morning brief chat before high-impact news in their news currencies or in a currency of an open position (BIZ-4.3): the events, the open positions, and each account's no-trade window where the firm restricts news trading. It comes at the trader's lead before the first event, or 5 min before the earliest no-trade window where that is sooner (`A3-reminders` D-2).
- **Discipline flag**: a detected behaviour such as revenge entry, overtrading or no stop loss (BIZ-5.3).
- **Challenge guard**: a warning as an account nears its drawdown limits (BIZ-5.4).
