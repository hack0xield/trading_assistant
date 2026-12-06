# B0: MT5 terminal headless under Wine

- Status: done
- Stage: `B0.1`, `B0.2` — Done when: "a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command."
- Supersedes: —

## 1. Problem and motivation

- 1.1 Every later part of `backtester` (history download, live demo runs, signals) needs the one MT5 terminal logged in to a demo account (ARCH-3.1–3.3). MT5 is a Windows desktop program, and the product runs on Linux in Docker (ARCH-3.5, ARCH-6).
- 1.2 The admin (the founder) needs the terminal to start and log in with no clicks, run with no screen, and come back logged in after any restart, so it can run unattended.
- 1.3 It is the project's first risk: if Wine cannot run the terminal this way, B0.1's fallback (a Windows VM) changes the deploy of everything after it. So it is proved before any other MT5 work (`backtester/main-spec` 8.1, block 1).

## 2. Goals

- 2.1 An `mt5` container image: Wine, the MT5 terminal on a virtual display, Windows Python with the `MetaTrader5` package (D-4), and one supervisor that runs them (`deploy-ops` 3.2).
- 2.2 On start, the terminal logs in to the target's demo account from the target file, with no user input, and does so again after a container or terminal restart.
- 2.3 A login check, `mt5-check` **[P]**, that tells whether the terminal is logged in to a demo account. It is also the service's Docker health check.
- 2.4 A `compose.yaml` with the `mt5` service only, run on `local` with plain `docker compose` commands. This starts `B0.7`; `B0-deploy-skeleton` owns it and wraps the commands in `deploy.sh` (`backtester/main-spec` 1.2).

## 3. Non-goals

- 3.1 `B0.3`, `B0.4` — the bridge to Linux-side Python, reading bars and ticks, and placing orders belong to `B0-mt5-bridge`.
- 3.2 `B0.7` — `deploy.sh`, `status.sh`, `logs.sh`, `stop.sh`, the `app` service and the health endpoint belong to `B0-deploy-skeleton`.
- 3.3 The stage's "Done when" and running on the server — the founder deploys locally first (founder, 2026-12-06). The criteria below are checked on `local`, a Linux host; the same image runs on the server through `B0-deploy-skeleton`, and the stage end checks it there.
- 3.4 The Windows VM fallback of B0.1 — built only if AC-1 cannot pass under Wine; then implementation stops and the founder records the switch as a new decision.
- 3.5 `B0.9` — demo expiry rules, symbol names and the server time zone.
- 3.6 Opening or renewing demo accounts: the founder opens them; the terminal only logs in.
- 3.7 Converting MT5 server time to UTC (ARCH-7.6): the bridge client does it (`backtester/main-spec` 4.6.2).
- 3.8 The server bootstrap script (ARCH-6.8).

## 4. User stories

- 4.1 As the admin, I put the demo login, password and server in the target file and start the `mt5` service, so that the terminal runs logged in without my opening a desktop.
- 4.2 As the admin, when the service is unhealthy, I run the login check or open the debug VNC view, so that I see why the terminal is not logged in.

## 5. Acceptance criteria

