# AI Trading Assistant: Product

What the assistant does and for whom. ID prefix: **BIZ** (cite as `BIZ-3.1`). Terms are in [glossary.md](glossary.md). Items marked **[P]** are proposals added by Claude.

## 1. Product

- **1.1** AI trading assistant for prop traders.
- **1.2** Serves many traders. Each trader has a private assistant with their own accounts, rules and memory.
- **1.3** Runs on our own agent loop on the Claude API, with our own web chat app. See §10.
- **1.4** Connects to the trader's MT5 accounts read-only, via the investor password.
- **1.5** Never trades on the trader's accounts. Trades only on demo accounts, for live strategy testing (§6, BTS-1.3).
- **1.6** Core skills: pattern alerts, market context, discipline coaching, backtests.
- **1.7** Single user first: at first only the founder uses the product. More users come later. Until then, multi-user needs (1.2) shape only the overall architecture (ARCH-7.1), not features such as roles or per-user limits. The assistant has a minimal login from the start, so no one else spends its model credits (founder, 2026-12-24). The one per-user limit built now is the spending budget of 10.6 (founder, 2026-12-26).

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
  - **2.2.13** The trader can customize their assistant on a Settings page in the chat app: the settings above and their own free-text instructions, up to replacing the default behaviour. That is the trader's choice; the default behaviour is ours and is the one we test (founder, 2026-12-24).
- **2.3** Connect MT5 accounts: server, login, investor password.
- **2.4** Set challenge rules for each account: prop firm, daily drawdown, max drawdown, profit target, news restrictions.
- **2.5** Assistant starts working proactively.

## 3. Skill A: Pattern alerts

- **3.1** Knows every validated pattern in the backtest library. A pattern is validated once it has at least one completed backtest (BTS-1.18).
- **3.2** Watches live quotes for covered instruments and timeframes.
- **3.3** Notifies the trader when a pattern forms: instrument, timeframe, pattern, historical stats.
- **3.4** Sends the backtest's run link on request (§7, BTS-1.11).
- **3.5** Every stat comes from a backtest result. The assistant never invents numbers.
- **3.6** Trader can filter alerts by instrument, pattern and session.

## 4. Skill B: Market context

- **4.1** Daily morning brief: key events, holidays, expected volatility, and how the live and signal runs on the demo account did since the last brief, from `backtester` results (founder, 2026-12-13).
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

- **6.1** The assistant runs backtests for traders through `backtester`. All backtest requirements are in [product-backtester.md](product-backtester.md) (BTS).
- **6.2** The assistant analyses a strategy end to end on its own: it plans parameter searches, runs and compares them, and proposes the best config with an out-of-sample check (founder, 2026-12-26).

## 7. Charts and reports

- **7.1** Charts and reports open as web pages on our server. Backtest and live runs open in the `backtester` web UI (BTS-1.29).
- **7.2** *Dropped 2026-12-05: replaced by the `backtester` web UI (BTS-1.29).*
- **7.3** Anyone with the link can open it; no login.
- **7.4** **[P]** Links to pages with a trader's own data (e.g. trade reviews) are long and random, so they can't be guessed. Run links carry the run ID (BTS-1.11).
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

## 10. Agent runtime and chat app

- **10.1** The assistant runs on our own agent loop on the Claude API (founder, 2026-12-24; OpenClaw dropped).
- **10.2** Traders talk to the assistant in our own web chat app, like a modern AI chat: streamed replies, readable thinking, tool activity, chat history and rich cards for backtests and alerts (founder, 2026-12-24).
- **10.3** **[P]** Works on desktop and mobile, with push notifications.
- **10.4** Connects to our data: MT5, backtest framework, calendar.
- **10.5** Serves many traders, each with private data.
- **10.6** Each trader's spending on the model is counted and capped by a monthly budget; alerts and warnings never stop for it (founder, 2026-12-26).

## 11. Future: commercial

To be detailed later.

- **11.1** Website: sign up, choose plan, pay.
- **11.2** Linking a trader's web account to the chat.
- **11.3** Subscription states: active, payment failed, cancelled, expired.
- **11.4** Credentials entered on the website, deleted after expiry.
- **11.5** Admin can grant or override plans.
- **11.6** Plans, pricing, payments.
