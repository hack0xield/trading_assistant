---
colors:
  light:
    background: "#f7f8fa"
    surface: "#ffffff"
    surface-2: "#f1f3f5"
    border: "#e3e6ea"
    border-strong: "#cfd4da"
    foreground: "#16181d"
    muted-foreground: "#5f6672"
    primary: "#16181d"
    primary-foreground: "#ffffff"
    warning: "#8a6100"
    warning-bg: "#fff6dc"
    error: "#b42318"
    error-bg: "#fdecea"
    profit: "#0b7285"
    loss: "#c92a2a"
  dark:
    background: "#0b0c0e"
    surface: "#111316"
    surface-2: "#181b1f"
    border: "#24282e"
    border-strong: "#333941"
    foreground: "#e6e8eb"
    muted-foreground: "#9aa1ab"
    primary: "#e6e8eb"
    primary-foreground: "#111316"
    warning: "#e0b341"
    warning-bg: "#2a2310"
    error: "#f97066"
    error-bg: "#2c1513"
    profit: "#3bc9db"
    loss: "#ff6b6b"
typography:
  family: { sans: "Geist", mono: "Geist Mono" }
  numbers: tabular-nums
  page-title: { size: 20px, weight: 600 }
  title: { size: 16px, weight: 600 }
  prose: { size: 14px, weight: 400, line-height: 1.55 }
  stat: { size: 14px, weight: 500 }
  body: { size: 13px, weight: 400, line-height: 1.4 }
  label: { size: 12px, weight: 500 }
  caption: { size: 11px, weight: 400 }
  mono: { size: 12px, weight: 400 }
  phone: { prose: 15px, body: 15px, input: 16px, page-title: 18px }
rounded:
  default: 4px
  pill: none
spacing:
  grid: [4, 8, 12, 16, 24, 32]
  control-desktop: 32px
  control-phone: 44px
  sidebar: 260px
  thread-max: 720px
  result-card-max: 560px
components:
  button-primary: { fill: primary, text: primary-foreground, height: 32px, radius: 4px }
  button-outline: { fill: surface, text: foreground, border: border-strong, height: 32px }
  button-ghost: { fill: transparent, text: foreground }
  input: { fill: surface, border: border-strong, height: 32px, error-border: error }
  segmented: { border: border-strong, pressed: "primary fill, primary-foreground text" }
  trader-message: { fill: surface-2, radius: 4px, max-width: "80%", align: right }
  activity-row: { height: 28px, text: muted-foreground, name: "mono 12 foreground" }
  result-card: { fill: surface, border: "1px border-strong", max-width: 560px, shadow: none }
  strip-warning: { fill: warning-bg, text: warning }
  strip-error: { fill: error-bg, text: error }
  sheet: { fill: background, shadow: "0 12px 32px rgba(0,0,0,.24)" }
  menu: { fill: surface, border: "1px border-strong", shadow: "0 12px 32px rgba(0,0,0,.24)", item-height: 32px, chosen: "✓ and surface-2" }
  code-block: { fill: surface-2, font: "mono 12", max-height: 240px }
  divider-note: { line: border-strong, text: "12 muted, centred" }
  focus: { outline: "2px primary", offset: 2px }
---

# Chat app design

## Overview

- **Source**: the Design canvas "Chat app design", https://claude.ai/artifact/KqZm4iAuwPeXEjBG9br8cN, round 1, approved by the founder 2026-12-25 (`assistant/main-spec` D-11); round 2, approved 2026-12-26, adds the states of `A1-backtests-in-chat` (BIC), `A1-runtime-limits` (RL), `A1-autonomous-analysis` (AA) and the model and effort picker (main-spec D-12). Its decisions are on the canvas's green sticky beside the round 2 row. Its Foundations artboard holds the agreed decisions. A copy is in the repo: `design/canvas/` (the artboards' `.dc.html` sources and `canvas.json`) and `design/screens/<artboard>.png`, rendered by `npm run design:screens`. Open an artboard there when building its screen.
- **Users**: traders, the founder first, every day on phones as much as on desktop.
- **Main job**: talk to the assistant, judge a backtest result at a glance, open the run.
- **Character**: the same precise instrument as `backtester/web/DESIGN.md`, with the same tokens and type, so both apps read as one product. The chat is a reading surface, so prose gets more room than the backtester's dense tables. Ink (`primary`) is the only action colour; data colours appear only on the numbers they describe. No gradients, glass, pills, avatars or bubbles round the assistant's reply.
- **Screens**: login; chat (chat list beside the thread on desktop, in a sheet on phones); Settings (`A1-backtests-in-chat`, D-10). Backtest result cards sit inside replies. Round 2 artboards: ResultCardStates2, CodeRunStates, WakeUp, WakeUpPhone, NoticeStates, ComposerStates, ComposerPhone, SearchReportStates (components CodeRun, Notice, Composer, SearchReport).
- **Language**: English interface (`A0-runtime` 3.9); replies follow the trader's language.
- **Theme**: follows the device; light and dark come from one token set. No toggle yet.
- **Mock data**: every number on the canvas is mock. Built screens show only values from the API and tools.

