# Plan: A3: push notifications for messages the assistant sends first

- Spec: [spec.md](spec.md) · Project: assistant · Branch: `feature/a3-push` · Workflow: single-agent · Chunks: 2.1–2.2 opus | 2.3–2.4 | 2.5 | 2.6

## 1. Constraints

- 1.1 Onion layers: crypto, HTTP, the clock and randomness stay in `adapters/` and `entrypoints/`; `domain/` and `app/` get time and keys passed in. `PushSender` is a port because it has two implementations, the Web Push adapter and a test fake — skill `onion-architecture`, `assistant/main-spec` 4.1.1, `pyproject.toml` banned-api
- 1.2 Trader isolation: every store read of push subscriptions takes the trader ID, and a subscription is one device's and one trader's at a time — `assistant/main-spec` 4.3.2, AC-17, D-3
- 1.3 Logs: JSON lines with trader and chat IDs. They never contain the message text, a subscription's endpoint or keys, or the push private key. The `httpx` logger stays at WARNING, because at INFO it logs every request's full URL (an endpoint) — `assistant/main-spec` 4.8.1, AC-22, spec 7.2, `assistant/INSIGHTS.md` (2026-12-25, `httpx`)
- 1.4 The push key pair is kept in the database, with no new env var or `.env.example` line — D-2
- 1.5 Dependencies (founder, 2026-12-29): Web Push is our own code on `cryptography`, a direct dependency pinned at its version already in `uv.lock`, sent with `httpx`. No `pywebpush`, `vite-plugin-pwa` or Workbox. The VAPID `sub` claim is the chat's origin when `CHAT_BASE_URL` is `https`, and is left out otherwise; never an email — D-1
- 1.6 Sending never delays storing, showing or streaming a message: the chat service hands a push off and returns — spec 7.1
- 1.7 The chat app's fixed texts are in English, like the rest of the app (founder, 2026-12-29). The Notifications row follows `assistant/web/DESIGN.md` Settings and Buttons — spec 3.5, 7.3, skill `ui-design`
- 1.8 No change to `instructions/` or the tools the model is offered, so there is no eval step — spec 3.8
- 1.9 Test names start `pu_ac<n>_`. Tests that enter the app's lifespan use a weekend `now` and a fake `make_calendar` — `assistant/INSIGHTS.md` (2026-12-27 `make_calendar`, 2026-12-29 morning brief). A `caplog` count calls `caplog.clear()` first (2026-12-27)

## 2. Steps

### 2.1 [ ] Push types, notification text and storage
- Covers: AC-10, AC-14, AC-23
- Files: `src/assistant/domain/push.py` (new), `src/assistant/app/ports.py` (change), `src/assistant/adapters/store.py` (change), `tests/test_push_domain.py` (new), `tests/test_push_store.py` (new)
- Skills: onion-architecture
- Do: Add the following to `domain/push.py`:
  - `PushSubscription(endpoint, p256dh, auth)` and `PushKeys(private_key, public_key)`: frozen dataclasses holding base64url text.
  - `notification(chat_title: str, parts: Sequence[Part]) -> dict[str, str]`, returning `{"title", "body"}` by AC-14, with `BODY_LIMIT = 140` and the English no-text body.
  - `accepted(sub: PushSubscription) -> bool` by AC-23. It accepts `https` only, on these hosts: `fcm.googleapis.com`, `updates.push.services.mozilla.com`, `push.apple.com` and its subdomains, and subdomains of `notify.windows.com`. `p256dh` must decode to 65 bytes starting `0x04`, and `auth` to 16 bytes.

  Add these to `app/ports.py`:
  - `PushFailed(reason: str)`.
  - `PushSender` Protocol: `async send(sub: PushSubscription, payload: bytes) -> int`, which returns the push service's HTTP status and raises `PushFailed` on a timeout or transport error.
  - These `Store` methods, also implemented in the store: `push_keys() -> PushKeys | None`, `add_push_keys(keys) -> PushKeys` (insert-or-ignore, returns the stored pair, so the first wins), `put_push_subscription(trader_id, sub, now)` (upsert by endpoint, which moves the subscription to `trader_id`, AC-9), `holds_push_subscription(trader_id, endpoint) -> bool`, `push_subscriptions(trader_id) -> list[PushSubscription]`, and `delete_push_subscription(endpoint, trader_id: str | None = None) -> bool`.

  New tables: `push_keys`, with one row, and `push_subscriptions`, keyed by endpoint and holding `trader_id`. AC-10: both must survive reopening the file and a SQLite backup-API copy, since the daily backup copies the whole database (`entrypoints/backup.py`).
