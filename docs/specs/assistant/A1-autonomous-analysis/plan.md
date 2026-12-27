# Plan: A1 autonomous analysis: code execution, wake-ups and the parameter-search method

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a1-autonomous-analysis` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3 | 2.4–2.6 | 2.7 | 2.8

## 1. Constraints

- 1.1 Onion layers: domain has no I/O, app holds the use cases and ports, adapters and entrypoints sit outside; `uv run lint-imports` passes — skill `onion-architecture`, `assistant/CLAUDE.md` Conventions
- 1.2 Every store read and write takes the trader ID; another trader's chat, mark or job reads as missing — `assistant/main-spec` 2.2, `A0-runtime` AC-12
- 1.3 Tests use the scripted fake model (`tests/fakes.py` `ScriptedModel`) and `FakeBacktester`, and for the Anthropic adapter `httpx2.MockTransport`; no test calls a paid provider — spec 7.5, `A0-runtime` 7.4, `assistant/INSIGHTS.md` (anthropic 2.x on `httpx2`)
- 1.4 Log lines carry trader ID, chat ID and job IDs, never code, code output, tool results or a mark's note — spec 7.4, `A0-runtime` 7.2
- 1.5 Replayed turns stay byte-identical; thinking is dropped only when the fingerprint differs. Adding the code execution tool and `wait_for_jobs` changes the tool definitions, so older chats lose their thinking once; that is expected — `assistant/INSIGHTS.md` (Sonnet 5.6 thinking replay, prefix checks), `app/chat.py` `_history`, `_turns`
- 1.6 Programmatic tool calling, from Anthropic docs "Programmatic tool calling" and "Code execution tool" (read 2026-12-27): the tool is `{"type": "code_execution_20260521", "name": "code_execution"}`; a tool code may call carries `"allowed_callers": ["direct", "code_execution_20260521"]`; a call from code is a `tool_use` block whose `caller` is `{"type": "code_execution_20260120", "tool_id": <server_tool_use id>}`; the user turn that answers calls from code holds only `tool_result` blocks, each `content` a string; the next request must send the response's `container` ID while calls from code wait; `pause_turn` is continued by sending the turn back as it is, with the container; results come as `code_execution_tool_result`, `bash_code_execution_tool_result` or `text_editor_code_execution_tool_result`, an error as content `*_tool_result_error` with `error_code`. `allowed_callers` is not a security boundary, so the loop refuses calls from code to any tool outside AC-1's set (spec 7.2)
- 1.7 Planning answers (founder, 2026-12-27): each model call of a reply sends the container of the call before it, and a new reply starts without one (spec 8.1); in a model round that answers any call from code, each `get_job` wait is granted at most `CODE_WAIT = 180` s, still drawn from the reply's waits (AC-3, spec 6.5); the marking tool is `wait_for_jobs`, offered on both providers and never callable from code (AC-1, AC-8); the paused notice (AC-15) and the budget notice of a mark (AC-18) reach the model as one `<notice>` line naming the job IDs it no longer waits for and why, never the note (spec 9.4); Stop waiting is a ghost button, 28 px (44 px on phones), at the right of the waiting cue, which `implement` adds to `web/DESIGN.md` "Waiting cue" and Known Gaps (skill `ui-design` rule 2)
- 1.8 A reply whose last stored turn leaves a code run open (a `server_tool_use` with no result block in that turn: cut while code waited, or after `pause_turn`) is replayed as text only, as `_replay` already does for a stale reply ending in tool results; otherwise its blocks would answer calls the API no longer waits for — Anthropic docs "Programmatic tool calling", Message formatting restrictions
- 1.9 The user turn that starts a wake-up stays in every later request's history unchanged (spec 9.4, D-2): `<wake-up>` then the WakePart's note and jobs as JSON with `<` escaped, as `_notice` quotes a card
- 1.10 The chat app matches `web/DESIGN.md` ("Code execution", "A wake-up reply", "Waiting cue", "Notices in the thread") and the artboards `web/design/screens/CodeRunStates.png`, `WakeUp.png`, `WakeUpPhone.png`, `NoticeStates.png` — skill `ui-design`
- 1.11 Each criterion's tests carry `aa_ac<n>_` in their name (pytest `test_aa_ac9_…`, Vitest titles `aa_ac9_ …`), so the Verification selectors find them and no other spec's tests — `A1-runtime-limits` plan naming
- 1.12 `implement` changes ARCH-7.3 as D-1 says, and adds the conventions 5.4 notes the steps name — spec D-1, conventions 5.4

## 2. Steps

### 2.1 [ ] Offer code execution on Anthropic and read its blocks
- Covers: AC-2
- Files: `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/adapters/model_anthropic.py` (change), `assistant/src/assistant/app/tools.py` (change), `assistant/src/assistant/domain/chats.py` (change), `assistant/tests/test_model_anthropic.py` (change), `assistant/tests/test_backtester_tools.py` (change)
- Skills: onion-architecture
- Do: Ports: `ToolUse.caller: str | None = None` (the `server_tool_use` ID of a call from code), new events `CodeRun(id: str, name: str, input: dict[str, Any])` and `CodeResult(id: str, output: str, error: str | None)` (`error` set when the run failed: its `error_code`, or `stderr` with a non-zero `return_code`), `Stop` adds `"pause_turn"`, `TurnEnd.container: str | None = None`, `ModelRequest.container: str | None = None` (1.6). The adapter sends `container` when set, emits `CodeRun` at a `server_tool_use` block's stop and `CodeResult` for each result block kind of 1.6, keeps those blocks in `raw_content` as sent, and maps `pause_turn`. `tools.py`: `CODE_TOOL = {"type": "code_execution_20260521", "name": "code_execution"}`, `code_callable(name) -> bool` (`current_time` and every `backtester` tool of `A1-backtests-in-chat` AC-1, AC-1 here), `definitions(tools, code_execution: bool = False)` adding `CODE_TOOL` and `allowed_callers` (1.6) when True. `domain/chats.py`: `CodeCall` TypedDict `{id, name, args, status: "running"|"done"|"failed", result}` and `CodePart` `{type: "code", id, name, code: str, status, calls: list[CodeCall], output: str | None, error: str | None}` in `Part`.
- Check: `uv run pytest -q -x --tb=short tests/test_model_anthropic.py tests/test_backtester_tools.py tests/test_model_openrouter.py && uv run lint-imports`

### 2.2 [ ] Run code in replies and answer its calls through our tools
- Covers: AC-1, AC-3, AC-5, AC-6, AC-7
- Files: `assistant/src/assistant/app/chat.py` (change), `assistant/src/assistant/app/tools.py` (change), `assistant/src/assistant/app/replies.py` (change), `assistant/tests/test_code_execution.py` (new), `assistant/tests/test_chat_turn.py` (change)
- Skills: onion-architecture
- Do: `ChatService` builds its definitions with `code_execution=model.provider == "anthropic"` (AC-1, AC-2). In `_call`, `CodeRun` adds a running `CodePart` (`code` is the input's `code`, `command`, or the file operation as text) and `CodeResult` ends it; a `ToolUse` with a `caller` adds a `CodeCall` to that run's part, never a `ToolPart`, so no card and no report-back follow (AC-7; `domain/cards.py` reads only tool parts). Each change publishes `{"type": "code", **part}` on the reply stream. The round runs the running calls of this call, direct and from code, at once (`A1-backtests-in-chat` AC-38); a call from code runs through `run_tool` with the reply's `Waits` (AC-3), fails with an error naming the tool when `code_callable` is false (1.6), never runs `keep_job`, and takes the `CODE_WAIT` cap of 1.7. `pause_turn` stores the turn and calls again with no user turn; each call sends the previous call's `container` (1.7). At the end of a reply (`_finish`) and at `recover`, a running code run and its running calls end failed: the calls with `NOT_RUN`, the run with an error saying the reply ended before the code finished (AC-6). `_turns` answers code calls from the `CodePart`s' calls and applies 1.8. Log each code run's end with trader, chat and duration (spec 7.4). Changes `A1-backtests-in-chat` AC-12 and AC-23 (calls from code bring no card and no report-back, AC-7).
- Check: `uv run pytest -q -x --tb=short tests/test_code_execution.py tests/test_chat_turn.py tests/test_compaction.py tests/test_budget_chat.py && uv run lint-imports`

### 2.3 [ ] Store marks and offer `wait_for_jobs`
- Covers: AC-8, AC-9, AC-11, AC-19
- Files: `assistant/src/assistant/domain/marks.py` (new), `assistant/src/assistant/app/marks.py` (new), `assistant/src/assistant/app/ports.py` (change), `assistant/src/assistant/adapters/store.py` (change), `assistant/src/assistant/app/tools.py` (change), `assistant/src/assistant/app/report_backs.py` (change), `assistant/tests/test_marks.py` (new), `assistant/tests/test_store.py` (change)
- Skills: onion-architecture
- Do: `domain/marks.py`: `MarkState = Literal["waiting", "woke", "cancelled", "budget"]`; frozen `MarkJob(job_id, status: str | None, run_id, link, error)` (status None until it ended) and `Mark(id, trader_id, chat_id, reply_id, note, choice: ModelChoice, jobs: tuple[MarkJob, ...], state, made_at, ended_at)` with `due` (waiting and every job ended); `returned_jobs(messages_parts) -> set[str]` (every `job_id` string in a done tool result, direct or from code). Store (port and SQLite tables `marks`, `mark_jobs`): `add_mark`, `mark(trader_id, chat_id, mark_id)`, `marks(trader_id, chat_id)`, `waiting_marks(trader_id=None)`, `end_mark_job(job_id, status, run_id, link, error) -> list[Mark]` (waiting marks only, again changes nothing), `end_mark(trader_id, mark_id, state, now) -> bool` (from `waiting` only). `ToolContext` gets `chat_id`, `reply_id`, `choice` and `returned_jobs`. `app/marks.py`: `marks_tool(port, new_id) -> Tool` named `wait_for_jobs`, input `{job_ids: [str] (1+), note: str}`, which reads each job (`port.job`), refuses naming the job as AC-9 says, counts a job ended when its answer is final or `store.finished_job` holds it (AC-11; no await between that read and `add_mark`), stores the mark with the context's choice (AC-12) and returns `{mark_id, waiting: n}`; `job_ended(store, event)` records a `job.finished` event's final state in each waiting mark (AC-19). `ReportBacks.job_finished` calls a `marks_ended: Callable[[dict[str, Any]], None]` hook after its report-backs (AC-14), whose `StoreError` leaves the cursor before the event (`A1-backtests-in-chat` AC-20). Log made and ended marks (spec 7.4).
- Check: `uv run pytest -q -x --tb=short tests/test_marks.py tests/test_store.py tests/test_report_backs.py && uv run lint-imports`

### 2.4 [ ] Wake the model when a mark's jobs have ended
- Covers: AC-10, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-25, AC-29
- Files: `assistant/src/assistant/app/chat.py` (change), `assistant/src/assistant/domain/chats.py` (change), `assistant/src/assistant/app/replies.py` (change), `assistant/tests/test_wake_ups.py` (new)
- Skills: onion-architecture
- Do: `domain/chats.py`: `WakePart {type: "wake", mark_id, note, jobs: list[{job_id, status, run_id, link, error}]}`, and `MarkNoticePart {type: "mark_notice", reason: "paused"|"budget", job_ids: list[str], in_a_row: int | None, spend_usd, budget_usd, resets_at}` (budget fields None for `paused`). `ChatService`: offers the `wait_for_jobs` tool of 2.3 with the reply's context; `job_ended(event)` (the 2.3 hook) then `wake_due()`; `wake_due()` for each chat with a due mark and no reply being written, oldest mark first, one at a time: budget used up → end the mark `budget` and add a `MarkNoticePart` notice (AC-18); `WAKE_LIMIT = 50` wake-up replies since the chat's last trader message → end every waiting mark of the chat `cancelled` and add a `paused` notice (AC-15); else end it `woke` and start a chat reply whose first part is the mark's `WakePart`, with the mark's choice (AC-10, AC-12, AC-25), the chat unread and announced as a notice is (AC-13). `_finish` calls `wake_due()` after its report-backs (AC-14). `_history` adds the user turn of 1.9 before each wake-up reply, the one being written too; `_notice` quotes a `MarkNoticePart` as the line of 1.7. `stop` of a running reply ends every waiting mark of the chat `cancelled` (AC-16); `retry` ends those the replaced reply made (AC-17), and a retried wake-up starts with the old `WakePart` and the mark's choice (AC-29). Every mark change is published to the trader as `{"type": "mark", "chat_id", "mark": {id, reply_id, jobs: int, state}}`. Log wake-ups and cancels with what cancelled them (spec 7.4). Changes `A0-runtime` AC-19 and AC-46 only by adding to them, so no 5.4 note.
- Check: `uv run pytest -q -x --tb=short tests/test_wake_ups.py tests/test_chat_turn.py tests/test_budget_chat.py && uv run lint-imports`

### 2.5 [ ] Serve marks to the chat app, stop one, and wake at start
- Covers: AC-19, AC-26, AC-27, AC-28
- Files: `assistant/src/assistant/entrypoints/chat_api.py` (change), `assistant/src/assistant/entrypoints/api.py` (change), `assistant/src/assistant/entrypoints/isolation.py` (change), `assistant/tests/test_chat_api.py` (change), `assistant/tests/test_api.py` (change)
- Skills: onion-architecture
- Do: `GET /api/chats/{chat_id}` adds `marks: [{id, reply_id, jobs, state}]`; `/api/events` carries the `mark` event of 2.4; `POST /api/chats/{chat_id}/marks/{mark_id}/stop` answers 202 and ends that mark `cancelled` when it waits, cancelling no job (AC-28), 404 for a mark the trader does not have; the isolation check lists it. `create_app` passes `chats.job_ended` to `ReportBacks` and calls `chats.wake_due()` in the lifespan once the loop runs, after `recover` (AC-19; `assistant/INSIGHTS.md`, `recover` runs before the loop).
- Check: `uv run pytest -q -x --tb=short tests/test_chat_api.py tests/test_api.py tests/test_isolation.py && uv run lint-imports`

### 2.6 [ ] State the search method and how to use code and marks in the instructions
- Covers: AC-20, AC-21, AC-22, AC-23, AC-24 (proved only on the server, after deploy)
- Files: `assistant/instructions/assistant.md` (change), `assistant/tests/test_instructions.py` (new)
- Skills: —
- Do: New rules as principles with defaults (D-3, D-6, `assistant/main-spec` D-14): the method of AC-20 with its defaults, the report of AC-21, figures derived across results computed with code (AC-22), `wait_for_jobs` for jobs that outlast the reply and telling the trader (AC-23); also what `<wake-up>` tags hold (1.9), that tools called from code return JSON text, that calls from code bring no result card (so the chosen config's runs get a direct `get_run_summary`, AC-21), and that each reply runs code in a new sandbox (1.7). The test asserts each criterion's principle and every default number of AC-20 are in the file.
- Check: `uv run pytest -q -x --tb=short tests/test_instructions.py tests/test_facts.py`

### 2.7 [ ] Show code runs and wake-up replies
- Covers: AC-4, AC-5, AC-6, AC-13, AC-25
- Files: `assistant/web/src/api/types.ts` (change), `assistant/web/src/api/stream.ts` (change), `assistant/web/src/features/thread/CodeRun.tsx` (new), `assistant/web/src/features/thread/WakeUp.tsx` (new), `assistant/web/src/features/thread/parts.tsx` (change), `assistant/web/src/features/thread/Thread.tsx` (change), `assistant/web/src/features/thread/parts.test.tsx` (change), `assistant/web/src/features/thread/Thread.test.tsx` (change), `assistant/web/e2e/mock.ts` (change), `assistant/web/e2e/thread.spec.ts` (change)
- Skills: ui-design, react-spa
- Do: Types for `CodePart`, `CodeCall`, `WakePart`, `MarkNoticePart`, `Mark`, the `code` stream frame and the `mark` trader event, as 2.1, 2.4 and 2.5 fixed them; `OpenChat.marks`. The stream replaces a code part by `id`. `CodeRun.tsx`: the "Code execution" row of DESIGN.md, failed state and failed calls (AC-4, AC-5), drawn from the stored part after a reload (AC-6); code and output as text, never HTML (spec 9.1, 9.2). `WakeUp.tsx`: the Woke up row, collapsed, with the note as plain text and each job (AC-25, spec 9.4). A reply whose first part is a `WakePart` gets the line `The assistant went on by itself · HH:MM` in the profile's zone (`lib/time.ts`) and no trader message before it (AC-13). Run the `web-design-guidelines` review on the changed files before reporting.
- Check: `cd web && npm run test -- src/features/thread/parts.test.tsx src/features/thread/Thread.test.tsx && npm run build && npm run e2e -- e2e/thread.spec.ts`

### 2.8 [ ] Show the waiting cue, Stop waiting and the mark notices
- Covers: AC-15, AC-18, AC-26, AC-27, AC-28
- Files: `assistant/web/src/api/client.ts` (change), `assistant/web/src/api/events.ts` (change), `assistant/web/src/features/thread/WaitingCue.tsx` (new), `assistant/web/src/features/thread/Thread.tsx` (change), `assistant/web/src/features/thread/parts.tsx` (change), `assistant/web/src/features/thread/Thread.test.tsx` (change), `assistant/web/src/api/events.test.ts` (new), `assistant/web/e2e/mock.ts` (change), `assistant/web/e2e/thread.spec.ts` (change)
- Skills: ui-design, react-spa
- Do: `events.ts` upserts a `mark` event into the open chat's `marks`. `WaitingCue.tsx` under the reply whose `id` is the mark's `reply_id`: `waiting` shows the cue with the mark's job count and the Stop waiting button of 1.7 (AC-26), which posts the stop of 2.5 (AC-28); `cancelled` and `budget` show `■ Stopped waiting for n backtests.` (AC-27); `woke` shows nothing (spec 6.13). A notice with a `MarkNoticePart` shows the DESIGN.md "Notices in the thread" strip: `paused` with its text (AC-15), `budget` with the spend, budget and reset as the budget notices do (AC-18, `A1-settings` AC-14). Run the `web-design-guidelines` review on the changed files before reporting.
- Check: `cd web && npm run test -- src/features/thread/Thread.test.tsx src/api/events.test.ts && npm run build && npm run e2e -- e2e/thread.spec.ts`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_backtester_tools.py tests/test_code_execution.py -k aa_ac1_`
- AC-2 — `uv run pytest -q tests/test_backtester_tools.py tests/test_code_execution.py -k aa_ac2_`
- AC-3 — `uv run pytest -q tests/test_code_execution.py -k aa_ac3_`
- AC-4 — `cd web && npm run test -- src/features/thread/parts.test.tsx -t aa_ac4_`
- AC-5 — `uv run pytest -q tests/test_code_execution.py -k aa_ac5_`; the failed row in `cd web && npm run test -- src/features/thread/parts.test.tsx -t aa_ac5_`
- AC-6 — `uv run pytest -q tests/test_code_execution.py -k aa_ac6_`; after a reload in `cd web && npm run build && npm run e2e -- e2e/thread.spec.ts -g aa_ac6_`
- AC-7 — `uv run pytest -q tests/test_code_execution.py -k aa_ac7_`
- AC-8 — `uv run pytest -q tests/test_marks.py -k aa_ac8_`
- AC-9 — `uv run pytest -q tests/test_marks.py -k aa_ac9_`
- AC-10 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac10_`
- AC-11 — `uv run pytest -q tests/test_marks.py -k aa_ac11_`
- AC-12 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac12_`
- AC-13 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac13_`; the line in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t aa_ac13_`
- AC-14 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac14_`
- AC-15 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac15_`; the strip in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t aa_ac15_`
- AC-16 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac16_`
- AC-17 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac17_`
- AC-18 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac18_`; the strip in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t aa_ac18_`
- AC-19 — `uv run pytest -q tests/test_marks.py tests/test_api.py -k aa_ac19_`
- AC-20 — `uv run pytest -q tests/test_instructions.py -k aa_ac20_`
- AC-21 — `uv run pytest -q tests/test_instructions.py -k aa_ac21_`
- AC-22 — `uv run pytest -q tests/test_instructions.py -k aa_ac22_`
- AC-23 — `uv run pytest -q tests/test_instructions.py -k aa_ac23_`
- AC-24 — Only on the server, after the founder's `./deploy.sh server` exits 0 for both projects: ask in the chat "find the best parameters for `sample_ma_cross/eurusd_h1` over 2023–2025", send nothing more, and check that at least 6 configs ran, that the last reply names the chosen config with the result cards of its in-sample and out-of-sample runs, and that each figure in it matches a run summary or code output shown in the chat.
- AC-25 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac25_`; the row in `cd web && npm run test -- src/features/thread/parts.test.tsx -t aa_ac25_`
- AC-26 — `uv run pytest -q tests/test_chat_api.py -k aa_ac26_`; the cue in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t aa_ac26_`
- AC-27 — `uv run pytest -q tests/test_chat_api.py -k aa_ac27_`; the cue in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t aa_ac27_`
- AC-28 — `uv run pytest -q tests/test_chat_api.py -k aa_ac28_`; the button in `cd web && npm run test -- src/features/thread/Thread.test.tsx -t aa_ac28_`
- AC-29 — `uv run pytest -q tests/test_wake_ups.py -k aa_ac29_`

## 4. Open findings

_None._
