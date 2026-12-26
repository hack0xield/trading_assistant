# Plan: A1 settings: the trader's profile, own instructions, and the model and effort picker

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a1-settings` · Workflow: single-agent · Chunks: 2.1 | 2.2 | 2.3–2.4 | 2.5 | 2.6 | 2.7

## 1. Constraints

- 1.1 Onion layers, dependencies inward, no module beside the four; ports only where two real implementations exist — skill `onion-architecture` (`assistant`), `assistant/CLAUDE.md` Conventions, main-spec 4.1.2
- 1.2 The trader comes from the login session only; every tool and every profile or model-choice read and write is bound to it, never to an argument — main-spec D-2, 4.3.2, spec AC-29
- 1.3 Request order: the shared instructions and model facts stay first, the same for every trader and cached across traders; the trader's profile and instructions follow them, then the chat — spec D-1, AC-10, 7.3, `A0-runtime` AC-31, 7.3, `A1-backtests-in-chat` AC-8
- 1.4 Replayed thinking: a change to anything before a thinking block fails Anthropic's prefix check (400 on all three models), while `model` and `effort` are not part of it, so a model switch needs no change to the history; the existing fingerprint path drops earlier thinking when the prefix changes, and a running reply keeps the prefix it started with — spec AC-12, 6.9, `assistant/INSIGHTS.md` 2026-12-25 (Sonnet 5.6 thinking replay), `assistant/src/assistant/app/chat.py` `_history`, `_replay`
- 1.5 The trader's instructions are written only through the Settings save, never by a tool, never logged, shown as text — spec AC-19, 7.1, 7.2, 9.1, main-spec D-10
- 1.6 Tests: scripted fake model, no paid provider; names carry `st_ac<n>_` for this spec's criteria; the testing rules and the 0.2 s `slow` rule of skill `onion-architecture` — spec 7.4
- 1.7 The chat API is not contract (overlay 9.2), but the routes and shapes step 2.5 fixes are what steps 2.6 and 2.7 build on
- 1.8 The chat app's screens follow `assistant/web/DESIGN.md` ("Layout": Settings, Composer, Model and effort; "States": Settings; "Times") and artboards Settings, SettingsPhoneDark, ComposerStates, ComposerPhone; its words stay English — skill `ui-design` "Building a screen", spec 3.3
- 1.9 At Finish, not a step: D-2's note on ARCH-7.3 and main-spec 6.7 marked settled by D-2; the `config/prices.json` row format in `assistant/README.md` — spec D-2, 8.6

## 2. Steps

### 2.1 [ ] Store the profile and the model choice per trader
- Covers: AC-1, AC-2, AC-9, AC-29
- Files: `src/assistant/domain/traders.py` (change), `src/assistant/app/ports.py` (change), `src/assistant/adapters/store.py` (change), `src/assistant/app/profiles.py` (new), `tests/test_profiles.py` (new), `tests/test_store.py` (change)
- Skills: onion-architecture
- Do: domain `Profile(language, tone, detail, time_zone, instructions: str | None)` with AC-1's values, `DEFAULT_PROFILE` (AC-2), `MAX_INSTRUCTIONS = 1500`, and `ModelChoice(model, effort)`; time zones checked against `zoneinfo.available_timezones()` (spec 8.3, 9.2). `Store` gains `profile(trader_id) -> Profile | None`, `set_profile(trader_id, profile, now)`, `model_choice(trader_id) -> ModelChoice | None`, `set_model_choice(trader_id, choice, now)` in new tables keyed by trader ID. `app/profiles.py`: `read_profile(store, trader_id) -> Profile` (the default when none is saved), `save_profile(store, trader_id, profile, now) -> Profile` (whole form; whitespace-only instructions stored as none, AC-9) and `update_profile(store, trader_id, changes, now) -> Profile` (any of the four fields, never the instructions, AC-18, AC-19), both raising `ProfileError(code, field)` with code `invalid` or `too_long` and storing nothing; each logs the trader ID and the fields changed, never the instructions (spec 7.2).
- Check: `uv run pytest -q -x --tb=short tests/test_profiles.py tests/test_store.py && uv run lint-imports`

### 2.2 [ ] Model and effort per reply, from the priced models
- Covers: AC-20, AC-21, AC-22, AC-24, AC-25, AC-26, AC-27, AC-28
- Files: `config/prices.json` (change), `src/assistant/domain/usage.py` (change), `src/assistant/app/ports.py` (change), `src/assistant/app/chat.py` (change), `src/assistant/app/profiles.py` (change), `src/assistant/adapters/model_anthropic.py` (change), `src/assistant/adapters/model_openrouter.py` (change), `src/assistant/entrypoints/api.py` (change), `tests/test_model_choice.py` (new), `tests/test_usage.py` (change), `tests/test_model_anthropic.py` (change), `tests/test_model_openrouter.py` (change), `tests/test_chat_turn.py` (change)
- Skills: onion-architecture
- Do: `config/prices.json` rows gain `name` and `efforts` for `claude-fable-5-2`, `claude-opus-5-6`, `claude-sonnet-5-6` at spec 8.6's prices and levels. Domain `ModelInfo(id, name, efforts, price)` parsed from the table, and a `Catalogue(models, default_model, provider)` whose `offered()` lists the menu (AC-20, AC-21, AC-27: on OpenRouter only `MODEL`, no efforts), `resolve(choice: ModelChoice | None) -> ModelChoice` (AC-24, AC-25) and `check(model, effort)` raising for AC-26; `DEFAULT_EFFORT = "medium"`, the default model is `MODEL` (`A0-runtime` AC-32, AC-33). `ModelRequest` gains `model: str` and `effort: str | None` (None on OpenRouter). `ChatService.send` and `retry` take `choice: ModelChoice | None` (None: the trader's stored choice, resolved); the reply keeps its model and effort for all its rounds (AC-22); a reply whose purpose is not `chat` uses the default (AC-28); the ledger records each call's own model and prices it from its row (`A0-runtime` AC-26, AC-28). The Anthropic adapter sends `request.model` and `output_config.effort` from `request.effort`; OpenRouter keeps `MODEL`. Changes `A0-runtime` AC-32 (`MODEL` is now the default, the trader's choice overrides it): 5.4 note.
- Check: `uv run pytest -q -x --tb=short tests/test_model_choice.py tests/test_usage.py tests/test_model_anthropic.py tests/test_model_openrouter.py tests/test_chat_turn.py && uv run lint-imports`

### 2.3 [ ] The profile in each request, the profile tools and `current_time`
- Covers: AC-10, AC-11, AC-12, AC-13, AC-16, AC-17, AC-18, AC-19
- Files: `src/assistant/app/ports.py` (change), `src/assistant/app/chat.py` (change), `src/assistant/app/tools.py` (change), `src/assistant/adapters/model_anthropic.py` (change), `src/assistant/adapters/model_openrouter.py` (change), `instructions/assistant.md` (change), `tests/test_profile_tools.py` (new), `tests/test_chat_turn.py` (change), `tests/test_model_anthropic.py` (change), `tests/test_model_openrouter.py` (change), `tests/test_facts.py` (change)
- Skills: onion-architecture
- Do: `ModelRequest` gains `trader_context: str`: the profile's four fields, then the instructions, if any, marked as the trader's own text (spec 9.1), built once when the reply starts and kept for all its rounds (AC-12, 1.4); the fingerprint covers it. The Anthropic adapter sends `system` as the shared text with its own cache breakpoint, then `trader_context` as a second block (spec 7.3); OpenRouter joins them. Tools `get_profile` (AC-17) and `update_profile` (AC-18, AC-19: optional `language`, `tone`, `detail`, `time_zone`, at least one, no instructions argument), both through 2.1's `app/profiles.py`; `current_time` adds the trader's zone, its name and UTC offset (AC-13); `ToolContext` gains what they need. `instructions/assistant.md` gets AC-11's principles with their defaults (main-spec D-14). Changes `A0-runtime` AC-31 (the trader's part now sits between the facts and the chat) and `A0-runtime` 3.9 (replies follow the profile's language): 5.4 notes.
- Check: `uv run pytest -q -x --tb=short tests/test_profile_tools.py tests/test_chat_turn.py tests/test_model_anthropic.py tests/test_model_openrouter.py tests/test_facts.py && uv run lint-imports`

### 2.4 [ ] `lang=` on run links as they arrive
- Covers: AC-15
- Files: `src/assistant/domain/cards.py` (change), `src/assistant/app/tools.py` (change), `src/assistant/app/chat.py` (change), `src/assistant/app/report_backs.py` (change), `tests/test_run_links.py` (new)
- Skills: onion-architecture
- Do: domain `with_lang(link: str | None, lang: str) -> str | None` sets `lang=` and leaves the rest of the link as it was; None stays None (spec 6.5). Applied once, with the trader's profile language at that moment (spec 6.10): to every `link` in a `backtester` tool result before it is stored and given to the model, to run summaries read for cards, and to report-backs (spec 6.6, `A1-backtests-in-chat` AC-23). Changes `A1-backtests-in-chat` AC-18 (the card's link now carries `lang=`): 5.4 note.
- Check: `uv run pytest -q -x --tb=short tests/test_run_links.py tests/test_backtester_tools.py tests/test_report_backs.py tests/test_cards.py`

### 2.5 [ ] Settings and model choice over HTTP, in the isolation check
- Covers: AC-4, AC-5, AC-7, AC-8, AC-23, AC-26, AC-29, AC-30
- Files: `src/assistant/entrypoints/profile_api.py` (new), `src/assistant/entrypoints/chat_api.py` (change), `src/assistant/entrypoints/api.py` (change), `src/assistant/entrypoints/isolation.py` (change), `tests/test_profile_api.py` (new), `tests/test_chat_api.py` (change), `tests/test_isolation.py` (change)
- Skills: onion-architecture
- Do: routes, the trader from the session, state changes behind the origin check (spec 7.1). `GET /api/profile` → `{"language","tone","detail","time_zone","instructions"}` (`""` for none). `PUT /api/profile` with that body → 200 and the profile as stored; 422 `{"code":"too_long"}` (AC-7) or `{"code":"invalid","field":<name>}`, nothing stored. `GET /api/time-zones` → `[{"name","offset"}]` by name, `offset` today's as `+02:00` (AC-4, 6.4). `GET /api/models` → `{"models":[{"id","name","efforts"}],"default_model","default_effort","choice":{"model","effort"}}`, `choice` resolved (AC-20, AC-21, AC-25; AC-27: one model, `efforts` empty, `effort` null). `PUT /api/model-choice` `{"model","effort"}` → 200 and the choice; 422 `{"code":"not_offered"}`, nothing stored (AC-26). `POST /api/chats`, `POST /api/chats/{id}/messages` and `POST …/retry` take optional `model` and `effort`, checked as AC-26 before anything is stored. The isolation check tries, as each test trader, to read and change the other's profile and model choice (AC-30).
- Check: `uv run pytest -q -x --tb=short tests/test_profile_api.py tests/test_chat_api.py tests/test_isolation.py && uv run lint-imports`

### 2.6 [ ] The Settings page
- Covers: AC-3, AC-4, AC-5, AC-6, AC-7, AC-8
- Files: `web/src/api/types.ts` (change), `web/src/api/client.ts` (change), `web/src/lib/time.ts` (new), `web/src/lib/time.test.ts` (new), `web/src/features/settings/SettingsPage.tsx` (new), `web/src/features/settings/SettingsPage.test.tsx` (new), `web/src/routes.tsx` (change), `web/src/features/chats/ChatLayout.tsx` (change), `web/src/components/ui/` (new: the shadcn parts the form needs)
- Skills: ui-design, shadcn
- Do: route `/settings`, reached from Settings in the sidebar foot and the phone sheet (1.8); the form from `GET /api/profile`, the zone select from `GET /api/time-zones`, Save as `PUT /api/profile` (2.5); `Unsaved changes` and Discard (AC-6), the counter and the over-limit state (AC-7), the save error strip with reason and status that keeps the form (AC-8); the page keeps what it showed while the assistant changes the profile (spec 6.1, 6.2). `lib/time.ts`: `clockIn(iso, zone) -> "HH:MM"` and `offsetIn(zone, at) -> "+02:00"` with a real minus, for 2.7 too.
- Check: `cd web && npm run test -- src/features/settings/SettingsPage.test.tsx src/lib/time.test.ts src/features/chats/ChatLayout.test.tsx`

### 2.7 [ ] The model and effort menus, and times in the profile's zone
- Covers: AC-14, AC-20, AC-21, AC-22, AC-23, AC-25, AC-27
- Files: `web/src/api/types.ts` (change), `web/src/api/client.ts` (change), `web/src/features/thread/ModelMenus.tsx` (new), `web/src/features/thread/ModelMenus.test.tsx` (new), `web/src/features/thread/Thread.tsx` (change), `web/src/features/thread/Thread.test.tsx` (change), `web/src/features/thread/useChatRuntime.ts` (change), `web/src/features/thread/ResultCard.tsx` (change), `web/src/features/thread/ResultCard.test.tsx` (change), `web/src/features/chats/ChatLayout.tsx` (change), `web/src/features/chats/ChatLayout.test.tsx` (change)
- Skills: ui-design
- Do: the composer as `DESIGN.md` "Composer" and "Model and effort" (desktop menus, phone sheet), from `GET /api/models`; a choice is saved with `PUT /api/model-choice` at once, and every send and retry carries the composer's model and effort (AC-22, 2.5); the menus show the resolved choice (AC-25) and only `MODEL` on OpenRouter (AC-27). Every time the chat app shows goes through 2.6's `lib/time.ts` in the profile's zone, and the desktop top bar shows `Times in <zone> (UTC±hh:mm)` (AC-14, spec 6.4).
- Check: `cd web && npm run test -- src/features/thread/ModelMenus.test.tsx src/features/thread/Thread.test.tsx src/features/thread/ResultCard.test.tsx src/features/chats/ChatLayout.test.tsx`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_profiles.py -k st_ac1_`
- AC-2 — `uv run pytest -q tests/test_profiles.py -k st_ac2_`
- AC-3 — `cd web && npm run test -- src/features/settings/SettingsPage.test.tsx -t st_ac3_`; screenshots at 1440×900 and 390×844 against Settings and SettingsPhoneDark
- AC-4 — `uv run pytest -q tests/test_profile_api.py -k st_ac4_`; the select in `web/src/features/settings/SettingsPage.test.tsx` (`st_ac4_`)
- AC-5 — `uv run pytest -q tests/test_profile_api.py -k st_ac5_`; the status in `web/src/features/settings/SettingsPage.test.tsx` (`st_ac5_`)
- AC-6 — `cd web && npm run test -- src/features/settings/SettingsPage.test.tsx -t st_ac6_`
- AC-7 — `uv run pytest -q tests/test_profile_api.py -k st_ac7_`; the page in `web/src/features/settings/SettingsPage.test.tsx` (`st_ac7_`)
- AC-8 — `cd web && npm run test -- src/features/settings/SettingsPage.test.tsx -t st_ac8_`
- AC-9 — `uv run pytest -q tests/test_profiles.py -k st_ac9_`
- AC-10 — `uv run pytest -q tests/test_chat_turn.py -k st_ac10_`; the two `system` blocks in `tests/test_model_anthropic.py` (`st_ac10_`)
- AC-11 — Read `assistant/instructions/assistant.md`: each of AC-11's principles is there with its default, as main-spec D-14 asks
- AC-12 — `uv run pytest -q tests/test_profile_tools.py -k st_ac12_`
- AC-13 — `uv run pytest -q tests/test_profile_tools.py -k st_ac13_`
- AC-14 — `cd web && npm run test -- src/features/chats/ChatLayout.test.tsx src/features/thread/Thread.test.tsx src/features/thread/ResultCard.test.tsx -t st_ac14_`
- AC-15 — `uv run pytest -q tests/test_run_links.py -k st_ac15_`
- AC-16 — `uv run pytest -q tests/test_profile_tools.py -k st_ac16_`
- AC-17 — `uv run pytest -q tests/test_profile_tools.py -k st_ac17_`
- AC-18 — `uv run pytest -q tests/test_profile_tools.py -k st_ac18_`
- AC-19 — `uv run pytest -q tests/test_profile_tools.py -k st_ac19_`
- AC-20 — `uv run pytest -q tests/test_model_choice.py -k st_ac20_`; the menu in `web/src/features/thread/ModelMenus.test.tsx` (`st_ac20_`)
- AC-21 — `uv run pytest -q tests/test_model_choice.py -k st_ac21_`; the menu in `web/src/features/thread/ModelMenus.test.tsx` (`st_ac21_`)
- AC-22 — `uv run pytest -q tests/test_model_choice.py -k st_ac22_`; the send body in `web/src/features/thread/Thread.test.tsx` (`st_ac22_`)
- AC-23 — `uv run pytest -q tests/test_profile_api.py -k st_ac23_`; the foot line in `web/src/features/thread/ModelMenus.test.tsx` (`st_ac23_`)
- AC-24 — `uv run pytest -q tests/test_model_choice.py -k st_ac24_`
- AC-25 — `uv run pytest -q tests/test_model_choice.py -k st_ac25_`; the menus in `web/src/features/thread/ModelMenus.test.tsx` (`st_ac25_`)
- AC-26 — `uv run pytest -q tests/test_profile_api.py -k st_ac26_`
- AC-27 — `uv run pytest -q tests/test_model_choice.py -k st_ac27_`; the menus in `web/src/features/thread/ModelMenus.test.tsx` (`st_ac27_`)
- AC-28 — `uv run pytest -q tests/test_model_choice.py -k st_ac28_`; the wake-up clause is proved by `A1-autonomous-analysis` AC-12 when it is built
- AC-29 — `uv run pytest -q tests/test_profiles.py tests/test_profile_api.py -k st_ac29_`
- AC-30 — `uv run pytest -q tests/test_isolation.py -k st_ac30_`

## 4. Open findings

_None._
