# B6: Open access: a switch for the public proxy's read-only mode, and config removal

- Status: draft
- Stage: `B6.8`, `B6.9` — Done when: "each item is deployed and running on the server."
- Supersedes: `B2-run-viewer` D-2, in part (D-1)

## 1. Problem and motivation

- 1.1 The founder (the only user, acting as admin) opens the server's web UI at `https://<PUBLIC_HOST>/` and finds no Launch, Rerun, Save as config… or Delete…. The public proxy passes only `GET` and `HEAD` for an allowlist of read paths and answers `/api/v1/access` 404, so the UI hides every write (`B2-run-viewer` D-2, `B2-run-panels` D-5, `B4-launcher` D-5). Writes, MCP, jobs and events work only through an SSH tunnel to `127.0.0.1:8000` (ARCH-6.10), which the founder must open on each machine first (found 2026-12-14).
- 1.2 The founder wants the public address to work as `local` does for now, with no restriction, and to keep the read-only mode so it can be turned back on, for example before traders get links or before B3 adds live controls (founder, 2026-12-14). The founder was told that with no login (ARCH-5.2) anyone with the address can then start jobs, delete runs, save and delete configs, read the demo account's login and balance and use MCP, and chose this over a password on writes.
- 1.3 A config saved with Save as config… can't be removed: the API and UI have no delete, the server has no repo checkout, and the `saved-strategies` volume is reached only through the API (`B4-launcher` D-1). Test and mistaken saves pile up in Launch (`backtester/main-spec` 8.6.9, founder, 2026-12-14).

## 2. Goals

- 2.1 One target-file setting chooses, per target, between the public address answering everything the API answers (`open`) and today's read-only allowlist (`read-only`); a missing setting means `read-only`.
- 2.2 With `open`, the admin uses Launch, Rerun, Save as config…, Delete…, job pages and MCP at `https://<PUBLIC_HOST>/` with no tunnel.
- 2.3 The admin deletes a config saved from the UI from Launch; its runs stay.

## 3. Non-goals

- 3.1 Login, roles, a password on writes or per-user limits — the founder chose open writes over a password (1.2); login comes with B5.7 (ARCH-5.2).
- 3.2 Live and signal controls behind the switch — B3 has none yet; the B3 spec that adds them decides whether `open` exposes them (6.6).
- 3.3 Deleting repo configs (`backtester/strategies/`) — they come from git into the image and would come back on the next deploy; they change through git (D-2).
- 3.4 Deleting configs through MCP or the v1 contract — the assistant never removes files on the server (`B4-launcher` D-5, D-2).
- 3.5 A trash or undo for deleted configs — any of its runs can be saved again with Save as config… (D-2).
- 3.6 Changing the switch at runtime from the UI or the API — anyone on the open address could turn the restriction off; it changes only with a deploy (D-1).

## 4. User stories

- 4.1 As the admin, on any machine, I open `https://<PUBLIC_HOST>/launch`, run a backtest and see its result, with no SSH tunnel.
- 4.2 As the admin, I set `PUBLIC_ACCESS=read-only` and deploy, and the public address is read-only again, as it was before this spec.
- 4.3 As the admin, I delete a test config from Launch; its runs still open from their links.

## 5. Acceptance criteria

### Public access switch (D-1)

- **AC-1** WHERE the target file sets `PUBLIC_HOST` and `PUBLIC_ACCESS=open`, the proxy shall pass every request to `api`, whatever its method and path, and return `api`'s answer, so that `https://<PUBLIC_HOST>/<path>` answers as `http://127.0.0.1:8000/<path>` does on the server. (covers `B6.8`, `ARCH-6.10`, `BTS-1.30`)
- **AC-2** WHERE `PUBLIC_ACCESS=open`, the web UI opened at `https://<PUBLIC_HOST>/` shall show Launch in the top nav and Rerun, Save as config… and Delete… in the run viewer, as it does through the SSH tunnel. (covers `B6.8`, `BTS-1.23`, `BTS-1.30`, `B4.16`, `B4.17`, `B2.14`)
- **AC-3** WHERE `PUBLIC_ACCESS=open`, an MCP client connected to `https://<PUBLIC_HOST>/mcp` shall list and call the tools as at `http://127.0.0.1:8000/mcp`, with the same `X-Requester` handling. (covers `B6.8`, `B4.5`)
- **AC-4** WHERE the target file sets `PUBLIC_HOST` and `PUBLIC_ACCESS` is `read-only`, empty or absent, the proxy shall answer as `B2-run-viewer` AC-46, AC-47 and AC-57 and `B2-run-panels` AC-42 and AC-47 say. (covers `B6.8`, `ARCH-6.10`, `B2.1`, `B2.14`)
- **AC-5** IF `PUBLIC_ACCESS` holds a value other than `open`, `read-only` or empty, THEN `./deploy.sh <target>` shall exit non-zero with a message that names `PUBLIC_ACCESS` and its allowed values, before any image or container changes. (covers `B6.8`, `ARCH-6.10`)
- **AC-6** WHERE the target file sets `PUBLIC_HOST`, `./deploy.sh <target>` and `./status.sh <target>` shall each print a line `public: open` or `public: read-only` with the mode the proxy serves. (covers `B6.8`, `ARCH-6.10`)
- **AC-7** WHEN `PUBLIC_ACCESS` changes in the target file and `./deploy.sh <target>` exits 0, the proxy shall answer in the new mode. (covers `B6.8`, `ARCH-6.10`)
- **AC-8** The files `deploy/targets/local.env.example` and `deploy/targets/server.env.example` shall each hold an empty `PUBLIC_ACCESS=` line with a comment saying that `open` passes every request and `read-only` (or empty) keeps the read-only allowlist. (covers `B6.8`, `ARCH-6.10`)