## Colors

Contrast is against `surface` (`#ffffff` light, `#111316` dark) unless named. Text needs 4.5:1.

| Role | Used for in the chat | Light | Dark |
| --- | --- | --- | --- |
| background | Sidebar, chat list sheet, the page behind the login card | `#f7f8fa` | `#0b0c0e` |
| surface | Thread, result cards, composer, inputs, Settings form | `#ffffff` | `#111316` |
| surface-2 | The trader's message, the open chat in the list, hover, opened tool data, skeletons | `#f1f3f5` | `#181b1f` |
| border · strong | Dividers, card sections · inputs, composer, outline buttons, result card edge | `#e3e6ea` · `#cfd4da` | `#24282e` · `#333941` |
| foreground | Prose, numbers, titles | `#16181d` 17.8:1 (16.0 on surface-2) | `#e6e8eb` 15.2:1 (14.1) |
| muted-foreground | Labels, thinking and tool rows, captions, trader ID | `#5f6672` 5.8:1 (5.2 on surface-2) | `#9aa1ab` 7.1:1 (6.6) |
| primary | Send, Log in, Save, focus, pressed segment; one primary per view | `#16181d` · text `#ffffff` | `#e6e8eb` · text `#111316` |
| + profit | A positive Net P&L on a result card | `#0b7285` 5.6:1 | `#3bc9db` 9.4:1 |
| − loss | A negative Net P&L and max drawdown on a result card | `#c92a2a` 5.5:1 | `#ff6b6b` 6.7:1 |
| warning | Reconnecting, cut off, interrupted, limit reached, run warnings, too long, budget notices, paused, figures not read | `#8a6100` on `#fff6dc` 5.1:1 | `#e0b341` on `#2a2310` 7.9:1 |
| error | Assistant unavailable, failed tool, failed backtest, wrong login, invalid field, save error | `#b42318` on `#fdecea` 5.7:1 | `#f97066` on `#2c1513` 6.2:1 |

- Profit and loss colour only the result card's figures, always with their sign. P&L in prose and markdown tables stays `foreground` with its sign.
- The backtester's buy, short, exit, chart element, candle and grid colours are not used: the chat draws no chart.

## Typography

- Geist for everything, Geist Mono for tool names, tool arguments and results, run and job IDs, config names and code. Tabular figures on every number.
- Scale (size / weight / line height): 20/600 page title (Settings) and the result card's Net P&L · 16/600 titles (new chat, not found) · 14/400/1.55 **prose**: messages and replies · 14/500 stat values · 14/600 chat title in the top bar, section headings · 13/400/1.4 UI base: controls, list, captions in forms · 12/500 labels, card status line · 11/400 captions (times, run ID) · Mono 12 (12.5 in prose code).
- Phone: prose and base 15/1.5, composer and inputs 16 (no zoom on focus), page title 18/600, chat title 15/600.

## Layout