- Check: `uv run pytest -q tests/test_push_domain.py tests/test_push_store.py && uv run lint-imports`

### 2.2 [ ] Web Push sender
- Covers: AC-19, AC-21
- Files: `src/assistant/adapters/webpush.py` (new), `pyproject.toml` (change), `uv.lock` (change), `tests/test_webpush.py` (new)
- Skills: onion-architecture
- Do: Add `cryptography` as a direct dependency (constraint 1.5). In `adapters/webpush.py`:
  - `new_push_keys() -> PushKeys`: a P-256 pair, with the public key as the raw uncompressed point.
  - `encrypt(payload, sub, *, salt=None, server_key=None) -> bytes`: `aes128gcm` by RFC 8291 §3–4 and RFC 8188. Prove it byte for byte against the example in RFC 8291 Appendix A, injecting its salt and server key. This covers spec 7.2: the push service never sees the text.
  - `vapid_header(endpoint, keys, subject: str | None, now) -> str`: `vapid t=<ES256 JWT>, k=<public key>`, where `aud` is the endpoint's origin, `exp` is `now` + 1 h, and `sub` is present only when it is given (constraint 1.5).
  - `WebPushSender(keys, subject, now, transport=None)`, which satisfies `PushSender`. It POSTs the encrypted body with `TTL: 86400` (AC-19), `Content-Encoding: aes128gcm` and `Authorization`. It times out after 10 s and raises `PushFailed` naming the reason (AC-21).

  Tests run on `httpx.MockTransport`.
- Check: `uv run pytest -q tests/test_webpush.py && uv run lint-imports`

### 2.3 [ ] Push for every notice and every completed service-started turn
- Covers: AC-11, AC-12, AC-13, AC-17, AC-20, AC-21, AC-22
- Files: `src/assistant/app/push.py` (new), `src/assistant/app/chat.py` (change), `src/assistant/entrypoints/api.py` (change), `tests/test_push.py` (new)
- Skills: onion-architecture
- Do: `app/push.py` gets `Notifier(store, sender: PushSender)`:
  - `message_added(trader_id, message) -> None` returns at once (spec 7.1). For each of that trader's subscriptions (AC-17), it starts one send task on the running loop. With no running loop, it logs and skips. The payload is JSON `{"title", "body", "chat_id"}`, built from `notification()` and the chat's title.
  - A 404 or 410 answer deletes the subscription (AC-20). Any other answer of 400 or above, or a `PushFailed`, logs one failure line and does not retry (AC-21). Every send logs `trader`, `chat`, the push service's host and its status (AC-22), on logger `assistant.push`.
  - `async drain()` and `cancel()` handle tests and shutdown.

  `ChatService` takes a keyword argument `notifier: Notifier | None = None`:
  - `relay_notices` pushes each notice it relays (AC-11). This covers notices that `asst` stores from its own process, and the budget notices of 6.8.
  - `_finish` pushes when the status is `complete` and the reply was started by `_wake` or `_send_review` (AC-12, AC-13, spec 3.2), using a flag on `_Reply`. When `_failed_review` made a notice, only the notice is pushed.
  - `shutdown` cancels pending sends.

  In `create_app`:
  - Read the key pair as `store.push_keys() or store.add_push_keys(new_push_keys())` (D-2).
  - Build `WebPushSender` with the subject from constraint 1.5.
  - Add a `push_sender: PushSender | None = None` parameter for tests.
- Check: `uv run pytest -q tests/test_push.py tests/test_notify.py tests/test_wake_ups.py tests/test_review_messages.py && uv run lint-imports`