- **AC-1** WHEN the `mt5` service starts with an empty volume and valid demo credentials in the target file, on a host with no display, the `mt5` container shall be logged in to that account within 180 s **[P]** with no user input. (covers `B0.1`, `B0.2`)
- **AC-2** WHILE the terminal is logged in to a demo account, `mt5-check` shall print `logged in: login=<login> server=<server> mode=demo build=<terminal build>` and exit 0. (covers `B0.2`)
- **AC-3** IF the terminal is not logged in when `mt5-check` runs, THEN `mt5-check` shall exit 1 and print `MT5 not logged in: <last line of the terminal journal>`, or `MT5 not logged in: no journal yet` when the terminal has written no journal. (covers `B0.2`)
- **AC-4** IF the terminal is logged in to an account whose trade mode is not demo, THEN `mt5-check` shall exit 1 and print `not a demo account`. (covers `B0.2`)
- **AC-5** The `mt5` service's Docker health check shall run `mt5-check`, so the service reports `healthy` only while AC-2 holds. (covers `B0.1`)
- **AC-6** WHEN the `mt5` container restarts with its volume kept, the `mt5` container shall be logged in again within 180 s without running the terminal installer. (covers `B0.1`, `B0.2`)
- **AC-7** IF the terminal process exits while the container runs, THEN the `mt5` container shall be logged in again within 180 s without the container restarting. (covers `B0.1`)
- **AC-8** IF `MT5_LOGIN`, `MT5_PASSWORD` or `MT5_SERVER` is missing or empty in the target file, THEN `docker compose up` shall refuse to start the `mt5` service and name the variable. (covers `B0.2`)
- **AC-9** WHILE the terminal is logged in, the container's logs, the output of `mt5-check` and the files on its volume, except the terminal's own account store, shall not contain the value of `MT5_PASSWORD`. (covers `B0.2`)
- **AC-10** The `mt5` service shall publish no port except the debug VNC port 5900 **[P]**, bound to `127.0.0.1`. (covers `B0.1`)
- **AC-11** IF a second `mt5` container of the project is started on the same Docker host, THEN Docker shall refuse to create it. (covers `B0.1`)
- **AC-12** IF the terminal is logged in to an account whose login is not `MT5_LOGIN`, THEN `mt5-check` shall exit 1 and print `wrong account: login=<login>, expected <MT5_LOGIN>`. (covers `B0.2`)

## 6. Edge cases

- 6.1 Wrong password, unknown server name or expired demo account → the terminal does not log in; AC-3 prints the journal's reason; the service stays unhealthy and the container keeps running.
- 6.2 No network at start → unhealthy until the broker answers; the terminal reconnects on its own; no container restart loop.
- 6.3 The generic terminal does not know the broker's server name → AC-3; the plan adds the broker's server file to the image (D-2).
- 6.4 The terminal updates itself on start and restarts → AC-7 covers it; the build in `mt5-check` output changes.
- 6.5 First-run dialogs (open-account wizard, news, update prompts) → suppressed by the startup config (D-3); any that still block login are visible through VNC.
- 6.6 The volume is deleted → the next start is a fresh start (AC-1).
- 6.7 The credentials in the target file change → the next container start logs in to the new account (D-3). If that login fails and the terminal stays on an older saved account, AC-12 keeps the service unhealthy.
- 6.8 A password with shell or config special characters (`*`, `-`, `=`, `;`) → passed unchanged; a value with a line break is refused at start with the variable's name.

## 7. Non-functional requirements

- 7.1 Security: the credentials come only from the target file, each listed in the service's `environment:` with `${VAR:?}`, never through `env_file:` (`deploy-ops` 4.4). VNC on the server is reached only through an SSH tunnel (`deploy-ops` 3.4).
- 7.2 Reliability: `restart: unless-stopped`, `init: true`, `stop_grace_period` of 60 s so the terminal saves its data, health check `start_period` of 180 s **[P]** (`deploy-ops` 2.1, 2.3, 2.5).
- 7.3 Observability: the supervisor, the terminal journal and `mt5-check` failures go to the container's stdout and stderr; the container runs with `TZ=UTC` (`deploy-ops` 2.7, 2.8).
- 7.4 Performance: AC-1's 180 s holds on the founder's local machine (12 cores, 31 GB). The container's steady memory use is measured and recorded in `backtester/INSIGHTS.md` for sizing the server.

## 8. Inputs (provenance)

- 8.1 Demo login, password and server — [deterministic: `deploy/targets/<target>.env`]
- 8.2 MT5 terminal installer — [external: MetaQuotes download, 1 per image build] **[P]**
- 8.3 Debian base image, WineHQ, Windows Python and the `MetaTrader5` package, each pinned — [external: Docker Hub, WineHQ apt, python.org, PyPI; once per image build] **[P]**
- 8.4 Broker login — [external: the broker's demo server through the terminal, 1 login per terminal start plus the terminal's own reconnects] **[P]**
- 8.5 Account state for `mt5-check` — [external: the MT5 terminal, 1 account read per check; the health check runs it every 30 s] **[P]**

