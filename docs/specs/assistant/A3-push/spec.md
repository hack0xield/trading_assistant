# A3: push notifications for messages the assistant sends first

- Status: approved
- Stage: — (block 12 of `assistant/main-spec`; settles its gap 6.6). Done when, for this spec: on the server, with the installed chat app closed on the founder's phone, an `asst notify hack0xield <text>` and the next news warning or morning brief each arrive as a notification, and tapping one opens that chat.
- Sources: founder's interview (2026-12-29: all **[P]** answers accepted); BIZ-9.1, BIZ-10.2, BIZ-10.3, BIZ-10.5, BIZ-10.6; `assistant/main-spec` block 12, 2.6, 2.7, 3.5.1, 4.4.3, 4.6.1, 4.6.2, 4.8.1, 6.6, 8.5.3; `A0-runtime` AC-4, AC-5, AC-25, D-1, D-3; `A1-backtests-in-chat` D-2; `A1-runtime-limits` D-2; `A1-autonomous-analysis` D-2; `A2-discipline` D-4; `A2-challenge-guard` D-4; `A3-morning-brief` D-1, 3.7; `A3-reminders` D-2, D-6, 3.6, 3.7; `assistant/web/DESIGN.md` (Settings, Buttons); `assistant/src/assistant/app/chat.py` (`add_notice`, wake-ups), `assistant/src/assistant/adapters/store.py` (every message the service adds marks its chat unread); `assistant/web/` (no web app manifest, no service worker); Web Push protocol RFC 8030, message encryption RFC 8291, VAPID RFC 8292
- Supersedes: —

## 1. Problem and motivation

- 1.1 The assistant writes first: morning briefs, news warnings, trade reviews, discipline alerts, drawdown warnings, backtest report-backs and wake-up turns (BIZ-9.1, main-spec 4.6.1). The chat app shows them live only while it is open (`A0-runtime` AC-25); a trader whose browser is closed learns of a news warning after the news (main-spec 6.6).
- 1.2 BIZ-10.3 asks for push notifications on desktop and mobile. No stage item owns them; main-spec block 12 does, before the A3 stage is done.
- 1.3 Users: the trader, who turns notifications on per device and reads them on the lock screen or desktop; the service, which sends one push per message it adds without the trader writing it.

## 2. Goals

- 2.1 The chat app can be installed on a phone or desktop and opens full screen with its own name and icon, which iPhone needs for any push (D-1).
- 2.2 The trader turns push on or off per device on the Settings page.
- 2.3 Every message the service adds to a trader's chat without the trader writing it reaches each of the trader's devices with push on, showing the chat's title and the start of the message; a tap opens that chat.
- 2.4 A device gets only the messages of the trader who turned push on there (BIZ-10.5).

## 3. Non-goals

- 3.1 A choice by message type, quiet hours and mutes (BIZ-9.2, BIZ-9.3) — A4.3 (main-spec 8.5.3); warnings at night push too, and the trader can turn push off on a device.
- 3.2 A push for the model's reply to the trader's own message — the trader has just written; a long task reports back through wake-up turns and report-backs, which push.
- 3.3 Offline use and caching of the chat app — not asked for; the service worker handles pushes and taps only.
- 3.4 Native apps, and Telegram, email or SMS as channels — D-1.
- 3.5 A design canvas round for the Notifications row and the app icon — founder, 2026-12-29: the row follows the Settings rows of `DESIGN.md`, the icon is a plain monogram in the ink colour.
- 3.6 An unread count on the app icon — minimal first (main-spec 2.7).
- 3.7 Push in the deploy-time isolation check — that check works through the chat API; AC-17 is proven by tests.
- 3.8 Any change to the model's instructions, facts or tools — the model words a message as before and knows nothing of push, so no eval run is needed.

## 4. User stories

- 4.1 As a trader, I add the chat app to my phone's Home Screen, open Settings, press Turn on and allow notifications; at 14:58 my locked phone shows "Morning brief" with the start of the news warning, and a tap opens that chat.
- 4.2 As a trader at my desk with the chat app open, a report-back appears live in the chat, and my laptop shows no notification for it.

## 5. Acceptance criteria

### Installable app

- **AC-1** The chat app shall be installable from Chrome on Android and desktop, and from Safari's Add to Home Screen on iPhone and iPad, and the installed app shall open full screen at the chat list with the name Trading Assistant and its icon. (covers BIZ-10.3)

### Settings

