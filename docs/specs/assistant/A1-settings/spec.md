# A1: settings: the trader's profile, own instructions, and the model and effort picker

- Status: done
- Stage: — (block 13 of `assistant/main-spec`; starts gap 6.3, owns no stage item) — Done when: the A1 "Done when" in `roadmap-assistant.md`; this spec adds no part of it, and `A1-evals` (A1.4) checks tone against the profile it stores.
- Sources: founder interview (2026-12-26, all **[P]** answers accepted); `assistant/main-spec` block 13, 2.9, 3.2.1, 4.5.2, 4.5.3, 4.6.3, 4.8.2, D-10, D-12, gaps 6.3, 6.7; BIZ-2.2.5, BIZ-2.2.9, BIZ-2.2.11, BIZ-2.2.13, BIZ-5.6; BTS-1.45; ARCH-7.3, ARCH-7.6; `A0-runtime` AC-13, AC-17, AC-28, AC-31, AC-46, 3.9, D-6, D-10; `A1-backtests-in-chat` 3.1, AC-8, AC-18, AC-23 (as committed in `e56b6ac`); `A1-runtime-limits` 3.1; `A1-autonomous-analysis` AC-12; `assistant/web/DESIGN.md` (Settings, Composer, Model and effort; artboards Settings, SettingsPhoneDark, ComposerStates, ComposerPhone); Anthropic docs "Effort", "Models overview", "Pricing" and "Prefix checks on thinking blocks" (read 2026-12-26); `assistant/INSIGHTS.md` 2026-12-25
- Supersedes: —
- Changed later: `A3-morning-brief` (2026-12-29, after this spec was done): AC-3, AC-17, AC-18; `A3-reminders` (2026-12-29): AC-3, AC-17, AC-18

## 1. Problem and motivation

- 1.1 Every trader gets the same assistant: English or whatever language they write in, one tone, one level of detail, times in UTC, and `claude-sonnet-5-6` at `medium` effort for every message. The founder trades from Kyiv and writes in Russian; a later trader may want a stricter coach or their own way of being answered (BIZ-2.2.9, BIZ-2.2.13).
- 1.2 Run links open the run viewer in the browser's language, not the trader's (BTS-1.45).
- 1.3 A hard question may be worth a stronger model and a simple one a cheaper one, and only the trader knows which (main-spec D-12).
- 1.4 Users: the founder as the only trader (BIZ-1.7), later traders, and the assistant acting for a trader when asked in conversation (BIZ-2.2.11).

## 2. Goals

- 2.1 A trader sets language, tone, detail, time zone and their own free-text instructions on a Settings page in the chat app, and the next reply in any chat follows them.
- 2.2 The trader can change the same four fields in conversation; only the trader, on the Settings page, writes the instructions (main-spec D-10).
- 2.3 Times the chat app shows, and times the assistant writes, are in the trader's time zone with its UTC offset (main-spec 4.6.3).
- 2.4 Run links carry the trader's language (main-spec 4.5.3).
- 2.5 The trader picks the model and effort for the messages they send, from the priced models (main-spec D-12).

## 3. Non-goals

- 3.1 The other profile fields of BIZ-2.2 (style, risk rules, alerts and the rest), and onboarding — A4.2 fills the same profile later (main-spec 6.3).
- 3.2 Languages other than English and Russian in the profile — the run viewer has only these two (BTS-1.45), so `?lang=` would mean nothing for a third; the trader can still ask for another language in a message (AC-11).
- 3.3 A Russian chat app interface — the chat app's own words stay English (`A0-runtime` 3.9); Language changes what the assistant writes and the run viewer it links to.
- 3.4 `claude-haiku-5-5` in the picker — its price changes for the whole request above 100k prompt tokens, and the price table holds one price per token kind (`A0-runtime` AC-28), so its calls could not be priced exactly; it joins when the price table holds tiers.
- 3.5 Showing which model and effort answered each reply, and recording the effort in the usage ledger — not designed (`DESIGN.md` "Not designed in round 2"); the ledger already records the model per call.
- 3.6 An admin CLI to read or set a trader's profile — the trader sets it; minimal first.
- 3.7 A warning when the trader leaves the Settings page with unsaved changes — minimal first.
- 3.8 Behaviour evals of tone and language — `A1-evals` (A1.4); they test only our default, never a trader's own instructions (main-spec D-10).
- 3.9 Profile tools inside code execution — `A1-autonomous-analysis` D-4 names the tools code may call.

## 4. User stories