- **Desktop**: sidebar 260 px on `background` with the app name (48 px row), New chat (outline, full width), the chat list, and a foot with the trader ID, Settings and Log out. The main area is `surface`: a 48 px top bar with the chat title and, at the right, `Times in <zone> (UTC±hh:mm)`; the thread in a centred column of at most 720 px, scrolled to the latest message; the composer under it in the same column.
- **Phone (below 768 px)**: one column. 48 px top bar with ☰ (44 px), the chat title, and `⚠ Reconnecting` when the live connection is lost. The chat list opens as a 320 px sheet from the left over a 40 % black scrim, with the same parts as the sidebar at 44 px. The thread has 12 px sides; the composer is pinned at the bottom.
- **Thread**: 24 px between messages (20 on phones), 8 px inside a reply. The trader's message sits right in `surface-2`, radius 4, at most 80 % wide. A reply runs full width, in this order: activity rows (thinking first, then each tool call in order), result cards, then the text.
- **Composer**: one bordered box (`border-strong`, radius 4) holding the textarea on its own row (1 to 8 lines on desktop, 1 to 6 on phones, then it scrolls) and, under it, a bar: the model and effort menus at the left and Send at the right (primary, 32 px with an arrow and the word; a 44 px icon button with `aria-label="Send"` on phones). While a reply is being written the textarea is disabled with "Writing a reply…" and Send becomes an outline `■ Stop` button; the menus still work and apply to the next message.
- **Model and effort** (main-spec D-12; artboards ComposerStates, ComposerPhone): desktop shows two ghost menu buttons, 28 px, `Sonnet 5.6 ⌄` and `Effort medium ⌄` (the word Effort muted), each opening a menu above it. The model menu lists the priced models, each with its name, `default` muted beside Sonnet 5.6 and the model ID in mono 11 at the right; the effort menu lists only the levels the chosen model supports, `medium` marked default. The chosen item has ✓ and `surface-2`; a muted foot line says the choice applies to the next messages. Phones show one 44 px button `Sonnet 5.6 · medium ⌄` that opens a bottom sheet (`background`, title "Model and effort", a 44 px close button): model radios at 44 px, then effort as a segmented control at 44 px, then the foot line.
- **Login**: a 360 px card (`surface`, 1 px border) centred on `background`: the app name, one muted line, Trader ID, Password, the message strip, a full-width primary Log in; the version in mono 11 under the card. Phones: the card from 96 px down, 16 px sides, 44 px controls.
- **Settings**: desktop keeps the sidebar, with Settings marked as current in its foot; phones show a top bar with `‹ Chats` and the title. A form of at most 720 px: one muted line, the Assistant section (bordered, rows: label and description at 280 px, then the control; stacked on phones) with Language (select), Tone (Soft · Strict), Detail (Short · Detailed), Time zone (select, `Europe/Kyiv · UTC+02:00`), Morning brief ("When it sends the day’s calendar and demo runs, in your time zone, 24 h.": a 24 h text input `HH:MM` and an `Off` toggle button beside it; the input is disabled while Off is on, and turning Off back gives the last time shown or 08:00; `A3-morning-brief` D-4), Market dates ("Holidays, expiries and period ends in the morning brief.": On · Off), News warnings ("Minutes before high-impact news that it warns you, and the news’ currencies.": a minutes input with an `Off` toggle that work as in Morning brief, turning Off back giving the last minutes or 30, and under them a currencies input, upper-cased as typed; `A3-reminders` D-5); then Your instructions: heading, the note on our default, a textarea (7 rows; 12 on phones) and its counter `n / 1,500` at the right; then a foot with Save (primary), Discard changes (ghost) and the status (`Unsaved changes`, `✓ Saved at HH:MM`). Under the form, outside it, the Notifications row (bordered, laid out as an Assistant row; `A3-push` AC-2) states this device’s state in words (`On`, `Off`, `Blocked in the browser`, `Not supported here`), with an outline `Turn on` or `Turn off` button when on or off and a muted how-to line or an error line under it.

## Message parts