### 2.4 [ ] Push API and logout
- Covers: AC-3, AC-6, AC-7, AC-8, AC-9, AC-10, AC-23
- Files: `src/assistant/entrypoints/push_api.py` (new), `src/assistant/entrypoints/auth.py` (change), `src/assistant/entrypoints/api.py` (change), `tests/test_push_api.py` (new)
- Skills: onion-architecture
- Do: Every route below takes the session trader and answers 401 without one. The shapes are not contract (overlay 9.2), but step 2.6 binds to them:
  - `GET /api/push/key` → `{"public_key"}`. The private key is never in any answer (spec 7.2).
  - `PUT /api/push/subscription` with `{"endpoint", "keys": {"p256dh", "auth"}}` → 204, stored at once and moved from another trader (AC-3, AC-9). It answers 422 `{"code": "push_unsupported"}` with nothing stored when `accepted()` is false (AC-23).
  - `POST /api/push/subscription/state` with `{"endpoint"}` → `{"on": bool}`, true only while the session trader holds it (AC-7).
  - `DELETE /api/push/subscription` with `{"endpoint"}` → 204 (AC-6).
  - `POST /api/logout` takes an optional `{"endpoint"}` and deletes that subscription when the session trader holds it, then ends the session (AC-8). It still works with no body.

  `api.py` mounts the router and serves `.webmanifest` as `application/manifest+json`.

  AC-10: two `create_app` calls on one database file give the same public key.
- Check: `uv run pytest -q tests/test_push_api.py tests/test_auth_api.py && uv run lint-imports`

### 2.5 [ ] Installable chat app and its service worker
- Covers: AC-1, AC-15, AC-16, AC-18
- Files: `web/public/manifest.webmanifest` (new), `web/public/icons/icon.svg` (new), `web/public/icons/icon-180.png` (new), `web/public/icons/icon-192.png` (new), `web/public/icons/icon-512.png` (new), `web/design/icons.mjs` (new), `web/index.html` (change), `web/src/sw/handlers.ts` (new), `web/src/sw/handlers.test.ts` (new), `web/src/sw/sw.ts` (new), `web/vite.config.ts` (change), `web/src/main.tsx` (change), `web/playwright.config.ts` (change), `web/e2e/install.spec.ts` (new)
- Skills: ui-design, react-spa
- Do:
  - Manifest: name and short name `Trading Assistant`, `start_url` `/chats`, scope `/`, `display` `standalone`, and colours from `DESIGN.md`.
  - Icon (founder, 2026-12-29): an opaque ink square with "TA" in the surface colour. `icons.mjs` renders the SVG to the PNGs once with Playwright.
  - `index.html` links the manifest, the 180 px `apple-touch-icon`, `theme-color` and the Apple web-app title and capable metas.
  - `handlers.ts` holds pure functions with injected clients: `pushAction(data, windows)` returns either no notification while any window is visible (AC-18) or one with `tag` = `chat_id` (AC-16) and `data.url` = `/chats/<chat_id>`; `clickAction(url, windows)` returns either focus-and-navigate on an open window or open a new one (AC-15).
  - `sw.ts` wires `push` and `notificationclick` to those functions and has no `fetch` handler (spec 3.3). Vite builds it to `dist/sw.js`.
  - `main.tsx` registers `/sw.js` in production builds.
  - Playwright blocks service workers in every spec except `install.spec.ts`, so the page mocks keep working.
  - `install.spec.ts` checks for no installability errors through CDP `Page.getInstallabilityErrors`, the manifest fields, the icon sizes, and that `/sw.js` registers at scope `/`.
- Check: `cd web && npm run test -- src/sw/handlers.test.ts && npm run build && npm run e2e -- e2e/install.spec.ts e2e/login.spec.ts`