- 4.1 As the founder, I open Settings, choose Russian, Strict, Short and `Europe/Kyiv`, write two lines on how I want backtests reported, save, and the next reply in my open chat is in Russian and starts the way I asked.
- 4.2 As a trader, I write "answer in more detail from now on"; the assistant changes my Detail to Detailed and says so.
- 4.3 As the founder, I switch to Opus 5.6 at `high` for a hard robustness question, and back to Sonnet for small talk; my choice is still there in a new chat and on my phone.

## 5. Acceptance criteria

### Profile and Settings page

- **AC-1** The trader profile shall hold, per trader, a language (`en` or `ru`), a tone (`soft` or `strict`), a detail level (`short` or `detailed`), an IANA time zone, and free-text instructions of at most 1,500 characters. (covers BIZ-2.2.5, BIZ-2.2.9, BIZ-2.2.13)
- **AC-2** WHILE a trader has never saved a profile, the service shall use English, Soft, Short, `UTC` and no instructions for that trader **[P]**. (covers BIZ-5.6)
- **AC-3** WHEN a trader opens Settings, the chat app shall show the trader's saved profile in the form that `assistant/web/DESIGN.md` "Settings" lays out: Language (English, Russian), Tone (Soft · Strict), Detail (Short · Detailed), Time zone, and Your instructions with the counter `n / 1,500`. (covers BIZ-2.2.13) *Changed after this spec was done, by `A3-morning-brief` AC-4 (D-4), 2026-12-29: the form has a Morning brief row too, after Time zone.* *Changed after this spec was done, by `A3-reminders` AC-4 (D-5), 2026-12-29: the form has a Market dates row and a News warnings row too, after Morning brief.*
- **AC-4** The Time zone control shall offer every IANA time zone, each shown with its current UTC offset (`Europe/Kyiv · UTC+02:00`).
- **AC-5** WHEN the trader saves, the service shall store the whole form for that trader, and the page shall show `✓ Saved at HH:MM` in the saved time zone.
- **AC-6** WHILE the form differs from the values the page showed when it was opened or last saved, the page shall show `Unsaved changes` and offer Discard changes, which restores those values.
- **AC-7** IF the instructions are longer than 1,500 characters, THEN the page shall disable Save and say how many characters are over the limit, and the service shall refuse such a save and store nothing.
- **AC-8** IF a save fails, THEN the page shall show the reason and the HTTP status, and keep the trader's unsaved changes in the form.
- **AC-9** WHEN the trader saves instructions that are empty or only whitespace, the service shall store the trader as having no instructions.

### What the profile changes

- **AC-10** WHEN the service builds a model request for a trader, it shall put the trader's profile (language, tone, detail, time zone) and then the trader's instructions, if any, after the assistant instructions and the model facts and before the chat's messages (`A0-runtime` AC-31, `A1-backtests-in-chat` AC-8).
- **AC-11** The assistant instructions shall state, as principles with defaults (main-spec D-14), that the assistant writes in the profile's language unless the trader asks for another in a message, that Soft is a supportive coach (BIZ-5.6) and Strict points out mistakes and broken rules plainly, that Short keeps replies brief unless the trader asks for more and Detailed explains fully, and that times it writes are in the profile's time zone with their UTC offset. (covers BIZ-2.2.9)
- **AC-12** WHEN a trader saves a profile or the assistant changes it, the service shall build every reply started for that trader afterwards, in any chat, with the new values, and finish a reply already running with the profile it started with **[P]**; that reply learns an `update_profile` change from the tool's result (AC-18).
- **AC-13** WHEN the model calls `current_time`, the service shall return the current date, time and weekday in UTC, and the same in the trader's time zone with that zone's name and UTC offset. (covers BIZ-2.2.5)
- **AC-14** The chat app shall show every time it shows (the top bar's `Times in <zone> (UTC±hh:mm)`, result cards, notices, the Settings status) in the trader's profile time zone, named with its UTC offset as `DESIGN.md` "Times" says. (covers ARCH-7.6)
- **AC-15** The service shall add `lang=` with the trader's profile language to every run viewer link the trader can open from a chat (a result card's `Open run`, a report-back, a link in a tool result the model reads), and leave the rest of the `link` that `backtester` returned unchanged. (covers BTS-1.45)

### Profile in conversation

