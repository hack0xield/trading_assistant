# Assistant Roadmap

Stages for project 2, `assistant`. Requirements are in [product.md](product.md) (BIZ). Common rules, the MT5 constraint and deploy are in [architecture.md](architecture.md) §2, §3 and §6; order and status in [roadmap.md](roadmap.md).

## 1. Stages

### Stage A0: Spikes and preparation

- **A0.1** Own agent loop on the Claude API inside `assistant`: a model interface (Anthropic, OpenRouter for development and evals, a fake for tests), tool calls and a usage ledger per trader (BIZ-10.1). Decided 2026-12-24, OpenClaw dropped (`A0-runtime` D-2, D-4–D-7).
- **A0.2** Trader isolation: a minimal login gives the trader ID, and each trader reaches only their own chats, memory and data; two test traders check it on every deploy (BIZ-1.2, BIZ-10.5; `A0-runtime` D-2, D-3).
  - **A0.2.1** Known from OpenClaw docs (2026-11-25), the reason OpenClaw was dropped (`A0-runtime` D-2):
    - default `session.dmScope: main` puts all DM senders in one conversation; `per-channel-peer` separates conversations only;
    - memory, workspace, skills and auth are per agent, so traders sharing one agent share them;
    - full separation needs one agent per trader (`agents add --bind`); automatic per-user agents are documented only for Feishu;
    - an agent workspace is not a sandbox unless sandboxing is on; cross-agent session access is on by default (`tools.agentToAgent`, `tools.sessions.visibility`);
    - the docs state that one shared agent is not a security boundary.
  - **A0.2.2** *Dropped 2026-12-24: OpenClaw spike, moot after `A0-runtime` D-2.*
  - **A0.2.3** *Dropped 2026-12-24: OpenClaw spike, moot after `A0-runtime` D-2; the trader ID comes from the login session.*
  - **A0.2.4** **[P]** Trader data (accounts, rules, trades, profile, chats) lives in the `assistant` store and is reached only through our tools, keyed by the trader ID of the login session.
  - **A0.2.5** Options:
    - **a** OpenClaw, one agent per trader, one gateway;
    - **b** OpenClaw, one gateway container per trader (host boundary; ops cost grows per trader);
    - **c** own Python bot: chat-app SDK + Claude API tool runner, isolation in our code; OpenClaw dropped.
  - **A0.2.6** *Decided 2026-12-24: option **c**, with our own web chat app instead of a chat-app SDK (`A0-runtime` D-1, D-2).*
- **A0.3** Chat app: our own web chat app, like a modern AI chat (streamed replies, thinking summaries, tool-call activity, chat list and history, rich cards), on desktop and mobile; the assistant can write first into a trader's chat (BIZ-9.1, BIZ-10.2, BIZ-10.3; `A0-runtime` D-1).
- **A0.4** Read-only monitoring of traders' accounts via investor password. It can't use our server's MT5 (one instance only, ARCH-3), so it needs another approach, e.g. a third-party MT5 cloud API (BIZ-1.4).
- **A0.5** Economic calendar: pick the data source, then fetch and store the calendar in `assistant` for the morning brief and news warnings. `assistant` owns it; `backtester` holds none (ARCH-5.5).
- **A0.6** Project skeleton and deploy, using the same `deploy.sh <target>` approach.
- **A0.7** **[P]** Agent skills:
  - **A0.7.1** *Dropped 2026-12-25: the vendored skills of A0.7.2 and the `A0-runtime` spec already hold what a project skill for the runtime would say; one is written only if implementing shows a gap (`A0-skeleton` 3.9).*
  - **A0.7.2** Reuse installed skills: `claude-api`; the `assistant-ui` and `aui-*` skills for the chat app; `mcp-builder` for the `backtester` tools the assistant calls; `skill-creator` for the assistant's own skills (`SKILL.md` format). No third-party skills in the assistant itself; the vendored skills in `.claude/skills/` are for development only.

**Done when:** **[P]** the founder logs in to the chat on the server and gets streamed replies from Claude, every call is in the usage ledger, and the isolation check shows that a test trader cannot see another trader's chats.

### Stage A1: Assistant + backtests

- **A1.1** Assistant runs on the A0.2 runtime and is reachable in chat (BIZ-1.1, BIZ-8.1).
- **A1.2** Connected to `backtester` via MCP: list strategies, run backtests, return run links (BIZ-1.6, BIZ-6.1, BIZ-10.4, BTS-1.4, BTS-1.24).
- **A1.3** First rollout: founder only (BIZ-1.7).
- **A1.4** **[P]** Behaviour evals on fixed conversations: every stat comes from a backtest result, tone matches the trader's setting, no other trader's data appears. Run once after implementing a change to the assistant's behaviour, and in the stage check; not on every deploy (`A1-evals` D-3) (BIZ-3.5, BIZ-5.6, BTS-1.1).
- **A1.5** Autonomous strategy analysis: the assistant searches a strategy's parameters end to end on its own, with code execution and wake-ups when its jobs end, and reports the best config with an out-of-sample check (BIZ-6.2; founder, 2026-12-26).
- **A1.6** A monthly spending budget per trader instead of fixed limits on a reply, and long chats that go on past the context window (BIZ-10.6; founder, 2026-12-26).

**Done when:** **[P]** the founder asks the assistant in chat for a backtest and gets the run link from `backtester`; asked to find the best parameters for a strategy, the assistant runs the search with no further message and reports the chosen config with its in-sample and out-of-sample runs; a trader whose budget is used up gets no reply; and the A1.4 evals pass against the server deploy.

### Stage A2: Account monitoring and discipline

- **A2.1** Connect MT5 accounts via investor password (BIZ-1.4, BIZ-1.5, BIZ-2.3, BIZ-10.4).
- **A2.2** Trade reviews and discipline flags (BIZ-1.6, BIZ-5.1–5.3, BIZ-5.6, BIZ-5.7).
- **A2.3** Challenge guard (BIZ-2.4, BIZ-5.4, BIZ-5.7).

**Done when:** **[P]** for a connected test account, the assistant reviews a closed trade, raises a discipline flag, and warns as the account nears a drawdown limit, all from that account's data.

### Stage A3: Market context

- **A3.1** Morning brief (BIZ-1.6, BIZ-4.1, BIZ-9.1).
- **A3.2** Expirations, period ends, holidays, news warnings (BIZ-4.2, BIZ-4.3, BIZ-10.4).

**Done when:** **[P]** the morning brief arrives in chat every trading day for a week, and its events match the calendar source of A0.5.

### Stage A4: Later (brief)

- **A4.1** Pattern alerts from `backtester` signal-only mode (BIZ-1.6, BIZ-3.1–3.5, BTS-1.5).
- **A4.2** Onboarding and trader profiles (BIZ-2.1, BIZ-2.2, BIZ-2.5).
- **A4.3** Memory and notification controls (BIZ-3.6, BIZ-8.3, BIZ-8.4, BIZ-9.2, BIZ-9.3).
- **A4.4** Opening to more traders, then commercial features (BIZ-11.1–11.6).

## 2. Order of work

```
A0 ─► A1 ─► A2 ─► A3 ─► A4 ...
```

- **2.1** A0 spikes can run in parallel with B1–B2; A1 starts once B4 is ready. See [roadmap.md](roadmap.md) §6.

## 3. Not planned

Requirements no stage covers, by founder decision. `sdd-check-spec --coverage` reads this section.

- **3.1** `BIZ-4.4`, `BIZ-5.5`, `BIZ-7.5`, `BIZ-8.2`, `BIZ-9.4`, `BIZ-9.5` — founder decision 2026-12-01