- **Activity rows**: one 28 px row each (44 px on phones), no box: a chevron, then for thinking the word **Thinking** in `foreground` and a one-line muted preview of its text, cut with an ellipsis; for a tool call the state glyph, the tool name in mono, and the state word (`✓ finished`, `◌ running`, `✕ failed` in `error`). Thinking is collapsed by default (AC-15). Opening a tool row shows Arguments, then Result, each as mono 12 in `surface-2`, radius 4, at most 240 px high and then scrolling, indented 20 px (AC-16).
- **Code execution** (AA AC-4–AC-7; artboard CodeRunStates): one tool-call row, `code_execution`, with its state and a muted `· n calls to our tools` (`…, 1 failed` when one failed). Opened, indented 20 px: `Code · Python` and the code; `Calls to our tools · n` with one line per call (glyph, tool name in mono, its arguments in muted mono cut with an ellipsis, the state word; on phones the arguments wrap under the name), a failed call's error in mono `error` under it; then `Output`, or `✕ Error` with the error on `error-bg` in `error` when the code failed. Each block is `surface-2`, mono 12, at most 240 px high and then scrolls. Calls made in code bring no result card and no report-back.
- **A wake-up reply** (AA AC-10, AC-13; artboards WakeUp, WakeUpPhone): a muted 12 px line `The assistant went on by itself · HH:MM` above it, with no trader message before it. Its first activity row is **Woke up** (like Thinking: chevron, the word in `foreground` at 500, a muted one-line preview `n of n backtests ended · <note>`), collapsed by default; opened, it shows `Its note to itself` (the note as plain text in `surface-2`) and `Backtests it waited for` (one line each: glyph, `job <id>` in mono, the status, the run ID in mono or the error). Unread in the chat list as any message sent first. Whether the input shows at all is open (Known Gaps).
- **Waiting cue** (AA AC-8, AC-23): under the reply that marked jobs, while the mark waits, a muted line `◌ Waiting for n backtests · the assistant goes on when they end`; at its right, flush with the thread column's edge and 8 px from the text, a **Stop waiting** ghost button (shadcn `Button` `variant="ghost" size="sm"`: no fill or border, `foreground` text, `surface-2` on hover; 28 px high, 13 px text; 44 px and 15 px on phones, where the cue text wraps), disabled while the stop is sent (AA AC-26, AC-28). It shows under a reply still being written too, below Writing…. A failed stop adds `⚠ Could not stop waiting. Try again.` under the cue and keeps the button. Once Stop waiting, Stop or Retry cancels the mark, or the budget ends it, `■ Stopped waiting for n backtests.` (AA AC-27); it goes when the wake-up starts. The line is `aria-live="polite"`. Nothing in the chat list. Not drawn on the canvas (Known Gaps).
- **A reply being written**: the text grows with a block caret, then a muted `◌ Writing…` line under it.
- **How a reply ended**: one line under the reply. `■ Stopped.` and `■ The model ended this reply.` are muted, as Cancelled is in the backtester. Cut off, the safety limit of 500 tool rounds (RL AC-2), interrupted, too long and the budget use the warning strip; unavailable uses the error strip. Retry (outline, 28 px inside the strip) shows only on the chat's last reply (AC-46), and never after the budget ended a reply (RL AC-10: `⚠ Ended: your monthly budget is used up, <spend> of <budget> USD. It resets on <date> at <time> (UTC±hh:mm).`). Too long (`This chat is too long for the model, even with its older messages summarised.`) links `Start a new chat` and shows only when the chat no longer fits after compaction or on OpenRouter (RL AC-18, AC-19).
- **A message the assistant sends first** (report-back, later alerts): a muted 12 px line `Sent by the assistant · HH:MM` above it, with no trader message before it. A report-back is the job's final result card and one fixed line, `The backtest of <strategy> finished.`, `… failed: <error>.` or `… was cancelled.` (BIC AC-23, D-2). In a chat that is not open the chat is marked unread in the list: title at 600 and `●`, with "unread" for screen readers.
- **Notices in the thread** (artboard NoticeStates): a notice the service adds on its own is a warning strip at the thread's width, glyph first, its time in 11 at the right: paused after 50 wake-ups in a row (AA AC-15, `Paused after 50 replies in a row on its own. It no longer waits for its backtests; write to it to go on.`), 80 % of the monthly budget used (RL AC-11), marked jobs ended while the budget is used up (AA AC-18). Every budget text shows the spend, the budget and the reset as `161.20 of 200.00 USD` and `It resets on 2027-01-01 at 02:00 (UTC+02:00).`: 00:00 UTC on the first of the next month, in the profile's zone.
- **Compaction marker** (RL AC-15): after the last summarised turn, a divider: `border-strong` lines either side of a centred muted 12 px `The assistant sees the messages above as a summary · HH:MM`. Every message above it still shows.
- **Markdown**: headings 15/600, lists with 4 px gaps, inline code in mono 12.5 on `surface-2`, links underlined in `foreground`, code blocks in `surface-2`. Tables follow the backtester's table rule: 28 px rows, headers 12/500 muted, numbers right-aligned, the table scrolling in its own bordered box. HTML shows as text (AC-40).

## Backtest result card

One card per backtest the assistant runs or reads, inside its reply; at most 560 px, full thread width on phones (artboards ResultCard, ResultCardStates). Every field comes from `get_run_summary` or `get_job`.