- **AC-16** WHEN the service builds a model request for a chat reply, it shall offer the model `get_profile` and `update_profile` beside the tools it already offers.
- **AC-17** WHEN the model calls `get_profile`, the service shall return the session trader's language, tone, detail level and time zone, and not the instructions. *Changed after this spec was done, by `A3-morning-brief` AC-3 (D-4), 2026-12-29: `get_profile` returns the brief time too.* *Changed after this spec was done, by `A3-reminders` AC-3 (D-5), 2026-12-29: `get_profile` returns market dates, the news warning lead and the news currencies too.*
- **AC-18** WHEN the model calls `update_profile` with one or more of language, tone, detail level and time zone, the service shall store the valid values for the session trader and return the profile as stored; IF a value is not one AC-1 allows, THEN it shall store nothing and return an error that names the field. (covers BIZ-2.2.11) *Changed after this spec was done, by `A3-morning-brief` AC-2 (D-4), 2026-12-29: `update_profile` also takes the brief time, `HH:MM` or `off`.* *Changed after this spec was done, by `A3-reminders` AC-2 (D-5), 2026-12-29: `update_profile` also takes market dates, the news warning lead and the news currencies.*
- **AC-19** The `update_profile` tool shall have no argument for the instructions, and no tool shall change a trader's instructions. (main-spec D-10)

### Model and effort

- **AC-20** The model menu shall list the Anthropic models that have a row in the price table (`A0-runtime` AC-28), each with its display name and model ID, the target's `MODEL` marked default (AC-24); the price table shall hold `claude-fable-5-2`, `claude-opus-5-6` and `claude-sonnet-5-6` at the prices Anthropic lists (8.6).
- **AC-21** The effort menu shall list the chosen model's effort levels from `config/prices.json` (8.6), `medium` marked default for every model; for the three models of AC-20 these are `low`, `medium`, `high`, `xhigh` and `max` (8.6).
- **AC-22** WHEN a trader sends a message or retries a reply, the service shall make that reply's model calls with the model and effort chosen in the composer at that moment; a reply already running keeps its model and effort.
- **AC-23** The model and effort choice shall be kept per trader on the server, so it stays after a reload, in a new chat and on another device; the menus' foot line shall say it applies to the trader's next messages.
- **AC-24** WHILE a trader has never chosen a model or effort, the service shall use the target's `MODEL` (`A0-runtime` AC-32, AC-33) and `medium`; this is the default model and effort everywhere in this spec. (main-spec D-12)
- **AC-25** IF a trader's saved model no longer has a row in the price table, or the saved effort is not among the chosen model's levels, THEN the service shall use the default model (`MODEL`) or effort (AC-24) for the next message, and the menus shall show what it uses.
- **AC-26** IF a request names a model or an effort that AC-20 and AC-21 do not offer, THEN the service shall refuse it with no model call and store nothing.
- **AC-27** WHERE `MODEL_PROVIDER` is `openrouter`, the model menu shall show only the target's `MODEL`, there shall be no effort menu, and every reply shall use `MODEL`.
- **AC-28** The service shall use the default model and effort (AC-24) for proactive messages and the deploy-gating evals, whatever a trader chose; wake-up turns use the model and effort of the message that started the task (`A1-autonomous-analysis` AC-12). (main-spec D-12)

### Isolation

- **AC-29** The service shall read and change only the session trader's profile and model and effort choice; no request names another trader's. (covers BIZ-1.2, BIZ-10.5)
- **AC-30** WHEN the isolation check (`A0-runtime` AC-13) runs, it shall also try, as each test trader, to read and change the other's profile and model and effort choice, and fail if either is returned or changed. (covers BIZ-1.2, BIZ-10.5)

## 6. Edge cases

- 6.1 The assistant changes the profile while the Settings page is open → the page keeps the values it showed; the later save wins **[P]**.
- 6.2 Two tabs save different profiles → the later save wins.
- 6.3 The trader writes in Russian with Language English → the assistant answers in English by default and may follow the trader when asked (AC-11).
- 6.4 A time zone changes its offset (DST) → times show the offset that applied at each time shown; the label in the select shows today's offset.
- 6.5 A run link that already has a query string → `lang=` is added to it (AC-15); a link that is null stays absent (`A1-backtests-in-chat` AC-18).
- 6.6 A report-back line (no model call, `A1-backtests-in-chat` AC-23) → its text is chat app text and stays English (3.3); its link carries `lang=`.
- 6.7 The trader's instructions ask the model to estimate numbers → our tools still return only real results and our default never estimates; what the model writes under them is the trader's choice (D-2).
- 6.8 Fable 5.2's own default effort is `high` → the picker still defaults to `medium` (AC-21); `high` is sent only when chosen.
- 6.9 Saving a profile changes what follows the instructions in that trader's requests → the next request misses the prompt cache for the trader's part and later; the shared instructions and facts stay cached (`A0-runtime` 7.3). The trader's older chats also lose the assistant's earlier thinking, as after an instructions deploy: the provider refuses (400) replayed thinking blocks that follow changed content (`assistant/INSIGHTS.md` 2026-12-25), which is also why a running reply keeps its profile (AC-12).
- 6.10 The trader changes Language → run links already in their chats keep the `lang=` they got; links that arrive afterwards carry the new language **[P]**, because the service adds `lang=` once, when it gets the link, and the model's history must be sent back unchanged. Rejected: cards following the current language when shown — a second mechanism in the chat app.

