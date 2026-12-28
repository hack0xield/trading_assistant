# A0: own agent runtime: login, web chat and model calls on the Claude API

- Status: done
- Stage: `A0.1`, `A0.2`, `A0.3`, as re-scoped on 2026-12-24 (D-1–D-7) — Done when: "**[P]** the founder logs in to the chat on the server and gets streamed replies from Claude, every call is in the usage ledger, and the isolation check shows that a test trader cannot see another trader's chats."
- Sources: founder's direction and interview (2026-12-24); `roadmap-assistant.md` A0.1–A0.3; BIZ-1.7, BIZ-10.1; BIZ-1.2, BIZ-8.1, BIZ-9.1, BIZ-10.2, BIZ-10.3, BIZ-10.5; ARCH-5.2, ARCH-7.1; `assistant/main-spec` block 1, 2.2, 2.6, 2.8, 3.1.2, 4.8; `backtester/web/DESIGN.md` (colours and type); Anthropic docs "Create user profiles and attribute requests" and prompt caching (read 2026-12-24)
- Supersedes: `assistant/main-spec` D-2 and D-4 as worded before 2026-12-24 (trader ID and `X-Requester` from an OpenClaw agent's configuration), and the decision rule of A0.2.6
- Changed later: `A1-runtime-limits` (2026-12-26, after this spec was done): AC-22, AC-23, 3.6, 3.8, 8.2, D-7; `A1-settings` (2026-12-26): AC-17, AC-31, AC-32, 3.9; `A1-backtests-in-chat` (2026-12-26): AC-31; `A1-chat-restyle` (2026-12-27): AC-21, 8.9, D-9; `A1-runtime-limits` (2026-12-27): AC-30, AC-44; `A1-evals` (2026-12-27): D-5, 8.3; `A2-discipline` (2026-12-28): AC-27, AC-46, D-7; `A2-challenge-guard` (2026-12-28): AC-27, D-7

## 1. Problem and motivation

- 1.1 Traders need a private assistant they can talk to on desktop and mobile, and that writes to them first (BIZ-1.2, BIZ-9.1, BIZ-10.3). A0 was to pick a runtime (OpenClaw) and a chat app; the founder decided both on 2026-12-24 (D-1, D-2). What remains is to build the smallest working version of that choice: a trader logs in, chats with Claude in our own web app, and sees only their own chats, while every model call is recorded per trader for later billing (D-7).
- 1.2 It matters now because every later block (backtests in chat, alerts, briefs, coaching) runs through this loop, this login and this ledger.

## 2. Goals

- 2.1 A trader the admin created logs in and chats with the assistant in a web app that looks like a modern AI chat: streamed replies, readable thinking summaries, tool-call activity, chat list with history, new and switch chat; on desktop and mobile.
- 2.2 One trader never sees another trader's chats, through the UI or any request (BIZ-1.2, BIZ-10.5).
- 2.3 The model sits behind a small interface: Anthropic for production, OpenRouter for development and evals, a scripted fake for tests.
- 2.4 Every model call is in a usage ledger with trader, purpose, tokens and cost.
- 2.5 Room for per-trader Anthropic user profiles: stored per trader and sent when set.
- 2.6 The assistant can write first: a message added by the service appears in the trader's chat without a reload.

## 3. Non-goals

- 3.1 OpenClaw install (A0.1 as written), the A0.2.2 and A0.2.3 spikes, options a and b of A0.2.5, a messenger chat app — dropped by D-1 and D-2.
- 3.2 Package layers, compose, deploy scripts, health, backups and the public HTTPS address — block 3 `A0-skeleton`, which this spec needs first (`assistant/main-spec` 8.1).
- 3.3 `backtester` tools, report-back on `job.finished`, the event cursor and webhook, rich cards for backtest results — block 5 `A1-backtests-in-chat`; alert cards come with A4.1.
- 3.4 Trader profile (language, tone, detail, timezone), the Settings page and the trader's free-text instructions — block 5 (`assistant/main-spec` D-10). This spec only orders each request so they fit in later (AC-31).
- 3.5 Push notifications on the phone (Web Push from an installed web app) — their own block before A3 (`assistant/main-spec` 6.6).
- 3.6 Sign-up, password reset by email, roles, per-trader spending caps, plans and payment — later (A4.4, BIZ-11, D-7). *Changed after this spec was done, by `A1-runtime-limits` AC-3–AC-13 (D-1), 2026-12-26: each trader has a monthly spending budget now.*
- 3.7 Creating Anthropic user profiles — when a second trader joins (D-5); this spec stores and sends an ID the admin sets.
- 3.8 Renaming, deleting and searching chats; automatic compaction of long chats; live sync of one chat across two open tabs — later, minimal first. *Changed after this spec was done, by `A1-runtime-limits` AC-14–AC-18 (D-3), 2026-12-26: long chats are compacted on Anthropic.*
- 3.9 UI languages other than English — later; replies follow the language the trader writes in. *Changed after this spec was done, by A1-settings AC-11, 2026-12-26: replies follow the language of the trader's profile, unless the trader asks for another in a message.*
- 3.10 Behaviour evals — block 6 `A1-evals` (D-6 fixes which model they run on).
- 3.11 Memory beyond chat history (BIZ-8.3) — A4.3.
- 3.12 A Claude Design round and `assistant/web/DESIGN.md` — after this spec, before block 5 (D-9, `assistant/main-spec` D-11).

## 4. User stories

- 4.1 As the founder (admin), I create a trader with the `asst` CLI and hand over the ID and password, so that only people I chose can spend our model credits.
- 4.2 As a trader, I open the chat on my phone, ask a question, and watch the answer appear as it is written, with what the assistant thought and which tools it used.
- 4.3 As the admin, I see how many tokens and dollars each trader and purpose used over a period.

## 5. Acceptance criteria

### Traders and login

- **AC-1** WHEN the admin runs `asst trader add <trader_id>`, the CLI shall ask for a password twice without echo, create the trader with that password, and exit 0. (covers BIZ-2.1)
- **AC-2** IF the trader ID does not match `^[a-z0-9_-]{1,64}$`, already exists, or the two passwords differ or are shorter than 12 characters **[P]**, THEN `asst trader add` shall exit 1 with a message that names the problem, and create nothing.
- **AC-3** WHEN the admin runs `asst trader set-password <trader_id>`, the CLI shall replace the password and end every open session of that trader.
- **AC-4** WHILE a browser has no valid session, the chat app shall show only the login page, and the service shall return no chat data and start no model call for its requests. (covers BIZ-10.5)
- **AC-5** WHEN a trader logs in with a correct trader ID and password, the chat app shall open the trader's chats, and the session shall stay valid for 30 days **[P]** from login, across service restarts and redeploys.
- **AC-6** IF the trader ID or the password is wrong, THEN the login page shall show one message that does not say which of the two was wrong.
- **AC-7** IF 5 logins for one trader ID fail within 15 minutes **[P]**, THEN the service shall refuse every login for that ID for 15 minutes **[P]**, the correct password included, and the login page shall say to try again later.
- **AC-8** WHEN a trader logs out, the service shall end that session, so a request carrying the old session is treated as AC-4.

### Chats

- **AC-9** WHEN a trader sends the first message of a new chat, the chat app shall add the chat to the chat list with the first 60 characters of that message as its title.
- **AC-10** The chat list shall show only the logged-in trader's chats, most recent activity first.
- **AC-11** WHEN a trader opens a chat from the list, the chat app shall show its whole history in order (the trader's messages, the replies, thinking summaries and tool calls) as it showed them when they were written.
- **AC-12** IF a request names a chat, a message or a reply stream that belongs to another trader, THEN the service shall answer it exactly as for one that does not exist, and return none of its content. (covers BIZ-1.2, BIZ-10.5)
- **AC-13** WHEN the isolation check runs against a target, it shall log in as two test traders, try every chat read and write of the service as each one on the other's chat, and fail if any returns or changes the other's content; it shall make no model call. (covers BIZ-1.2, BIZ-10.5)
- **AC-41** WHEN `./deploy.sh <target>` has the service up, it shall run the isolation check (AC-13) against that target, and exit non-zero with a message that names the isolation check if it fails. (covers BIZ-1.2, BIZ-10.5)
- **AC-42** WHEN the isolation check starts, it shall create each of its two permanent test traders, `isolation-a` and `isolation-b` **[P]**, that is missing, give both a new random password, and add their chats with `asst notify` (AC-25).

### Replies

- **AC-14** WHEN a trader sends a message, the chat app shall show the reply as it is written, with text appearing before the reply ends. (covers BIZ-8.1)
- **AC-15** WHERE the model returns thinking summaries, the chat app shall show them apart from the reply text, collapsed by default and expandable.
- **AC-16** WHEN the model calls a tool, the chat app shall show, in that reply, the tool's name, whether it is running, finished or failed, and, on expanding it, its arguments and result.
- **AC-17** WHEN the model calls the `current_time` tool, the service shall return the current date, time and weekday in UTC. *Changed after this spec was done, by `A1-settings` AC-13, 2026-12-26: it also returns them in the trader's profile time zone, with the zone's name and UTC offset.*
- **AC-18** WHILE a reply is being written in a chat, the chat app shall not let the trader send another message in that chat, and shall show a stop control.
- **AC-47** IF a message or a retry is sent to a chat in which a reply is being written, including from another tab, THEN the service shall refuse it with no model call, store nothing, and the chat app shall say that a reply is still being written.
- **AC-19** WHEN the trader stops a reply, the service shall end the model call, keep the partial reply marked as stopped, and record the call in the ledger (AC-26, AC-43).
- **AC-20** WHEN the browser closes or loses its connection during a reply, the service shall finish the reply and store it, so the chat shows it complete when it is opened after the reply has ended.
- **AC-48** WHEN a trader opens a chat in which a reply is being written, the chat app shall show the reply so far and keep showing it as it is written, to its end.
- **AC-21** IF a message is empty or longer than 20,000 characters **[P]**, THEN the chat app shall not send it and shall say why, and the service shall refuse it with no model call. *Changed after this spec was done, by `A1-chat-restyle` AC-28, 2026-12-27: for an empty or whitespace-only message the chat app disables Send and shows no reason.*
- **AC-22** IF one reply reaches 20 tool rounds **[P]**, THEN the service shall end it with a notice in the reply that it stopped at the limit, and record the calls in the ledger. *Changed after this spec was done, by `A1-runtime-limits` AC-1, AC-2 (D-1), 2026-12-26: the ceiling is 500 tool rounds, and the trader's budget is the cost guard.*
- **AC-23** IF a chat is too long for the model's context window, THEN the chat shall tell the trader to start a new chat, and the service shall not shorten what the model sees of the chat to make it fit. *Changed after this spec was done, by `A1-runtime-limits` AC-14–AC-19 (D-3), 2026-12-26: on Anthropic the older turns are summarised first; this applies only when the chat still does not fit, and on OpenRouter.*
- **AC-24** IF the model provider fails (unreachable, rate-limited, overloaded or a server error) after its client's retries, THEN the chat shall show that the assistant is unavailable with a retry control, keep any partial reply, and record any usage the provider reported (AC-26, AC-43).
- **AC-44** WHEN a trader sends a message in a chat that holds stopped, cut-off, failed or interrupted replies, the service shall include the text of those replies in the history it sends to the model. *Changed after this spec was done, by `A1-runtime-limits` AC-16 (D-3), 2026-12-27: on Anthropic, replies before a chat's last summary reach the model only inside that summary.*
- **AC-45** WHEN the model refuses a message (6.4), the chat shall keep showing that message and its reply, and the service shall leave both out of every later model request.
- **AC-46** WHEN a trader retries a failed or interrupted reply, the chat shall show the new reply in place of the old one, also after a reload, and the ledger shall keep the entries of both calls. Retry is offered only on a chat's last reply, and the model does not see the replaced reply **[P]**. *Changed after this spec was done, by `A2-discipline` AC-34, 2026-12-28: a review reply, which the service starts, cannot be retried.*
- **AC-25** WHEN the service adds a message to a trader's chat without the trader writing (`asst notify <trader_id> <text>` adds it to the trader's most recent chat, or to a new chat when there is none), the chat app shall show it in that chat without a reload when the chat is open, and mark the chat unread in the list otherwise. (covers BIZ-9.1)

### Usage ledger

- **AC-26** WHEN a model call ends, complete, stopped or failed with usage reported, the service shall record one ledger entry with the trader ID, purpose, provider, model, input, output, cache-read and cache-write tokens, cost in USD, the provider's request ID, and start and end time in UTC.
- **AC-43** IF a model call ends before the provider has reported its complete usage or its cost (AC-29), THEN its ledger entry shall hold what the provider had reported by then, leave the rest empty, never estimated, and be marked incomplete. A stopped or interrupted call gets an entry even when nothing was reported; a call that failed with nothing reported gets none **[P]**.
- **AC-27** IF a model call's purpose is not one of `chat`, `alert`, `brief`, `eval`, THEN the service shall make no call and log the error. *Changed after this spec was done, by `A2-discipline` AC-35 (D-7), 2026-12-28: `review` is a purpose too.* *Changed after this spec was done, by `A2-challenge-guard` AC-23 (D-4), 2026-12-28: `warning` is a purpose too.*
- **AC-28** WHERE the provider is Anthropic, the ledger cost shall be each token count times that model's price per million tokens of its kind (input, output, cache read, cache write) from the price table in the service's config.
- **AC-29** WHERE the provider is OpenRouter, the ledger cost shall be the cost OpenRouter reports for the call.
- **AC-30** WHEN the admin runs `asst usage --from YYYY-MM-DD --to YYYY-MM-DD`, the CLI shall print, for UTC days in that range, one line per trader and purpose with the number of calls, how many of them are incomplete (AC-43), the four token counts and the cost in USD, then a total line with the same columns; the counts and cost sum what was recorded, and a line with incomplete calls shall show that its cost is not exact. *Changed after this spec was done, by `A1-runtime-limits` AC-8, 2026-12-27: states that each call is placed on the UTC day its call started (its ledger entry's start time), as it already was; no behaviour change.*

### Instructions and model

- **AC-31** The service shall begin every model request with the assistant's instructions, read from version-controlled files in `assistant/` and the same for every trader, followed by the chat's messages; nothing trader-specific shall come before the instructions. *Changed after this spec was done, by A1-backtests-in-chat AC-8 (D-4), 2026-12-26: the model facts from `assistant/instructions/facts/` come right after the instructions, before the chat's messages.* *Changed after this spec was done, by A1-settings AC-10 (D-1), 2026-12-26: the trader's profile and own instructions come after the instructions and model facts, before the chat's messages.*
- **AC-32** The service shall take the provider from `MODEL_PROVIDER` (`anthropic` or `openrouter`), the model from `MODEL`, and keys from `ANTHROPIC_API_KEY` and `OPENROUTER_API_KEY` in the target file; each `deploy/targets/*.env.example` shall list them with placeholders, with `MODEL=claude-sonnet-5-6` **[P]** in the server example. *Changed after this spec was done, by A1-settings AC-22 (AC-24), 2026-12-26: `MODEL` is now the default model; a trader's own model choice overrides it for their chat replies.*
- **AC-33** IF `MODEL_PROVIDER` is not one of the two, `MODEL` is empty, the chosen provider's key is missing, or the Anthropic model has no row in the price table, THEN the service shall not start, and its log shall name the setting.
- **AC-34** IF the `server` target sets `MODEL_PROVIDER=openrouter`, THEN the assistant shall not start on it, and the deploy or log output shall name the setting.
- **AC-35** WHERE `MODEL_PROVIDER` is `openrouter`, the chat shall behave as AC-14–AC-24 and AC-44–AC-48, with thinking summaries shown when the model returns them.
- **AC-36** WHEN the admin runs `asst trader set-user-profile <trader_id> <uprof_id>`, the CLI shall store that Anthropic user profile ID for the trader; a value not starting with `uprof_` shall be refused with exit 1.
- **AC-37** WHERE a trader has an Anthropic user profile ID, every Anthropic request for that trader shall carry it in the `anthropic-user-profile-id` header.
- **AC-38** WHERE a trader has no Anthropic user profile ID, the service shall send no `anthropic-user-profile-id` header on that trader's requests.

### Web app

- **AC-39** The chat app shall be usable at viewport widths from 360 px to desktop: below 768 px **[P]** the chat list opens as a panel over the chat. (covers BIZ-10.3)
- **AC-40** The chat app shall show replies and thinking summaries as rendered markdown, and show any HTML in them as text, never run or rendered as HTML.

## 6. Edge cases

- 6.1 The same chat open in two tabs → each tab shows the other's new messages after a reload, and a reply still being written then streams there too (AC-48); without a reload only AC-25 messages arrive live. A message sent from the other tab during a reply is refused (AC-47).
- 6.2 The service restarts during a reply → the partial reply is kept, marked interrupted, and stays in the history (AC-44); the call is in the ledger as incomplete (AC-43), and the trader can retry it (AC-46).
- 6.3 The model ends a reply at its output limit → the reply is kept, marked cut off, and stays in the history (AC-44).
- 6.4 The model refuses (stop reason `refusal`) → the reply shows that the model ended it; the ledger records the call; the model does not see the message or the reply again (AC-45).
- 6.5 A tool call has invalid arguments or an unknown tool name → the tool call shows as failed and the model gets the error as the tool result.
- 6.6 A ledger write fails → the reply is still shown; the error is logged with the trader and request ID.
- 6.7 `asst notify` for an unknown trader ID → exit 1, nothing stored.
- 6.8 A trader logs in on a second device → both sessions stay valid.
- 6.9 OpenRouter reports no cost for a call, a stopped one included → the entry's cost is empty, the entry is marked incomplete (AC-43) and the log says so; `asst usage` counts it as incomplete, never as a cost of 0.
- 6.10 The isolation check fails on a deploy → the deploy fails (AC-41) and the new version stays up; nothing is rolled back by itself **[P]**.

## 7. Non-functional requirements

- 7.1 Security: passwords are stored only as a salted slow hash; the session cookie is HttpOnly, SameSite and, on HTTPS, Secure; requests that change state are accepted only from the chat app's own origin; API keys, passwords and session tokens never appear in logs, the UI, the model's context or git.
- 7.2 Observability: JSON log lines with trader ID, chat ID and provider request ID; never message text, thinking or tool results **[P]**.
- 7.3 Cost: requests are built so the provider's prompt cache can serve the instructions and a chat's earlier turns (AC-31). When a chat's second message goes to Anthropic within 5 minutes of the first (the default cache lifetime), and the prompt is above the model's minimum cacheable length (512 tokens on `claude-sonnet-5-6`; Anthropic prompt-caching docs, read 2026-12-24), its ledger entry shows cache-read tokens; the opt-in smoke test (7.4) proves it.
- 7.4 Tests: unit and integration tests use a scripted fake model; no test calls a paid provider except an opt-in smoke test behind a marker.

## 8. Inputs (provenance)

- 8.1 Trader messages and the chat's history — [deterministic: SQLite chats, written by this feature]
- 8.2 Claude API (Messages, streaming) — [new: 1 LLM call per model round of a reply, so 1 per trader message or retry plus 1 per tool round; capped by AC-22; the isolation check makes none] *Changed after this spec was done, by `A1-runtime-limits` 8.4, 2026-12-26: up to 500 rounds per reply, bounded by the budget.*
- 8.3 OpenRouter chat API — [external: OpenRouter, same calls as 8.2, `local` target only (AC-34)] *Changed after this spec was done, by `A1-evals` D-2 (AC-20), 2026-12-27: the replies stay on `local` only; the eval tone judge, which reads only made-up eval conversations, may call OpenRouter on every target, `server` included.*
- 8.4 Assistant instructions — [deterministic: version-controlled files in `assistant/`]
- 8.5 Price table — [deterministic: service config in the repo]
- 8.6 Trader IDs, passwords and user profile IDs — [deterministic: `asst` CLI input by the admin]
- 8.7 Provider, model and keys — [deterministic: `deploy/targets/<target>.env`]
- 8.8 `current_time` — [deterministic: system clock]
- 8.9 Chat look — [reused: assistant-ui's standard layout and shadcn/ui, with the colours and type of `backtester/web/DESIGN.md`] *Changed after this spec was done, by `A1-chat-restyle` D-1, 2026-12-27: the chat's look is `assistant/web/DESIGN.md` and its artboards.*
- 8.10 User profile facts (header name, `uprof_` IDs, creation needs a Workload Identity Federation or OAuth credential with `workspace:developer`, own usage needs no profile) — [reused: Anthropic docs, 2026-12-24]

## 9. Untrusted inputs

- 9.1 Trader messages — length-checked (AC-21); sent to the model only as user content, never inside the instructions; shown as text or escaped markdown; never run.
- 9.2 Model output (reply text, thinking summaries, tool arguments) — rendered as markdown with HTML shown as text (AC-40); tool arguments validated against the tool's schema before the tool runs (6.5); never run or followed by our code beyond calling a listed tool.
- 9.3 Login form fields — the trader ID is checked against the ID pattern before any lookup; the password is never logged or echoed.
- 9.4 Provider responses (error texts, OpenRouter's cost field) — parsed as typed fields; numbers validated (6.9); raw error text goes to the log, never into the chat or the model's context.

## 10. Decisions

- **D-1** Our own web chat app, like a modern AI chat: streamed replies, readable thinking summaries, tool-call activity, chat list and history, new and switch chat, rich cards inside messages; on desktop and mobile. The A0.3 "chat app" is this web app (founder, 2026-12-24). Why: alerts, backtest results and coaching need rich, linkable messages, and a messenger bot with commands is not enough. Rejected: a messenger bot (Telegram and the like) — commands and plain text only; the OpenClaw Control UI — an operator console, not a trader app.
- **D-2** Our own agent loop on the Claude API inside our Python service; OpenClaw is dropped, and with it options a and b of A0.2.5 (founder, 2026-12-24). Separation between traders lives in our code: login → trader ID → only that trader's chats, memory and data. Why: OpenClaw's docs say session ownership is "not a security boundary", so isolation would rest on per-trader agents and config we don't control. Rejected: OpenClaw a and b; Claude Managed Agents — their sessions ignore the user profile header (D-5); the Claude Agent SDK — the header applies per process, so one process per trader.
- **D-3** Minimal login from the start, for `assistant` only: an exception to ARCH-5.2's "no login" (founder, 2026-12-24). The admin creates traders with the `asst` CLI; a trader logs in with trader ID and password. Built so more users can be added later (ARCH-7.1). Why: a public chat would let anyone spend our model credits, and the trader ID that isolation and the ledger need comes from the login. Rejected: no login, or one shared password at the proxy — no trader ID; sign-up and email reset — nothing to sell yet (BIZ-11). `implement` adds the exception to ARCH-5.2.
- **D-4** Claude through the founder's `ANTHROPIC_API_KEY`, set per target in `deploy/targets/<target>.env`; only `.env.example` placeholders are committed. The model sits behind a small interface in our code, with Anthropic as the first implementation (founder, 2026-12-24). Why: the provider can change without touching the loop, and tests use a fake. Rejected: calling the Anthropic SDK straight from the loop — no seam for OpenRouter or the fake.
- **D-5** No OpenRouter in production (founder, 2026-12-24). Why: through a gateway every trader's request reaches Anthropic under one account, so one trader's misuse could get the whole account restricted or banned and every trader would lose the assistant. With an Anthropic user profile per trader (`anthropic-user-profile-id`), Anthropic can restrict only that trader, and profiles work only with direct calls on our own account. Profiles are added when a second trader joins (ARCH-7.1); this spec keeps room for them (AC-36–AC-38). Creating them needs a Workload Identity Federation or OAuth credential with the `workspace:developer` scope, not the API key, and the founder's own use needs none. Rejected: OpenRouter or any gateway for production traffic. *Changed after this spec was done, by `A1-evals` D-2 (AC-20), 2026-12-27: the rule covers traders' requests; the eval tone judge, which reads only made-up eval conversations, may run on OpenRouter on every target.*
- **D-6** OpenRouter is allowed as a second implementation, for (a) a temporary model choice during development, such as a cheap DeepSeek model, and (b) other needs, such as running evals across models; with made-up data only, never real trader data (founder, 2026-12-24). Evals that gate a deploy always run on the production model. Unit tests use a scripted fake model. Why: cheap iteration without the account risk of D-5. Enforced by AC-34.
- **D-7** We pay the model provider. From day one, every model call is recorded in our database: trader, purpose (`chat`, `alert`, `brief`, `eval`), model, input and output tokens, cache tokens, cost, request ID and time (founder, 2026-12-24). Subscription plans, per-trader caps and payment come later. Why: traders will pay us, and alerts and drawdown warnings must not stop when a trader's credit runs out. Rejected: traders paying the provider directly (their own key, OpenRouter login, Anthropic Linked billing) — for that reason. *Changed after this spec was done, by `A1-runtime-limits` D-1, D-2, 2026-12-26: per-trader caps come now, as a monthly budget in USD that stops only calls of purpose `chat`; plans and payment still come later.* *Changed after this spec was done, by `A2-discipline` AC-35 (D-7), 2026-12-28: calls have purpose `review` too.* *Changed after this spec was done, by `A2-challenge-guard` AC-23 (D-4), 2026-12-28: calls have purpose `warning` too.*
- **D-8** **[P]** Chats (messages, thinking summaries, tool calls and results) are stored in the service's SQLite, keyed by trader ID, and each model request is built from that store. Why: isolation and deletion (BIZ-8.4) stay in our code, and the provider can be swapped (D-4). Rejected: provider-side conversation state — ties chats to one provider and one account.
- **D-9** **[P]** The chat app is a React single-page app built with assistant-ui and shadcn/ui, served by the `assistant` service. It uses assistant-ui's standard layout with the colours and type of `backtester/web/DESIGN.md`; this spec needs no `assistant/web/DESIGN.md`. The Claude Design round comes after this spec and before block 5 (`assistant/main-spec` D-11); the accepted cost is that some chat screens may be restyled in block 5. Why: the same stack and rules as `backtester`'s web UI (skill `react-spa`), and assistant-ui already has the chat parts D-1 lists. Rejected: Next.js — a second server runtime; a design round before this spec — there is little to design yet, and the distinctive screens (backtest result cards, Settings) are in block 5. *Changed 2026-12-24 (founder): the design round moved from before this spec to after it.* *Changed after this spec was done, by `A1-chat-restyle` D-1, 2026-12-27: block 1's screens follow `assistant/web/DESIGN.md` and its artboards in place of assistant-ui's standard layout; the React, assistant-ui and shadcn/ui stack stays.*
- **D-10** **[P]** The assistant's instructions are version-controlled files in `assistant/`, the same for every trader, and come first in each request (AC-31); a trader's own settings and instructions (block 5, `assistant/main-spec` D-10) follow them. Why: a change to behaviour for every trader goes through review, a deploy and the evals; the shared part stays cacheable (7.3). Rejected: instructions edited at run time in the UI by the admin — an untested change would reach every trader at once.

## 11. Open questions

_None._