- **Head**: status line 12/500 (`✓ Backtest done`, `◌ Queued`, `◌ Running · 46%`, `■ Backtest cancelled` in `muted-foreground`, `✕ Backtest failed` in `error`) with the time at the right in 11 muted; the strategy as `<type>/<name>` in mono 13/500, then ` · <key> <value>` for each override, then the tier badge (outline, 11 px: `untested`, `rare · N`, `popular · N`, as in the backtester); a muted meta line `<symbol> · <timeframes joined by +> · <from> → <to>`.
- **Done**: `Net P&L, USD` label, then the value at 20/600, signed, in `profit` or `loss`. Then a row of stats (5 columns; 3 on phones): Trades, Win rate (one decimal `%`), Profit factor (two decimals), Avg R (two decimals and `R`), Max DD (`−n.n%` in `loss`, with `−n.nn USD` under it in 11 muted). Warnings, when the run has any: a warning strip with their count and "See them in the run’s Log." (the run summary gives only the count, BIC 3.7). Reused: a neutral note (`surface-2`, 1 px border) "Same inputs as the run of <time> (UTC±hh:mm), so it opened that run instead of running again."
- **Queued and running**: a 4 px progress bar (`surface-2` track, `foreground` fill), then a muted line with the job's progress and last update time, ending "Results appear in this chat when it finishes."
- **Done, figures not read** (BIC AC-16): the done head, then a warning strip `Could not read the run’s figures: <reason> · HTTP <status>. Open the run to see them.`; no stats; the run ID and `Open run ›` stay.
- **Failed**: an error strip with the job's error and its code in mono (`timeout` included); no stats, no link.
- **Cancelled** (BIC AC-17): one muted 12 px line "Cancelled before it finished, so it has no figures and no run to open."; no link.
- **Foot**: the run ID (`run <id>`) or job ID (`job <id>`) in mono 11 muted, and `Open run ›` as an outline link button (32 px; 44 on phones) to the run viewer with `?lang=` from the profile. A card without a run has no link.

## States

- **Loading**: skeletons in the real layout's shape (`surface-2`): list rows, then a trader message and reply lines. No spinners on the page.
- **Empty**: new chat: "New chat" 16/600 and one muted line, centred above the composer, Send disabled until there is text. Chat list: "No chats yet. Start one with New chat."
- **Error**: an error strip with the reason and the HTTP status, and Retry (chat list, chat). A chat that does not exist, or is another trader's, opens its own page: "This chat was not found", "The link may be wrong or cut off.", and an outline `Open your chats` (AC-12: it says nothing about whose it is).
- **Live connection lost**: `⚠ Disconnected, reconnecting…` strip in the sidebar foot; `⚠ Reconnecting` on the phone top bar.
- **Composer refusals**: the message stays in the box. A reply still being written (AC-47): a warning line under the composer. Budget used up (RL AC-9): a warning line `⚠ Your monthly budget is used up: <spend> of <budget> USD. It resets on <date> at <time> (UTC±hh:mm). Your message stays here.`; Send stays on, so a raised budget works at once (RL AC-13). Too long (AC-21): error border, `✕ Too long to send: n characters over the limit.` and the counter `20,412 / 20,000` in `error` at 600; Send disabled.
- **Login**: wrong ID or password: one error strip "Wrong trader ID or password." (AC-6). Locked: a warning strip "Too many failed logins for this trader ID. Try again in 15 minutes." (AC-7).
- **Settings**: over the limit: error border on the textarea, `✕ n characters over the limit. Shorten them to save.` and the counter in `error` at 600; Save disabled. Morning brief time empty or not `HH:MM`: `✕ Enter a time from 00:00 to 23:59.` under the row; Save disabled. News warnings the same: `✕ Enter a whole number of minutes from 5 to 240.` under the minutes, `✕ Enter 1 to 10 distinct 3-letter codes, such as USD, EUR, GBP.` under the currencies. Save error: an error strip above the foot, "Could not save: <reason> · HTTP <status>. Your changes are still here."
- **Status glyphs**: ✓ done · ◌ queued, running, writing · ■ stopped · ⚠ warning · ✕ failed. Never colour alone.
- **Times**: in the profile's time zone, named once per view with its UTC offset (`assistant/main-spec` 4.6.3).

## Components

