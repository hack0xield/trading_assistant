# AI Trading Assistant: Business Spec

Items marked **[P]** are proposals added by Claude.

## 1. Product

- **1.1** AI trading assistant for prop traders.
- **1.2** Serves many traders. Each trader has a private assistant with their own accounts, rules and memory.
- **1.3** Runs on OpenClaw. See §10.
- **1.4** Connects to the trader's MT5 accounts read-only, via the investor password.
- **1.5** Never trades on the trader's accounts. Trades only on demo accounts, for live strategy testing (§6).
- **1.6** Core skills: pattern alerts, market context, discipline coaching, backtests.

## 2. Setup

- **2.1** Connect the trader to the assistant.
- **2.2** Onboarding builds the trader's profile (all of 2.2 is **[P]**):
  - **2.2.1** Format: a short conversation, about 5 minutes, with one topic at a time.
  - **2.2.2** Trading style: scalping, intraday or swing; typical holding time; trades per day.
  - **2.2.3** Experience and goal: experience level; current goal (pass a challenge, keep a funded account, scale up).
  - **2.2.4** Instruments: which ones the trader trades; which ones get pattern alerts.
  - **2.2.5** Time: timezone; trading days; sessions (Asia, London, New York); working hours.
  - **2.2.6** Risk rules:
    - max risk per trade (% of balance)
    - personal daily loss limit, stricter than the prop firm's
    - max trades per day
    - max open positions at once
    - stop loss required: yes or no
    - minimum risk-to-reward ratio
    - pause after N losses in a row
  - **2.2.7** Trading plan: allowed setups; whether news trading is allowed; no-trade window around high-impact news (minutes before and after).
  - **2.2.8** Alerts: which alert types are on; morning brief time; quiet hours.
  - **2.2.9** Communication: language; tone (soft or strict); level of detail (short or detailed).
  - **2.2.10** At the end, the assistant shows a profile summary and the trader confirms it.
  - **2.2.11** The trader can change any setting later, in conversation.
  - **2.2.12** The trader can skip a question; the assistant uses a sensible default and says which.
- **2.3** Connect MT5 accounts: server, login, investor password.
- **2.4** Set challenge rules for each account: prop firm, daily drawdown, max drawdown, profit target, news restrictions.
- **2.5** Assistant starts working proactively.

## 3. Skill A: Pattern alerts

- **3.1** Knows every validated pattern in the backtest library. A pattern is validated once it has at least one completed backtest (§6.11).
- **3.2** Watches live quotes for covered instruments and timeframes.
- **3.3** Notifies the trader when a pattern forms: instrument, timeframe, pattern, historical stats.
- **3.4** Sends the full backtest report on request, as a link (§7).
- **3.5** Every stat comes from a backtest result. The assistant never invents numbers.
- **3.6** Trader can filter alerts by instrument, pattern and session.

## 4. Skill B: Market context

- **4.1** Daily morning brief: key events, holidays, expected volatility.
- **4.2** Reminders: option expirations, quarter, half-year and year ends, holidays, bank holidays.
- **4.3** Warning before high-impact news, especially with open positions.
- **4.4** **[P]** Weekly outlook on Sunday.

## 5. Skill C: Discipline coaching

- **5.1** Watches open positions and closed trades.
- **5.2** Comments on trades: mistakes and rule violations.
- **5.3** Flags behaviour: revenge entries, size increase after losses, overtrading, no stop loss, risk over limit, trading off-plan.
- **5.4** **[P]** Challenge guard: warns as the account approaches its daily and max drawdown limits.
- **5.5** **[P]** End-of-day and weekly review with a discipline score.
- **5.6** Tone: supportive coach, not a lecturer.
- **5.7** All thresholds have defaults; the trader can change them.

## 6. Skill D: Backtests

- **6.1** Flexible framework that can run very different trading strategies.
- **6.2** Two run modes: on historical data, and live on a demo account.
- **6.3** Strategies are grouped by type.
- **6.4** Each strategy has its own JSON config file.
- **6.5** Config files live in the repo, on the server.
- **6.6** The assistant runs backtests on the trader's request.
- **6.7** **[P]** The trader can ask for a run with changed parameters (instrument, period, stop, target).
- **6.8** Only the admin can start and stop live demo runs. Anyone with the link can view them.
- **6.9** **[P]** Long runs: the assistant says the run has started and messages the trader when it finishes.
- **6.10** Every run's results are saved and can be reopened. Each run records the versions it ran on, so it can be repeated with the same result.
- **6.11** Strategy tiers by number of completed runs: untested, rare, popular. One completed run makes a strategy validated.
- **6.12** If the requested period is longer than the available price history, the trader is warned and the run continues only if they agree.
- **6.13** At first, every run is visible to every trader.
- **6.14** Strategies can use extra data beyond prices, such as historical margin and other instrument specs, and the economic calendar.
- **6.15** Strategy profit is the main measure. Checking whether a strategy would pass a prop-firm challenge is a future goal, skipped for now.

## 7. Charts and reports

- **7.1** Charts and reports open as HTML pages on our server.
- **7.2** Each page is a one-page website with all its trade and chart data.
- **7.3** Anyone with the link can open it; no login.
- **7.4** **[P]** Links are long and random, so they can't be guessed.
- **7.5** **[P]** Used for: backtest results, pattern alerts, trade reviews, daily and weekly reviews.

## 8. Conversation

- **8.1** Answers trading questions.
- **8.2** Can look up account state, trades, quotes, calendar, patterns and backtest results.
- **8.3** Remembers the trader's profile, rules and recurring mistakes.
- **8.4** **[P]** Trader can see and delete what the assistant remembers.

## 9. Notifications

- **9.1** The assistant writes first in the chat: alerts, briefs, warnings.
- **9.2** **[P]** Quiet hours.
- **9.3** **[P]** Mute by alert type or instrument.
- **9.4** **[P]** No duplicate alerts.
- **9.5** **[P]** Feedback buttons (👍/👎) on every alert.

## 10. Agent runtime: OpenClaw

- **10.1** The assistant runs on OpenClaw, to be confirmed in a separate spike.
- **10.2** The spike also decides which chat app traders use to talk to the assistant through OpenClaw.
- **10.3** **[P]** Works on desktop and mobile, with push notifications.
- **10.4** Connects to our data: MT5, backtest framework, calendar.
- **10.5** Serves many traders, each with private data.

## 11. Future: commercial

To be detailed later.

- **11.1** Website: sign up, choose plan, pay.
- **11.2** Linking a trader's web account to the chat.
- **11.3** Subscription states: active, payment failed, cancelled, expired.
- **11.4** Credentials entered on the website, deleted after expiry.
- **11.5** Admin can grant or override plans.
- **11.6** Plans, pricing, payments.