- **AC-2** WHEN a trader opens Settings, the page shall show a Notifications row for this device, outside the form that Save stores, in one of four states: on, off, blocked in the browser, or not supported here. (covers BIZ-10.3)
- **AC-3** WHILE the row is off, WHEN the trader presses Turn on and the browser grants permission to notify, the service shall store this device's push subscription for the session trader at once, without Save, and the row shall show on.
- **AC-4** IF the browser refuses permission to notify, THEN the row shall show blocked, say how to allow notifications for this site in the browser's settings, and the service shall store nothing.
- **AC-5** IF the browser offers no Web Push, THEN the row shall show not supported with no Turn on control, and on iPhone and iPad it shall say to add the app to the Home Screen and turn notifications on there.
- **AC-6** WHILE the row is on, WHEN the trader presses Turn off, the service shall delete this device's subscription, the row shall show off, and the device shall get no further push.
- **AC-7** The row shall show on only while the service holds this browser's subscription for the session trader under the service's current push key (D-2); otherwise it shall show off, or blocked or not supported where AC-4 or AC-5 applies.
- **AC-8** WHEN a trader logs out on a device with push on, the service shall delete that device's subscription, so the device gets no push for that trader after the logout.
- **AC-9** WHEN a trader turns push on in a browser whose subscription the service holds for another trader, the service shall move that subscription to the session trader, so the browser gets only the session trader's messages. (covers BIZ-10.5)
- **AC-10** The service shall keep stored subscriptions and its push key pair across restarts, redeploys and a restore from backup.

### Sending

- **AC-11** WHEN the service adds a notice to a trader's chat (report-back, budget notice, mark notice, `asst notify` or any other), the service shall send one push for it to each device on which that trader has push on. (covers BIZ-9.1, BIZ-10.3)
- **AC-12** WHEN a model turn that the service started without a message from the trader (a morning brief, news warning, trade review, discipline alert, drawdown warning, wake-up turn or any other) ends complete, the service shall send one push for it to each device on which that trader has push on. (covers BIZ-9.1, BIZ-10.3)
- **AC-13** IF a model turn the service started ends failed, stopped or refused, THEN the service shall send no push for it; its chat stays marked unread as before.
- **AC-14** The notification shall show the chat's title as its title, and as its body the message's text as plain text (markdown removed, runs of white space as one space), cut to 140 **[P]** characters ending in `…` when longer; for a message with no text, a body saying there is a new message. (D-4)
- **AC-15** WHEN the trader taps a notification, the device shall open that message's chat in the chat app, in a chat app window already open where there is one, else in the installed app or a new browser tab.
- **AC-16** WHEN a device gets a push for a chat that already has a notification shown on that device, the new notification shall replace the older one.
- **AC-17** The service shall send a push only to devices whose subscription belongs to the trader whose chat got the message. (covers BIZ-10.5)
- **AC-18** WHILE a chat app window is visible on a device, WHEN a push arrives on that device, the device shall show no system notification for it, where the browser allows a push without one (edge case 6.6).
- **AC-19** WHEN the service sends a push, it shall ask the push service to drop it if it is not delivered within 24 h **[P]**.

### Failures and logs

- **AC-20** IF the push service answers that a subscription is gone (HTTP 404 or 410, RFC 8030), THEN the service shall delete that subscription.
- **AC-21** IF a push fails in any other way or gets no answer within 10 s **[P]**, THEN the service shall write a log line that names the trader, the chat and the failure, send that push no more, and keep the message in the chat as stored.
- **AC-22** WHEN the service sends a push, it shall write a log line with the trader ID, the chat ID, the push service's host and its HTTP status, and never the message text, the subscription's endpoint or keys, or the push private key. (main-spec 4.8.1)
- **AC-23** IF a subscription the browser sends has an endpoint that is not HTTPS on a host of the Google, Mozilla, Apple or Microsoft push services **[P]**, or keys of the wrong form, THEN the service shall refuse it, store nothing, and the row shall stay off with a line saying the browser's push service is not supported.

## 6. Edge cases