### 2.6 [ ] Notifications row on Settings, and logout
- Covers: AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-23
- Files: `web/src/features/settings/NotificationsRow.tsx` (new), `web/src/features/settings/NotificationsRow.test.tsx` (new), `web/src/features/settings/SettingsPage.tsx` (change), `web/src/api/client.ts` (change), `web/src/features/login/Login.test.tsx` (change), `web/e2e/mock.ts` (change), `web/DESIGN.md` (change)
- Skills: ui-design
- Do: The row sits outside the Save form and has four states, stated in words (AC-2, spec 7.3):
  - **not supported**: no `serviceWorker` or `PushManager`. It shows the Home Screen line on iPhone and iPad (AC-5).
  - **blocked**: permission `denied`, with the how-to line (AC-4).
  - **on**: the browser's subscription uses the key from `/api/push/key` and `state` says `on` (AC-7).
  - **off**: everything else.

  Turn on asks for permission, then:
  - It drops any subscription made under another key, subscribes with `userVisibleOnly`, and PUTs the subscription (AC-3, AC-9).
  - On 422, it unsubscribes in the browser, stays off and shows the unsupported-service line (AC-23).

  Turn off DELETEs the subscription and unsubscribes (AC-6). `useLogout` sends the browser's endpoint, when there is one, in the logout body and unsubscribes in the browser, without blocking the logout (AC-8, founder 2026-12-29). The e2e mock answers the push routes. Add one line on the row to `DESIGN.md` Settings (founder, 2026-12-29). Run the whole `npm run test`, because app-level mocks answer unknown paths with other shapes (`assistant/INSIGHTS.md` 2026-12-26). Also run the e2e specs that open Settings, because a new control can make unnamed locators ambiguous (2026-12-29).
- Check: `cd web && npm run test && npm run build && npm run e2e -- e2e/shared.spec.ts e2e/frame.spec.ts e2e/whole-app.spec.ts`

## 3. Verification

- AC-1 — `cd web && npm run build && npm run e2e -- e2e/install.spec.ts`; Safari's Add to Home Screen on iPhone and iPad only on a device after deploy (spec Done when)
- AC-2 — `cd web && npm run test -- src/features/settings/NotificationsRow.test.tsx -t pu_ac2_`
- AC-3 — `uv run pytest -q tests/test_push_api.py -k pu_ac3_`; the row in `web/src/features/settings/NotificationsRow.test.tsx` (`pu_ac3_`)
- AC-4 — `cd web && npm run test -- src/features/settings/NotificationsRow.test.tsx -t pu_ac4_`
- AC-5 — `cd web && npm run test -- src/features/settings/NotificationsRow.test.tsx -t pu_ac5_`
- AC-6 — `uv run pytest -q tests/test_push_api.py -k pu_ac6_`; the row in `web/src/features/settings/NotificationsRow.test.tsx` (`pu_ac6_`)
- AC-7 — `uv run pytest -q tests/test_push_api.py -k pu_ac7_`; the row in `web/src/features/settings/NotificationsRow.test.tsx` (`pu_ac7_`)
- AC-8 — `uv run pytest -q tests/test_push_api.py -k pu_ac8_`; the logout in `web/src/features/login/Login.test.tsx` (`pu_ac8_`)
- AC-9 — `uv run pytest -q tests/test_push_store.py tests/test_push_api.py -k pu_ac9_`
- AC-10 — `uv run pytest -q tests/test_push_store.py tests/test_push_api.py -k pu_ac10_`
- AC-11 — `uv run pytest -q tests/test_push.py -k pu_ac11_`
- AC-12 — `uv run pytest -q tests/test_push.py -k pu_ac12_`
- AC-13 — `uv run pytest -q tests/test_push.py -k pu_ac13_`
- AC-14 — `uv run pytest -q tests/test_push_domain.py -k pu_ac14_`
- AC-15 — `cd web && npm run test -- src/sw/handlers.test.ts -t pu_ac15_`; the real tap only on a device after deploy
- AC-16 — `cd web && npm run test -- src/sw/handlers.test.ts -t pu_ac16_`
- AC-17 — `uv run pytest -q tests/test_push.py -k pu_ac17_`
- AC-18 — `cd web && npm run test -- src/sw/handlers.test.ts -t pu_ac18_`
- AC-19 — `uv run pytest -q tests/test_webpush.py -k pu_ac19_`
- AC-20 — `uv run pytest -q tests/test_push.py -k pu_ac20_`
- AC-21 — `uv run pytest -q tests/test_push.py tests/test_webpush.py -k pu_ac21_`
- AC-22 — `uv run pytest -q tests/test_push.py -k pu_ac22_`
- AC-23 — `uv run pytest -q tests/test_push_domain.py tests/test_push_api.py -k pu_ac23_`; the row's line in `web/src/features/settings/NotificationsRow.test.tsx` (`pu_ac23_`)

## 4. Open findings

_None._