- **Buttons**: 32 px (44 on phones), radius 4. Primary = ink fill, one per view (Send, Log in, Save). Outline = `surface` with `border-strong` (New chat, Stop, Open run ›, Retry, Open your chats). Ghost for Log out, Settings in the sidebar foot and Discard changes. Destructive actions are outline buttons with a confirmation, never red.
- **Segmented control**: bordered group as wide as its buttons, pressed segment in `primary` (Tone, Detail); 44 px on phones.
- **Inputs and selects**: 32 px (44 on phones), `border-strong`, radius 4; invalid = `error` border and a message under the field.
- **Chat list rows**: 32 px (44 on phones), 13 px, cut with an ellipsis; the open chat in `surface-2` at 500 with `aria-current`; unread at 600 with `●`.
- **Strips**: warning and error, radius 4, glyph first; an action button at the right inside the strip.
- **Sheet**: the chat list and the model and effort picker on phones; `background`, the only shadow besides dialogs and menus.
- **Menus**: `surface`, 1 px `border-strong`, radius 4, the menu shadow; a 12/500 muted head, 32 px radio items, the chosen one with ✓ and `surface-2`, a muted 11 px foot line (model and effort).
- **Focus**: 2 px `primary` outline, 2 px offset. In the composer the outline goes round its bordered box while the textarea has focus, since the textarea has no border of its own (founder, 2026-12-27; `A1-chat-restyle` AC-33).
- **Building blocks**: shadcn's chat primitives where they fit (`MessageScroller` for the thread and its scroll, `Message` and `Bubble` for the trader's message, `Trace` and `TraceCollapsible` for the activity rows; shadcn skill `rules/chat.md`), restyled to this file.

## Do's and Don'ts

- Do show every tool call as its own row with its name and state; don't group them into one line.
- Do keep thinking collapsed with a one-line preview.
- Do pair each state with a glyph: ✓ ◌ ■ ⚠ ✕.
- Do show the strategy tier on every result card.
- Do show the code, every call it made and its output in the code row; show cards only for the model's own calls.
- Do give every budget text the spend, the budget and the reset.
- Do format numbers as the backtester does: P&L signed, currency in the label; rates one decimal `%`; R two decimals and `R`.
- Don't put a bubble round the assistant's reply, or an avatar on either side.
- Don't use profit or loss colours on buttons, links, tabs or chrome, or in prose.
- Don't estimate a number: every figure on a card comes from the run or the job.
- Don't use pills, gradients, glass, left-border cards, emoji or toasts.
- Don't make a destructive button red.

## Known Gaps

- The canvas places `Times in <zone> (UTC±hh:mm)` only on desktop. On phones it shows as a caption under the top bar (`A1-settings` AC-14, `A1-chat-restyle` D-3); where it belongs there is for the founder to settle on the canvas.
- Not designed in round 1: a comparison card (`compare_runs`), a card for a live or signal run (`find_runs`, `list_live_runs`), plain-language labels beside tool names, a theme toggle, a Russian interface, the chat list's time of last activity, renaming and deleting chats (`A0-runtime` 3.8).
- *Settled 2026-12-26: a card stays as its reply ended, and the report-back brings the final card (BIC D-3), as the canvas shows.*
- What Language changes (replies, messages sent first, run links) is settled by `A1-settings` (BIC 3.1); its description on the canvas is a placeholder.
- The canvas's Settings sample text and the counts beside it are mock.
- Round 1's artboards still show a queued card's place in line, a done card's first warning text and, in ChatStates, a report-back line with figures; this file wins (BIC 3.7, AC-23).
- Open spec questions from round 2, drawn as proposals (canvas orange sticky): whether the chat shows a wake-up's input (Woke up details, AA AC-10, 9.4); whether the model and effort choice is per chat or per trader and survives a reload or a new chat (the menus' "in this chat" is a placeholder); where model display names come from (the price table holds IDs); what applies when the chosen model lacks the chosen effort (D-12); whether the trader can read a chat's summary (RL AC-15); whether the chat app knows before a send that the budget is used up (RL AC-9).
- The markdown table on the Foundations artboard renders 36 px rows (its cells set `height: 28px` plus 4 px padding); build tables to 28 px, as the search report artboard draws them.
- The Stop waiting button and its failed-stop line are built from `A1-autonomous-analysis` (AA) AC-26–AC-28 and its plan, not drawn on the canvas; draw them in the next design round.
- Not designed in round 2: showing which model and effort answered each reply; a usage panel (RL 3.3).