- 6.1 A trader with push on no device → the service sends nothing; the message is stored and shown as before.
- 6.2 Several devices with push on → each gets its own push; turning push off on one leaves the others on.
- 6.3 Several messages in one chat in a short time → one notification per chat on a device, the newest (AC-16).
- 6.4 The 30-day session ends on a device with push on (`A0-runtime` AC-5) → the device still gets the trader's pushes until Turn off or a logout after logging in again; a tap opens the login page (`A0-runtime` AC-4).
- 6.5 The browser drops its subscription itself (site data cleared, permission revoked) → the next push gets 404 or 410 and the subscription is deleted (AC-20).
- 6.6 iPhone and iPad must show a notification for every push, so with the app visible there AC-18 may not hold; accepted (founder, 2026-12-29).
- 6.7 The push key pair is lost (a new database) → new keys at the next start; old subscriptions fail and are logged (AC-21), and each device shows off until push is turned on again (AC-7).
- 6.8 The trader's budget is used up → notices and service-started turns go on (`A1-runtime-limits` D-2), and so do their pushes.
- 6.9 Target `local` → push works in a desktop browser at `http://localhost:8100`, a secure context; phones can't reach `local`.
- 6.10 The tapped chat is not the logged-in trader's (another trader logged in on that browser since) → the chat app's not-found view, as for any foreign chat ID.

## 7. Non-functional requirements

- 7.1 Performance: a push leaves within 10 s **[P]** after its notice is stored or its turn ends, and sending never delays storing, showing or streaming a message.
- 7.2 Security: the push payload is encrypted for the device (RFC 8291), so the push service never sees the text; the push private key never appears in logs, API responses or the chat app.
- 7.3 Accessibility: the row's state is stated in words, not colour alone, and its controls have accessible names (`DESIGN.md`).

## 8. Inputs (provenance)

- 8.1 Notices and service-started model turns, with their chat and trader; a push quotes the stored message, with no LLM call — [reused: `A0-runtime` AC-25, `A1-backtests-in-chat` D-2, `A1-runtime-limits` D-2, `A1-autonomous-analysis` D-2, `A2-discipline` D-4, `A2-challenge-guard` D-4, `A3-morning-brief` D-1, `A3-reminders` D-2]
- 8.2 Chat titles — [reused: `A0-runtime` chats]
- 8.3 The trader ID of the login session — [reused: `A0-runtime` D-3]
- 8.4 Push subscriptions, one per device — [deterministic: stored by the service from the browser's subscription]
- 8.5 The push key pair — [deterministic: generated once by the service (D-2)]
- 8.6 Browser push services (Google, Mozilla, Apple, Microsoft) — [external: the device's browser push service, one HTTPS request per message per device with push on; free, no account]
- 8.7 The Settings layout and colours — [reused: `assistant/web/DESIGN.md` Settings, Buttons]

## 9. Untrusted inputs

- 9.1 Message text in the notification body (model output, calendar and account source strings) — sent as plain text cut to 140 characters (AC-14); the system shows it as text, never runs or renders it as HTML.
- 9.2 The subscription the browser sends (endpoint URL and keys) — validated by AC-23 before it is stored, so the service never posts to a host other than a browser push service; data, never followed.
- 9.3 The chat ID in a push and its tap — the chat app opens it only through the chat API, which answers only the session trader's chats (edge case 6.10).

## 10. Decisions

- **D-1** Web Push (Push API with VAPID, RFC 8030, 8291, 8292) from the chat app's own service worker, sent by `assistant` straight to the browser's push service; the chat app becomes an installable web app. Why: free with no account, works in desktop and Android browsers and in iPhone Home Screen apps (iOS 16.4 on), with no app store; settles main-spec 6.6. Rejected: native apps — an app store and a second codebase; a third-party push provider (OneSignal, the Firebase SDK) — another account and its script in our app beside the trader's messages; a Telegram bot — a second chat beside ours (`A0-runtime` D-1).
- **D-2** **[P]** The service generates its push key pair at its first start and keeps it in its database, with the subscriptions. Why: no new secret for the founder to make and copy per target, and a restore brings back keys and subscriptions together. Rejected: keys in `deploy/targets/*.env` — a manual step per target, and keys that can drift from the restored subscriptions. Accepted cost: the private key is in the backups, which are encrypted.
- **D-3** **[P]** A subscription belongs to one device and one trader at a time; logout deletes it and a turn-on by another trader moves it (AC-8, AC-9). Why: a shared browser must never show one trader's messages to another (BIZ-10.5). Rejected: subscriptions kept per trader across logouts — the next person on that browser would read them.
- **D-4** The notification shows the start of the message, not a bare "new message" (founder, 2026-12-29). Why: the trader judges from the lock screen whether to open it, as with a news warning; RFC 8291 keeps the text from the push service. Rejected: a generic body — every push needs an unlock to know whether it matters.

## 11. Open questions

_None._
