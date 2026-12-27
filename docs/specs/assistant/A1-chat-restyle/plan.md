# Plan: A1 chat restyle: block 1's screens to the approved chat design

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a1-chat-restyle` · Workflow: single-agent · Chunks: 2.1 | 2.2 | 2.3–2.4 | 2.5–2.6 | 2.7–2.8

## 1. Constraints

- 1.1 Every screen follows `assistant/web/DESIGN.md` (Layout, Message parts, States, Components, Do's and Don'ts) and the artboards the spec's Sources name, from the tokens in `web/src/index.css` only; no new token; exact values in `web/design/canvas/<artboard>.dc.html` — spec D-1, skill `ui-design` "Building a screen"
- 1.2 `DESIGN.md` changes only by D-3's Known Gaps line (step 2.8) — spec 3.5
- 1.3 The result card, Settings page and model and effort menus change only through the parts they share (sheet scrim, button variants, focus); their tests stay green — spec 3.1, 3.2
- 1.4 Behaviour stays `A0-runtime`'s: Retry only on the last failed or interrupted reply (`A0-runtime` AC-46), refusals as `A0-runtime` AC-21 and AC-47; the chat API changes only by step 2.1's `rounds` — spec 3.4
- 1.5 Untrusted text stays text: HTML in markdown as text, the thinking preview and titles as plain text — spec 9.1, 9.2, `A0-runtime` AC-40
- 1.6 Keep assistant-ui's primitives and restyle them; no shadcn chat components (founder, planning answer 2, 2026-12-27)
- 1.7 Browser tests (spec 7.2, D-2): Playwright on the built app served by `vite preview`, the API mocked with `page.route` per test, matching only URLs whose pathname starts with `/api/` (`assistant/INSIGHTS.md` 2026-12-26); four projects, 1440×900 and 390×844 in light and dark; they run in `./check.sh --full` only (founder, planning answer 3)
- 1.8 Tests: names carry `cr_ac<n>_`; Vitest and Testing Library with fetch stubbed, no mocking of the project's own modules; keep each Vitest file under about 5 s, so new tests go in new files rather than `Thread.test.tsx`; at the end of each chunk run all of `npm run test` (`assistant/INSIGHTS.md` 2026-12-26, app-wide queries) — skill `react-spa` Testing
- 1.9 An error strip without an HTTP answer says the service is not answering and shows no status (founder, planning answer 5) — AC-26
- 1.10 The implement report attaches the screenshots of the four viewports from `web/e2e/screenshots/` — spec 7.2

## 2. Steps

### 2.1 [ ] A reply stopped at the round ceiling says how many rounds it had
- Covers: AC-19
- Files: `src/assistant/domain/chats.py` (change), `src/assistant/adapters/store.py` (change), `src/assistant/app/chat.py` (change), `src/assistant/entrypoints/chat_api.py` (change), `tests/test_chat_turn.py` (change), `tests/test_chat_api.py` (change), `tests/test_store.py` (change)
- Skills: onion-architecture
- Do: `Message` gains `rounds: int | None = None`. For a reply with status `limit` it is the number of model turns stored for that reply, counted from `model_turns` by message ID when the store reads messages, and set on the ended reply that `_finish` emits; for any other status it is `None`. No new table or column, so replies already stopped at 20 still say 20 (founder, planning answer 1). `message_json` adds `"rounds"` (int or null). The chat API is not contract (overlay 9.2), and no `done` spec item changes.
- Check: `uv run pytest -q -x --tb=short tests/test_chat_turn.py tests/test_chat_api.py tests/test_store.py && uv run lint-imports`

### 2.2 [ ] Browser-test setup, and the parts every screen shares
- Covers: AC-7, AC-32, AC-33, AC-36
- Files: `web/package.json` (change), `web/playwright.config.ts` (new), `web/.gitignore` (change), `web/e2e/mock.ts` (new), `web/e2e/tokens.ts` (new), `web/e2e/shared.spec.ts` (new), `web/src/index.css` (change), `web/src/components/ui/button.tsx` (change), `web/src/components/ui/sheet.tsx` (change), `web/src/components/Strip.tsx` (new), `check.sh` (change), `tests/test_check_script.py` (change)
- Skills: ui-design, react-spa
- Do: set up the browser tests as 1.7 says. `package.json` gets `"e2e": "playwright test"`. The projects are `desktop-light`, `desktop-dark`, `phone-light` and `phone-dark` (`colorScheme`). `e2e/mock.ts` exports `mockApi(page, fixture)`, which answers me, version, chats, chat, profile, models, time-zones, the events stream and the reply stream from fixtures typed by `src/api/types.ts`. It also exports `isPhone(testInfo)`, `isDark(testInfo)` and `shot(page, name)`, which saves `e2e/screenshots/<project>/<name>.png`. `.gitignore` gets `test-results/`, `playwright-report/` and `e2e/screenshots/`. `e2e/tokens.ts` holds `DESIGN.md`'s frontmatter colours for both themes and its control sizes, copied by hand. `index.css` draws the AC-33 focus outline on every control and expandable row, and round the composer box while its textarea has focus. `button.tsx` sets the AC-32 heights and variants. `sheet.tsx` gets the AC-7 scrim. `components/Strip.tsx` exports `Strip({ tone: "warning" | "error", glyph, children, action? })`, a strip as `DESIGN.md` Components › Strips draws it, for steps 2.3–2.7. `check.sh --full` runs an `e2e` stage after `pytest-slow`, `check e2e bash -c 'cd web && npm run --silent build && npm run --silent e2e -- --reporter=line'`. `test_check_script.py`'s web stub gains `build` and `e2e` scripts, and the full tier's expected lines include `e2e`.
- Check: `uv run pytest -q tests/test_check_script.py && cd web && npm run build && npm run e2e -- e2e/shared.spec.ts`

### 2.3 [ ] Login page
- Covers: AC-1, AC-2, AC-3
- Files: `web/src/features/login/LoginPage.tsx` (change), `web/src/features/login/Login.test.tsx` (change), `web/e2e/login.spec.ts` (new)
- Skills: ui-design
- Do: draw the page as artboards Login and LoginPhoneDark show it. The message strip is 2.2's `Strip`: an error strip for `bad_login` (AC-2) and a warning strip for `locked` (AC-3).
- Check: `cd web && npm run test -- src/features/login/Login.test.tsx && npm run build && npm run e2e -- e2e/login.spec.ts`

### 2.4 [ ] Sidebar, chat list, phone frame, loading, error and not found
- Covers: AC-4, AC-5, AC-6, AC-8, AC-24, AC-26, AC-27, AC-37
- Files: `web/src/features/chats/ChatLayout.tsx` (change), `web/src/features/chats/ChatList.tsx` (change), `web/src/api/client.ts` (change), `web/src/features/chats/ChatLayout.test.tsx` (change), `web/src/features/chats/ChatList.test.tsx` (change), `web/e2e/frame.spec.ts` (new)
- Skills: ui-design, web-design-guidelines
- Do: build the sidebar, the phone top bar and the sheet (artboards Main, Chat, ChatPhone, ChatPhoneList). A long title carries its full text in a `title` attribute (spec 6.1). The unread mark is `●` with "unread" for screen readers (AC-5). The chat list and the chat show skeletons while loading (AC-24). A failed load shows a `Strip` with Retry; take the status from `ApiError` and follow 1.9 (AC-26). The not found page goes in `ThreadSlot` (AC-27). `Open your chats` goes to `/chats`, and on a phone it also opens the list sheet (founder, planning answer 6). The Times caption stays under the phone top bar (D-3).
- Check: `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx src/features/chats/ChatList.test.tsx && npm run build && npm run e2e -- e2e/frame.spec.ts`

### 2.5 [ ] Thread column, messages, activity rows and markdown
- Covers: AC-9, AC-10, AC-11, AC-12, AC-13, AC-14, AC-21, AC-22, AC-23
- Files: `web/src/features/thread/Thread.tsx` (change), `web/src/features/thread/parts.tsx` (change), `web/src/features/thread/Markdown.tsx` (change), `web/src/features/thread/parts.test.tsx` (new), `web/src/features/thread/Markdown.test.tsx` (change), `web/src/features/thread/Thread.test.tsx` (change), `web/e2e/thread.spec.ts` (new)
- Skills: ui-design
- Do: build the column, the trader's message and the reply as artboards Chat, ChatDark and ChatPhone show them. The thinking row's preview is the start of the summary as plain text (AC-12, spec 6.4, 6.5). The tool row and its opened data follow AC-13 and spec 6.2. Writing shows a caret and a `◌ Writing…` line (AC-14). Every `notice` message gets the `Sent by the assistant · HH:MM` line through `lib/time.ts` `clockIn` in the profile's zone, with no box (AC-21, spec 6.8). In markdown (AC-22), a table cell that holds only a number is right-aligned (AC-23).
- Check: `cd web && npm run test -- src/features/thread/parts.test.tsx src/features/thread/Markdown.test.tsx src/features/thread/Thread.test.tsx && npm run build && npm run e2e -- e2e/thread.spec.ts`

### 2.6 [ ] How a reply ended
- Covers: AC-15, AC-16, AC-17, AC-18, AC-19, AC-20
- Files: `web/src/api/types.ts` (change), `web/src/features/thread/parts.tsx` (change), `web/src/features/thread/parts.test.tsx` (change), `web/src/features/thread/Thread.test.tsx` (change), `web/e2e/endings.spec.ts` (new)
- Skills: ui-design, web-design-guidelines
- Do: `Message` in `types.ts` gains `rounds?: number | null` (2.1). `StatusMark` shows a muted line for `stopped` and `refused` (AC-15), a warning `Strip` for `cut_off`, `limit`, `interrupted` and `too_long` (AC-16), and an error `Strip` for `failed` (AC-17). Retry shows on the retryable reply only, as `useChatRuntime` decides it today (AC-18, 1.4, spec 6.7). The `limit` line names `rounds`; without it, it says the tool-round limit with no number (AC-19). `too_long` links `Start a new chat` to `/chats` (AC-20).
- Check: `cd web && npm run test -- src/features/thread/parts.test.tsx src/features/thread/Thread.test.tsx && npm run build && npm run e2e -- e2e/endings.spec.ts`

### 2.7 [ ] Composer and the empty chat
- Covers: AC-25, AC-28, AC-29, AC-30, AC-31
- Files: `web/src/features/thread/Composer.tsx` (new), `web/src/features/thread/Composer.test.tsx` (new), `web/src/features/thread/Thread.tsx` (change), `web/src/features/thread/useChatRuntime.ts` (change), `web/src/features/thread/Thread.test.tsx` (change), `web/e2e/composer.spec.ts` (new)
- Skills: ui-design
- Do: move `Composer` out of `Thread.tsx` into `Composer.tsx`. Send is disabled for empty or whitespace text (AC-28). Over 20,000 code points (`refusal` counts them that way), the composer shows the error border, the over-by line and the counter, and Send is disabled (AC-29, spec 6.6). A refusal for `reply_in_progress` keeps the text and shows a warning line (AC-30). While a reply is being written, the textarea is disabled and `■ Stop` replaces Send (AC-31). The empty chat shows `New chat` (AC-25). `rt_ac21_` in `Thread.test.tsx` follows the new texts.
- Check: `cd web && npm run test -- src/features/thread/Composer.test.tsx src/features/thread/Thread.test.tsx && npm run build && npm run e2e -- e2e/composer.spec.ts`

### 2.8 [ ] Whole app: glyphs, no sideways scroll, screenshots
- Covers: AC-34, AC-35
- Files: `web/e2e/whole-app.spec.ts` (new), `web/DESIGN.md` (change)
- Skills: ui-design, web-design-guidelines
- Do: on every screen of steps 2.3–2.7, each state is paired with its glyph (AC-34), and `document.scrollingElement.scrollWidth` is at most the viewport width at 390 px and 360 px (AC-35). `shot()` saves each screen in all four projects (1.10). Add D-3's Known Gaps line to `DESIGN.md`. Run the `web-design-guidelines` review on the files the restyle changed.
- Check: `cd web && npm run build && npm run e2e -- e2e/whole-app.spec.ts`

## 3. Verification

- AC-1 — `cd web && npm run build && npm run e2e -- e2e/login.spec.ts`
- AC-2 — `cd web && npm run test -- src/features/login/Login.test.tsx -t cr_ac2_`; the strip's colours in `web/e2e/login.spec.ts`
- AC-3 — `cd web && npm run test -- src/features/login/Login.test.tsx -t cr_ac3_`; the strip's colours in `web/e2e/login.spec.ts`
- AC-4 — `cd web && npm run build && npm run e2e -- e2e/frame.spec.ts`
- AC-5 — `cd web && npm run test -- src/features/chats/ChatList.test.tsx -t cr_ac5_`; row sizes in `web/e2e/frame.spec.ts`
- AC-6 — `cd web && npm run build && npm run e2e -- e2e/frame.spec.ts`
- AC-7 — `cd web && npm run build && npm run e2e -- e2e/shared.spec.ts`
- AC-8 — `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx -t cr_ac8_`
- AC-9 — `cd web && npm run build && npm run e2e -- e2e/thread.spec.ts`
- AC-10 — `cd web && npm run build && npm run e2e -- e2e/thread.spec.ts`
- AC-11 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac11_`; no box in `web/e2e/thread.spec.ts`
- AC-12 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac12_`; row height in `web/e2e/thread.spec.ts`
- AC-13 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac13_`; sizes in `web/e2e/thread.spec.ts`
- AC-14 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac14_`
- AC-15 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac15_`
- AC-16 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac16_`; strip colours in `web/e2e/endings.spec.ts`
- AC-17 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac17_`
- AC-18 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t cr_ac18_`
- AC-19 — `uv run pytest -q tests/test_chat_turn.py tests/test_chat_api.py -k cr_ac19_`; the line in `web/src/features/thread/parts.test.tsx` (`cr_ac19_`)
- AC-20 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t cr_ac20_`
- AC-21 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t cr_ac21_`
- AC-22 — `cd web && npm run test -- src/features/thread/Markdown.test.tsx -t cr_ac22_`; sizes in `web/e2e/thread.spec.ts`
- AC-23 — `cd web && npm run test -- src/features/thread/Markdown.test.tsx -t cr_ac23_`; row height in `web/e2e/thread.spec.ts`
- AC-24 — `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx -t cr_ac24_`
- AC-25 — `cd web && npm run test -- src/features/thread/Thread.test.tsx -t cr_ac25_`
- AC-26 — `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx src/features/chats/ChatList.test.tsx -t cr_ac26_`
- AC-27 — `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx -t cr_ac27_`
- AC-28 — `cd web && npm run test -- src/features/thread/Composer.test.tsx -t cr_ac28_`
- AC-29 — `cd web && npm run test -- src/features/thread/Composer.test.tsx -t cr_ac29_`; the border colour in `web/e2e/composer.spec.ts`
- AC-30 — `cd web && npm run test -- src/features/thread/Composer.test.tsx -t cr_ac30_`
- AC-31 — `cd web && npm run test -- src/features/thread/Composer.test.tsx -t cr_ac31_`
- AC-32 — `cd web && npm run build && npm run e2e -- e2e/shared.spec.ts`
- AC-33 — `cd web && npm run build && npm run e2e -- e2e/shared.spec.ts`
- AC-34 — `cd web && npm run build && npm run e2e -- e2e/whole-app.spec.ts`
- AC-35 — `cd web && npm run build && npm run e2e -- e2e/whole-app.spec.ts`
- AC-36 — `cd web && npm run build && npm run e2e -- e2e/shared.spec.ts`
- AC-37 — `cd web && npm run test -- src/features/chats/ChatList.test.tsx -t cr_ac37_`

## 4. Open findings

_None._