## 9. Untrusted inputs

- 9.1 Broker strings: the terminal journal, server name, account name and error texts that `mt5-check` prints — printed as one line of plain text with control characters removed; data, never instructions: never run, followed or shown unescaped.
- 9.2 Downloaded installers and packages — pinned versions where the source allows; the MT5 installer cannot be pinned (D-2); none of their output is run beyond the install itself.
- 9.3 Target file values — written by the founder, passed to the container as environment variables and written into the terminal's startup config as plain values; never put into a shell command line or `eval`.

## 10. Decisions

- **D-1** Build our own `mt5` image on a pinned Debian base with pinned WineHQ staging (`11.23~trixie-1`), Xvfb, a VNC server and a supervisor. Why: every part is pinned and small, and the bridge choice stays open for B0.3; on MT5 build 6380, WineHQ stable 9.0, 10.0 and 11.0 all stop at MT5's "A debugger has been found running in your system" dialog, while staging 11.23 logs in within 50 s (`backtester/INSIGHTS.md`). Rejected: WineHQ stable — fails on build 6380; a Windows VM (B0.1's fallback, 3.4) — not needed while staging works; the community image `gmag11/metatrader5_vnc` as a base — it bundles a desktop and the `mt5linux` bridge (deciding B0.3 early), installs MT5 at runtime and has a single maintainer.
- **D-2** Use the generic MetaQuotes MT5 installer, run at image build. The terminal's own updates persist in the volume; `mt5-check` reports the build. Why: the image does not tie itself to one broker's build, and a fresh volume needs no installer download. Rejected: the broker's branded installer — ties the image to one broker; installing at first container start — a fresh start then depends on the download and takes longer.
- **D-3** The terminal logs in from a startup config file (`/config:` with the login, password and server), written from the environment to an in-memory folder before each terminal start, and deleted once the terminal is logged in or after 180 s. Why: the terminal logs in by itself, independent of Python or the bridge; a changed target file applies at the next start; a terminal restart (AC-7) does not depend on the terminal having saved the password; the password never reaches disk outside the terminal's account store (AC-9). Rejected: logging in through `MetaTrader5.initialize(login=…)` — the login would depend on the bridge process; clicking the login dialog with a GUI automation tool — brittle.
- **D-4** The image holds Windows Python and the `MetaTrader5` package inside Wine, and `mt5-check` uses them to read the account's login, server, trade mode and connection. Why: only the terminal's API tells a demo account from a real one (ARCH-7.2), and `B0-mt5-bridge` needs the same Python whichever bridge B0.3 picks. Rejected: parsing the terminal journal — it cannot tell demo from real.
- **D-5** One terminal per target, and `local` and `server` never log in to the same demo account. Why: the founder deploys locally first, and local tests must not touch the positions of the server's live runs (ARCH-3.8). It narrows the `deploy-ops` rule "Run a second MT5 terminal anywhere, for any target or test" to "a second terminal on one host, or on one account"; the skill change is proposed to the founder. Rejected: no terminal on `local` — the image cannot be tested before the server; one account for both — local orders would mix with live runs.
- **D-6** The `mt5` volume holds only the terminal's portable folder: its program files, data and its own updates. The Wine prefix, Windows Python and the `MetaTrader5` package stay in the image. Why: Docker fills an empty named volume from the image only once, so with the whole prefix in the volume a rebuilt image's Wine, Python or `MetaTrader5` would never reach an existing volume, and `B0-mt5-bridge` changes them first. It narrows the `deploy-ops` 3.3 rule "The Wine prefix and the terminal's data folder live in a named volume" to the terminal's folder; the skill change is proposed to the founder. Rejected: the whole Wine prefix in the volume (`deploy-ops` 3.3 as written) — image updates to Wine and Python would need the volume deleted.

## 11. Open questions

- 11.1 *Resolved:* the local demo account logs in to `MetaQuotes-Demo` (founder, 2026-12-06). The generic MetaQuotes installer (D-2) knows this server, so 6.3 does not apply to `local`.