### Config removal (D-2, D-3)

- **AC-9** WHEN `DELETE /api/v1/strategies/{type}/{name}` names a config saved from the UI, the API shall remove it for good and answer 204; after that `GET /api/v1/strategies/{type}/{name}` shall answer 404 and `GET /api/v1/strategies` shall list `{name}` only if it has runs. (covers `B6.9`, `B4.17`, `BTS-1.40`)
- **AC-10** IF `DELETE /api/v1/strategies/{type}/{name}` names a config that comes with the image, THEN the API shall answer 409 with a `detail` that names the config and says it is a repo config, and change nothing. (covers `B6.9`, `B4.17`)
- **AC-11** IF `DELETE /api/v1/strategies/{type}/{name}` names no config, or a type or name not in their formats, THEN the API shall answer 404 with a `detail` that names `{type}/{name}`, and change nothing. (covers `B6.9`, `B4.17`)
- **AC-12** WHEN a saved config is deleted, its runs shall stay: `GET /api/v1/runs` lists them under its name, their links open, and `GET /api/v1/strategies` lists the name with its run count and `config` null. (covers `B6.9`, `B4.17`, `BTS-1.40`)
- **AC-13** The API shall give each strategy of `GET /api/v1/strategies` a field `saved`: true for a config saved from the UI, false for a config that comes with the image, null for a name with runs and no config. (covers `B6.9`, `B4.17`)
- **AC-14** WHILE Launch shows the form of a config with `saved` true and `GET /api/v1/access` answers `{"writes": true}`, the form header shall show an outline `Delete…` button; for any other config, a type's defaults, a rerun or a job, or where writes are not allowed, it shall show none. (covers `B6.9`, `B4.17`, `BTS-1.23`)
- **AC-15** WHEN the admin presses `Delete…`, Launch shall open a dialog titled with the config `<type>/<name>`, showing its file `strategies/<type>/<name>.json` and saying that its runs stay, with Cancel and a `Delete config` button. (covers `B6.9`, `B4.17`)
- **AC-16** WHEN the admin confirms and the API answers 204, Launch shall close the dialog and show the entry of the type's defaults, with the tree read again and the deleted config gone from it. (covers `B6.9`, `B4.17`)
- **AC-17** IF the delete request fails, THEN the dialog shall stay open and show the reason and the HTTP status, with the config unchanged. (covers `B6.9`, `B4.17`)
- **AC-18** WHEN a config is saved under the name of a deleted config of the same type, the API shall save it as any free name, and `GET /api/v1/strategies` shall count that name's runs, the earlier ones included, toward its tier (D-3). (covers `B6.9`, `B4.17`, `BTS-1.40`)
- **AC-19** WHEN the config of a `queued` or `running` job is deleted, the job shall run to its end with the config it stored, and its run shall carry the job's strategy name. (covers `B6.9`, `B4.17`)
- **AC-20** The MCP server shall expose no tool that deletes a config, and the v1 contract file shall not list `DELETE /api/v1/strategies/{type}/{name}`. (covers `B6.9`, `B4.5`, `B4.17`)
- **AC-21** The Launch page shall show the `Delete…` button and its dialog in English and Russian by the language switch. (covers `B6.9`, `B2.12`)

### On the server