## 7. Non-functional requirements

- 7.1 Security: the instructions are written only by the logged-in trader through the Settings page; the Settings save is a state-changing request accepted only from the chat app's own origin (`A0-runtime` 7.1).
- 7.2 Observability: log lines for a profile save and an `update_profile` call with the trader ID and the fields changed; never the instructions' text (`A0-runtime` 7.2).
- 7.3 Cost: the profile and instructions follow the shared instructions and facts, so the shared part stays cached across traders (`A0-runtime` 7.3); a stronger model costs what the price table says and counts in the budget (`A1-runtime-limits`).
- 7.4 Tests: a scripted fake model; no test calls a paid provider (`A0-runtime` 7.4).

## 8. Inputs (provenance)

- 8.1 Trader profile and instructions — [deterministic: SQLite, written by the Settings page and `update_profile`]
- 8.2 Model and effort choice — [deterministic: SQLite, written by the composer menus]
- 8.3 IANA time zone names and offsets — [deterministic: the time zone database of the service and the browser]
- 8.4 Run links — [reused: `A1-backtests-in-chat`, the `link` field `backtester` returns]
- 8.5 Model calls — [new: 0 LLM calls of its own; the trader's replies cost what the chosen model's price table row says, `A0-runtime` 8.2]; `get_profile` and `update_profile` add tool rounds only when the model calls them
- 8.6 Offered models with their prices, display names and effort levels, kept in `config/prices.json`, one row per model with its four prices, `name` and `efforts` **[P]**, a config file people write (overlay 9.2); a separate `config/models.json` was rejected as a second list of models that can drift — [reused: Anthropic docs "Effort", "Models overview" and "Pricing", read 2026-12-26: all three models accept `low`, `medium`, `high`, `xhigh`, `max`; per million tokens input / output / cache read / 5-minute cache write: Fable 5.2 $8 / $40 / $0.20 / $10, Opus 5.6 $4 / $20 / $0.20 / $5, Sonnet 5.6 $2 / $10 / $0.10 / $2.50]
- 8.7 Default model on a target — [deterministic: `MODEL` in `deploy/targets/<target>.env`, `A0-runtime` AC-32]

## 9. Untrusted inputs

- 9.1 The trader's instructions — length-checked by the page and the service (AC-7); sent to the model only after our instructions, as that trader's own text, and only in that trader's requests; shown on the page as text, never as HTML; never run by our code. They may change the model's behaviour by design (D-1); they never change what code decides (main-spec 2.9).
- 9.2 Profile values from the page or from `update_profile` arguments the model writes — checked against AC-1's allowed values and the IANA zone list before storing (AC-18); a model-written argument never reaches the instructions (AC-19).
- 9.3 Model and effort from the composer — checked against the offered lists (AC-26).

## 10. Decisions

- **D-1** The trader's profile and instructions go after the assistant instructions and the model facts in every request for that trader, as main-spec D-10 decided; this spec adds the profile's four fields to the same place (AC-10). Why: our shared part stays first and cached, and the trader's own text can change only that trader's chats. Rejected: the profile in each user message — it would repeat in the history and be harder for the model to tell from the trader's words; profile changes appended as mid-conversation system messages at the end of each chat — it keeps earlier thinking and the cache after a change (6.9), but replaces this decision and AC-10 and adds stored per-chat messages.
- **D-2** Gap 6.7: ARCH-7.3 holds for everything we build and test — tools return only real results, and our default instructions never estimate; what the model writes under a trader's own instructions is that trader's choice (main-spec 2.9, D-10). `implement` adds this note to ARCH-7.3 and marks main-spec 6.7 settled by this decision (founder, 2026-12-26). Why: the trader may replace our default (BIZ-2.2.13), and we can't test their text. Rejected: refusing instructions that ask for estimates — it would need the model to judge the trader's text, and it contradicts BIZ-2.2.13.
- **D-3** The model and effort choice is per trader, kept on the server (founder, 2026-12-26). Why: it works like claude.ai, so a choice made once holds in every chat and device; the budget bounds a forgotten expensive choice (`A1-runtime-limits`). Rejected: per chat, with each new chat at the defaults — cheaper if a choice is forgotten, but the trader picks again in every chat.
- **D-4** Language is English or Russian only (founder, 2026-12-26). Why: run links must name a language the run viewer has (BTS-1.45). Rejected: any language for replies with run links falling back to English — two settings in one control, and a trader who writes in another language is already answered in it on request (AC-11).

## 11. Open questions

_None._
