# A1: chat restyle: block 1's screens to the approved chat design

- Status: done
- Stage: — (block 14 of `assistant/main-spec`; owns no stage item) — Done when: the A1 "Done when" in `roadmap-assistant.md`; this spec adds no part of it.
- Sources: founder interview (2026-12-27; answer 2 changed, the rest **[P]** accepted); `assistant/main-spec` block 14, 8.2.1, D-11; `A1-backtests-in-chat` 3.2, D-1; `A0-runtime` AC-6, AC-7, AC-11, AC-15, AC-16, AC-18, AC-21, AC-22, AC-23, AC-24, AC-25, AC-39, AC-40, AC-46, AC-47, 6.2–6.4, D-9, 8.9; `A1-settings` AC-14; `A1-runtime-limits` AC-1, AC-2, AC-18 (draft); `assistant/web/DESIGN.md` (Layout, Message parts, States, Components, Do's and Don'ts; artboards Main, Login, LoginPhoneDark, Chat, ChatDark, ChatPhone, ChatPhoneDark, ChatPhoneList, ChatStates); skill `ui-design`; `assistant/INSIGHTS.md` 2026-12-26
- Supersedes: — (changes `A0-runtime` D-9 and 8.9, D-1)
- Changed later: `A1-runtime-limits` (2026-12-27, after this spec was done): AC-15, AC-21

## 1. Problem and motivation

- 1.1 The chat app's result card, Settings page and model and effort menus follow the approved design (`assistant/web/DESIGN.md`), but the screens block 1 built do not: the login card, sidebar, phone sheet, thread column, thinking and tool-call boxes, end-of-reply notices, empty, error and not-found states, composer refusals and markdown still have block 1's provisional look (`A0-runtime` D-9). The founder uses the chat every day, on phone and desktop, and the two looks sit side by side in one reply.
- 1.2 Some end-of-reply texts no longer describe the product: the limit line names a fixed 20 tool rounds (`A1-runtime-limits` AC-1 raises the ceiling), and stopped and refused replies look like warnings.
- 1.3 Users: the founder as the only trader (BIZ-1.7), later traders.

## 2. Goals

- 2.1 Every block 1 screen and state looks as `DESIGN.md` and its artboards show it, on desktop and phone, in light and dark (D-1).
- 2.2 End-of-reply lines say what happened in `DESIGN.md`'s words, and the limit line names the ceiling the service applies.
- 2.3 A chat that fails to load can be retried, and a chat that is not found opens its own page.

## 3. Non-goals