- **AC-22** WHEN `./deploy.sh server` has exited 0 with `PUBLIC_ACCESS=read-only`, from a machine with no tunnel a `POST https://<PUBLIC_HOST>/api/v1/jobs` shall answer 405 and the UI shall show no Launch; and WHEN it has then exited 0 with `PUBLIC_ACCESS=open`, the admin shall start a backtest from `https://<PUBLIC_HOST>/launch`, see its run in the viewer, and call `list_datasets` through `https://<PUBLIC_HOST>/mcp`. (covers `B6.8`, `ARCH-6.10`, `B4.5`, `B4.16`, `ARCH-2.5`)
- **AC-23** WHEN `./deploy.sh server` has exited 0, the admin shall delete the saved config `sample_ma_cross/eurusd_h1_fast15` from Launch; after a second `./deploy.sh server` it shall not be in Launch, and run `01M9RRD13BZ2B45TKYK710QC9A` shall still open under `eurusd_h1_fast15`. (covers `B6.9`, `B4.17`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 `PUBLIC_HOST` empty → no proxy runs and `PUBLIC_ACCESS` changes nothing; `./deploy.sh` and `./status.sh` print no `public:` line.
- 6.2 Either mode → the proxy keeps the Let's Encrypt certificate and redirects HTTP to HTTPS (`B2-run-viewer` AC-45); run links keep their `WEB_BASE_URL` base.
- 6.3 `open` → the API's own checks still apply (422, 404, 409 answers, MCP argument checks); the proxy adds none and removes none.
- 6.4 `open` → `/api/v1/mt5/*`, `/api/v1/health`, `/api/v1/events`, `/docs` and `/openapi.json` are public; accepted by the founder (1.2).
- 6.5 `read-only` after `open` → no data changes; only the proxy's answers change back.
- 6.6 B3 adds live start and stop → they are public under `open` unless the B3 spec decides otherwise (3.2); `agents` MCP still never reaches them (ARCH-5.2).
- 6.7 Two deletes of the same config at once → one answers 204, the other 404.
- 6.8 Delete while a Save as config… of the same name runs → one wins; the config is either saved or absent, never half-written.
- 6.9 A Launch tab still showing a deleted config → Run starts the job from the form's values as an edit of a base that no longer exists; Run details then shows the base as no longer existing (`run-origin-2026-12-13` AC-10).
- 6.10 A rerun of a run whose config was deleted → works from the run's own config (`run-origin-2026-12-13` AC-3).
- 6.11 Backups → a deleted config stays in earlier restic snapshots until they rotate.
- 6.12 Type and name with `..`, `/` or characters outside their formats → 404 (AC-11), no path built from them.

## 7. Non-functional requirements

- 7.1 Security: `open` gives anyone who reaches `https://<PUBLIC_HOST>` every action of the admin, MCP included (1.2, D-1). `read-only` is the default, and the mode is printed on every deploy and status (AC-6), so an open server is never silent.
- 7.2 Observability: each proxied request keeps its JSON access log line in both modes; each config delete appears in the `api` request log with its path and status.

## 8. Inputs (provenance)

- 8.1 `PUBLIC_ACCESS`, `PUBLIC_HOST` in `deploy/targets/<target>.env` — [deterministic: target file]
- 8.2 The proxy service and its Caddyfile — [reused: `B2-run-viewer` D-2]
- 8.3 `GET /api/v1/access` and the UI's write gating — [reused: `B2-run-panels` D-5, `B4-launcher` D-5]
- 8.4 MCP server at `/mcp` — [reused: `B4-mcp`]
- 8.5 Saved configs in the `saved-strategies` volume and the image's `strategies/` — [reused: `B4-launcher` D-1]
- 8.6 Runs per strategy name and tiers — [deterministic: SQLite run index]
- 8.7 Launch page and the run `Delete…` dialog pattern — [reused: `B4-launcher`, `B2-run-panels` AC-44–AC-46, `backtester/web/DESIGN.md`]

## 9. Untrusted inputs

- 9.1 Every request on the public address under `open` — from anyone on the internet; the API validates it as it validates requests through the tunnel; data, never instructions.
- 9.2 `{type}` and `{name}` of the delete path — checked against their formats and the stored configs before any file use; shown escaped in `detail`.

## 10. Decisions

- **D-1** A target-file setting `PUBLIC_ACCESS` picks the proxy's mode: `open` passes every request to `api` unchanged, so the public address answers as the API does locally; `read-only`, empty or absent keeps `B2-run-viewer` D-2's allowlist unchanged. The proxy reads it at deploy; nothing changes it at runtime. `server` is set to `open` by the founder (founder, 2026-12-14). This replaces in part `B2-run-viewer` D-2 and changes ARCH-6.10: `implement` updates ARCH-6.10 to say that the allowlist applies where `PUBLIC_ACCESS` is `read-only`, and that `open` makes every endpoint public. Why: the founder wants Launch and the other writes from any machine without a tunnel for now, and the read-only mode back later without rebuilding it. Rejected: a password on writes — the founder chose open; removing the allowlist — turning it back on would need it built again; a switch in the UI or API — anyone on the open address could flip it; a default of `open` — a target file that lacks the line would open silently.
- **D-2** **[P]** `DELETE /api/v1/strategies/{type}/{name}` removes a config saved from the UI for good, with no trash; repo configs are refused. It is outside the v1 contract and MCP gets no tool, as Save as config… (`B4-launcher` D-5). Runs keep their name and their own config. Why: saved configs live only in the volume (`B4-launcher` D-1), so the API is the only way to remove them; a repo config comes back with the next image; a run already holds the config it ran with, and Save as config… makes it a config again. Rejected: deleting repo configs — reappears on the next deploy; renaming or deleting runs with their config — loses results the founder may still compare; a trash — a second store for what the runs already keep.
- **D-3** **[P]** A deleted config's name is free to save again, and the new config counts every run under that name toward its tier. Why: tiers count runs by strategy name (BTS-1.20), and a name is the founder's to reuse. Rejected: refusing names that still have runs — a good name would be blocked for as long as its runs exist; moving old runs to another name on delete — changes the names run-origin shows as "Saved as".

## 11. Open questions

_None._