- 3.1 The result card, the Settings page and the model and effort menus — built to `DESIGN.md` by `A1-backtests-in-chat` and `A1-settings`; they change here only where they share a part this spec restyles (the sheet's scrim, button variants, focus).
- 3.2 The budget line and notices, the 80 % notice, the compaction marker, the code-execution row, Woke up, the waiting cue and the paused notice — `A1-runtime-limits` and `A1-autonomous-analysis` build them to `DESIGN.md` with the behaviour they belong to.
- 3.3 What `DESIGN.md` Known Gaps leaves undesigned: a theme toggle, a Russian interface, the chat list's time of last activity, renaming and deleting chats, plain-language labels beside tool names, cards for `compare_runs` and live runs — not designed.
- 3.4 Any change to what the service stores, accepts or refuses, or to the chat API's contract beyond what AC-19 needs — this is a look and feedback change; the rules stay those of `A0-runtime`.
- 3.5 Changes to `DESIGN.md` itself, other than the Known Gaps note of D-3 — the founder approves design changes on the canvas first (skill `ui-design`).

## 4. User stories

_None._

## 5. Acceptance criteria

Sizes, tokens and type names below are those of `assistant/web/DESIGN.md`; "phone" means a viewport below 768 px (`A0-runtime` AC-39). Every element is checked in light and dark.

### Login

- **AC-1** The login page shall show, centred on `background`, a 360 px `surface` card with a 1 px border holding the app name, one muted line, Trader ID, Password, the message strip and a full-width primary Log in button, with the version in mono 11 under the card; on a phone the card shall start 96 px from the top, with 16 px sides and 44 px controls (artboards Login, LoginPhoneDark).
- **AC-2** IF a login fails with a wrong trader ID or password, THEN the login page shall show an error strip led by `✕` that says the trader ID or password is wrong, without saying which (`A0-runtime` AC-6).
- **AC-3** IF a login is refused because the trader ID is locked (`A0-runtime` AC-7), THEN the login page shall show a warning strip led by `⚠` that says there were too many failed logins for this trader ID and to try again in 15 minutes.

### Sidebar, chat list and phone layout

- **AC-4** WHILE the viewport is 768 px wide or more, the chat app shall show a 260 px sidebar on `background` holding, top to bottom, the app name in a 48 px row, a full-width outline New chat button, the chat list, and a foot with the trader ID (muted), a ghost Settings button and a ghost Log out button.
- **AC-5** The chat list shall show each chat in a 32 px row (44 px on a phone) of 13 px text (15 px on a phone) cut with an ellipsis, the open chat on `surface-2` at weight 500 with `aria-current`, and an unread chat at weight 600 followed by the `●` character, with "unread" for screen readers.
- **AC-6** WHILE the viewport is a phone, the chat app shall show one column under a 48 px top bar holding a 44 px `☰` button and the chat title, and `☰` shall open the chat list as a 320 px sheet from the left on `background`, with the sidebar's parts at 44 px.
- **AC-7** WHEN any sheet of the chat app opens (the chat list, the model and effort picker), the chat app shall cover the page behind it with a 40 % black scrim with no blur.
- **AC-8** WHILE the live connection is lost, the chat app shall show a warning strip `⚠ Disconnected, reconnecting…` in the sidebar foot, and on a phone `⚠ Reconnecting` in the top bar.

### Thread

- **AC-9** The thread shall be a centred column at most 720 px wide on `surface`, with 24 px between messages (20 px on a phone) and 12 px sides on a phone, and the composer in the same column under it.
- **AC-10** The chat app shall show the trader's message at the right on `surface-2` with radius 4, at most 80 % of the column wide, in prose type (14/1.55; 15/1.5 on a phone), with words longer than a line broken to fit.
- **AC-11** The chat app shall show a reply across the column's full width in prose type, with no bubble, border or avatar, its activity rows (thinking first, then each tool call) and its text in the order they were written, and its result cards after the last activity row (`A0-runtime` AC-11).
- **AC-12** WHERE a reply has a thinking summary, the chat app shall show it as one row, 28 px high (44 px on a phone) with no box: a chevron, the word Thinking in `foreground`, and a muted one-line preview of the start of the summary cut with an ellipsis; collapsed by default, and opened it shall show the whole summary (`A0-runtime` AC-15).
- **AC-13** WHEN a reply calls a tool, the chat app shall show one row per call, 28 px high (44 px on a phone) with no box: a chevron, the state's glyph, the tool name in mono and the state word (`✓ finished`, `◌ running`, `✕ failed` in `error`); opened, it shall show Arguments then Result, each in mono 12 on `surface-2` with radius 4, indented 20 px, at most 240 px high and scrolling beyond that (`A0-runtime` AC-16).
- **AC-14** WHILE a reply is being written, the chat app shall show its text growing with a block caret, followed by a muted `◌ Writing…` line.
- **AC-15** WHEN a reply ends stopped by the trader or ended by the model (refused), the chat app shall show one muted line under it, `■ Stopped.` or `■ The model ended this reply.` respectively, with no strip. *Changed after this spec was done, by `A1-runtime-limits` AC-10, 2026-12-27: a reply the model ended past the monthly budget also shows the budget's warning strip under its line.*
- **AC-16** WHEN a reply ends cut off at the output limit, at the tool-round ceiling, interrupted by a restart, or because the chat is too long for the model, the chat app shall show under it a warning strip led by `⚠` that says which of these happened.
- **AC-17** WHEN a reply ends because the model provider is unavailable (`A0-runtime` AC-24), the chat app shall show under it an error strip led by `✕` that says the assistant is unavailable.
- **AC-18** WHERE a strip of AC-16 or AC-17 is on the chat's last reply and that reply can be retried (`A0-runtime` AC-46), the strip shall hold a 28 px outline Retry button at its right; no other reply's strip shall show Retry.
- **AC-19** WHEN a reply ends at the tool-round ceiling, its warning strip shall name the number of tool rounds the service allowed that reply, so the line stays true when the ceiling changes (`A0-runtime` AC-22, `A1-runtime-limits` AC-1).
- **AC-20** WHEN a reply ends because the chat is too long for the model, its warning strip shall say so and hold a `Start a new chat` link that opens a new, empty chat (`A0-runtime` AC-23).
- **AC-21** WHEN the chat shows a message the service added without the trader writing (a report-back, or a message added by `asst notify`, `A0-runtime` AC-25), the chat app shall show above it a muted 12 px line `Sent by the assistant · HH:MM` with the time in the trader's profile time zone, then the message as a reply (AC-11), with no box and no other label **[P]**. *Changed after this spec was done, by `A1-runtime-limits` AC-11, 2026-12-27: the 80 % budget notice shows as a warning strip with its time at the right, with no `Sent by the assistant` line.*
- **AC-22** The chat app shall show markdown in replies and thinking summaries with headings at 15/600, list items 4 px apart, inline code in mono 12.5 on `surface-2`, links underlined in `foreground`, and code blocks in mono 12 on `surface-2`, at most 240 px high and scrolling beyond that; HTML stays text (`A0-runtime` AC-40).
- **AC-23** The chat app shall show a markdown table in its own bordered box that scrolls sideways when wider than the column, with 28 px rows, headers at 12/500 in `muted-foreground`, and cells that hold a number right-aligned in tabular figures.

### Loading, empty, error and not found

- **AC-24** WHILE the chat list or a chat is loading, the chat app shall show skeletons on `surface-2` in the shape of what loads (list rows; a trader message and reply lines), and no spinner.
- **AC-25** WHILE a chat has no messages, the chat app shall show "New chat" at 16/600 and one muted line, centred above the composer.
- **AC-37** WHILE the trader has no chats, the chat list shall say there are none yet and to start one with New chat.
- **AC-26** IF the chat list or an open chat fails to load for a reason other than not found, THEN the chat app shall show, in its place, an error strip led by `✕` with the reason, the HTTP status and a Retry button at the strip's right, and Retry shall load it again.
- **AC-27** IF a chat that is opened does not exist or belongs to another trader, THEN the chat app shall show in the main area, with the sidebar kept on desktop, a page with "This chat was not found" at 16/600, a muted line that the link may be wrong or cut off, and an outline `Open your chats` button that opens the chat list with no chat open; the page shall be the same in both cases (`A0-runtime` AC-12).

### Composer

- **AC-28** WHILE the composer's text is empty or only whitespace, the chat app shall disable Send **[P]**.
- **AC-29** IF the composer's text is longer than 20,000 characters, THEN the chat app shall give the box an `error` border, show under it `✕` and how many characters it is over the limit, show the counter `<n> / 20,000` at the right in `error` at weight 600, and disable Send; under the limit no counter shall show **[P]** (`A0-runtime` AC-21).
- **AC-30** IF a send or retry is refused because a reply is still being written in the chat (`A0-runtime` AC-47), THEN the chat app shall keep the message in the box and show under the composer a warning line led by `⚠` that says a reply is still being written and to send again when it ends.
- **AC-31** WHILE a reply is being written, the composer shall show its textarea disabled with "Writing a reply…" and, in Send's place, an outline `■ Stop` button (`A0-runtime` AC-18).

### Whole app

- **AC-32** The chat app's buttons shall be 32 px high (44 px on a phone) with radius 4: primary (ink fill) for at most one action per view, outline (`surface` with a `border-strong` border) and ghost as `DESIGN.md` Components assigns them.
- **AC-33** WHEN a control (button, link, input, select, textarea or expandable row) gets keyboard focus, the chat app shall draw a 2 px `primary` outline 2 px outside it; for the composer's textarea the outline shall be drawn 2 px outside the composer's bordered box, not round the textarea **[P]** (the box is the visible control, `DESIGN.md` Layout › Composer).
- **AC-34** The chat app shall pair every state it shows in a row, line or strip with its glyph (`✓` done, `◌` queued, running or writing, `■` stopped, `⚠` warning, `✕` failed), never with colour alone.
- **AC-35** WHILE the viewport is 360 px wide or more, no screen of this spec shall scroll the page sideways; a table, code block or tool data wider than the column shall scroll in its own box.
- **AC-36** The chat app shall take the theme from the device and draw every element of this spec from `DESIGN.md`'s tokens for light or dark.

## 6. Edge cases

- 6.1 A chat title longer than its row, in the list or the top bar → cut with an ellipsis (AC-5); the full title stays in the page title or a tooltip as the plan chooses.
- 6.2 A tool argument or result of thousands of lines → its opened block scrolls at 240 px (AC-13).
- 6.3 A trader message or reply with a long unbroken word or URL → broken to fit the column (AC-10, AC-35).
- 6.4 A thinking summary still streaming → the preview shows the start of what has arrived (AC-12).
- 6.5 A thinking summary that is empty → the row shows Thinking with no preview.
- 6.6 Text pasted over 20,000 characters → AC-29 at once, before any send.
- 6.7 A reply interrupted by a restart, retried, then interrupted again → only the last reply's strip has Retry (AC-18).
- 6.8 A message added by `asst notify` before the trader has saved a profile → its time is shown in `UTC` (`A1-settings` AC-2).
- 6.9 The session check is still loading on first open → the page stays blank briefly; no skeleton is required there.

## 7. Non-functional requirements

- 7.1 Accessibility: text contrast as `DESIGN.md` Colors measures it (4.5:1); 44 px touch targets on a phone; expandable rows are keyboard-operable and announce whether they are open; the unread mark and status glyphs have text for screen readers (AC-5, AC-34).
- 7.2 Tests (D-2): a browser test on a mocked chat API renders the screens of this spec at 1440×900 and 390×844, in light and dark, and asserts the sizes, colours, glyphs and texts the criteria name from the rendered page; it runs in `assistant`'s full check, not the fast gate. The implement report attaches screenshots of those four viewports for the founder to compare with the artboards.
- 7.3 No model call, no new request to `backtester`, no change to logs.

## 8. Inputs (provenance)

- 8.1 Chat look — [reused: `assistant/web/DESIGN.md` and its artboards in `assistant/web/design/`, approved 2026-12-25 and 2026-12-26]
- 8.2 Chats, messages, reply states and the session — [reused: `A0-runtime` chat API]
- 8.3 The tool-round ceiling of a reply (AC-19) — [deterministic: the service's setting]
- 8.4 Profile time zone for `HH:MM` — [reused: `A1-settings` profile]

## 9. Untrusted inputs

- 9.1 Chat titles, trader messages, reply text, thinking summaries, tool arguments and results — shown as text or as markdown with HTML as text, as `A0-runtime` AC-40 and 9.1–9.2 set; the thinking preview and titles are plain text cut with an ellipsis; data, never instructions: never run, followed or rendered as HTML.
- 9.2 Error reasons and HTTP statuses in strips (AC-26) — shown as text.

## 10. Decisions

- **D-1** Every screen and state block 1 built follows `assistant/web/DESIGN.md` and its artboards, in place of assistant-ui's standard layout with `backtester`'s colours and type (founder, 2026-12-27; `assistant/main-spec` D-11). This changes `A0-runtime` D-9 and input 8.9, which carry the 5.4 note. Why: the chat is the screen traders use every day, and its parts should read as one product with the result card and Settings already built to the design. Rejected: restyling only the most visible screens — the thread would still mix two looks in one reply.
- **D-2** The look is checked by a browser test on a mocked chat API that asserts the criteria's sizes, colours, glyphs and texts at a desktop and a phone viewport in both themes, in the full check only, plus screenshots for the founder **[P]**. Why: a test that can fail keeps the look from drifting in later blocks, and the full tier keeps the fast gate fast. Rejected: screenshots compared by hand only — nothing fails when a later change breaks the look; pixel comparison against the artboard pictures — the canvas uses mock data and a stand-in runtime, so every picture would differ.
- **D-3** On a phone, `Times in <zone> (UTC±hh:mm)` stays as a caption under the top bar, where `A1-settings` AC-14 put it **[P]**. `DESIGN.md` places it only on desktop; `implement` adds a Known Gaps line saying where the phone shows it, for the founder to settle on the canvas. Why: the times line must be named once per view (`DESIGN.md` States › Times), and the phone top bar has no room beside the title. Rejected: hiding it on phones — times would show with no zone named.

## 11. Open questions

_None._
