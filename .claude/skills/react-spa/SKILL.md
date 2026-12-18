---
name: react-spa
description: Rules for the backtester web UI in backtester/web/ — a React + TypeScript single-page app on Vite, served by FastAPI. Covers the stack, folders, the API client generated from FastAPI's OpenAPI schema, server state, the Lightweight Charts wrapper, live updates over SSE, tests, checks, serving and deploy. Use when adding or changing code in backtester/web/, the FastAPI code that serves it, an endpoint the UI calls, the chart, live views, UI tests or the UI's Docker build. Overrides generic Next.js, server-rendering or global-store advice.
---

# React SPA (`backtester/web/`)

The web UI is a client of the `backtester` REST API and nothing else (ARCH-2.7, ARCH-4.7). How it looks: the `ui-design` skill.

## Stack

React + TypeScript (strict) on Vite · TanStack Query · React Router · shadcn/ui + Tailwind v4 (`shadcn` skill) · Lightweight Charts v5 (`lightweight-charts` skill) · `openapi-typescript` + `openapi-fetch` · Vitest + Testing Library · Playwright · Biome · npm with a committed `package-lock.json`. Versions are pinned in `package.json`. A new runtime dependency needs a spec item or the founder's OK.

## Folders (`backtester/web/src/`)

| Folder | Holds | May import |
|---|---|---|
| `api/` | Generated schema, the typed client, TanStack Query hooks, the SSE subscription | `lib` |
| `chart/` | The Lightweight Charts wrapper, one renderer per chart element kind, plugins | `api` types, `lib` |
| `components/ui/` | shadcn components, added with its CLI | `lib` |
| `features/<area>/` | Screens and their parts: `run-viewer`, `data-view`, `launcher` | everything above |
| `lib/` | Formatting, time, `cn()` | nothing in `src/` |

Routes live in `src/routes.tsx`. Features never import each other; a part two features need moves down to `chart/`, `components/` or `lib/`. `DESIGN.md` sits in `backtester/web/` (`ui-design`).

## Rules

1. Every UI action is one REST call, so the assistant can do the same through MCP (ARCH-4.7). No UI-only backdoors, no direct file or database reads.
2. The UI shows numbers, it never computes them. Metrics, indicator values and chart elements come from the run's results (B1.26, B1.35). Formatting and unit conversion for display are fine; a new metric is an API change.
3. API types come only from the generated schema (`api/schema.ts`). Never hand-write a copy of a response shape. When the API changes, regenerate; the check fails on a stale schema. FastAPI renames two response models that share a class name in different routers to `backtester__entrypoints__<module>__<Name>`, silently renaming existing types in `schema.ts`: give each model a unique name, and `grep '__' web/openapi.json` after regenerating.
4. Server state lives in TanStack Query. Component state stays local; shareable state goes in the URL. A run opens at its own path with the run ID in it (ARCH-5.4). No global store library. The `QueryClient` in `main.tsx` keeps TanStack's defaults (`staleTime` 0, refetch on window focus), so a page that must keep what it read sets `staleTime: Infinity` on its hooks; Retry's `refetch()` still works. That holds only for files that no longer change: a running run's files grow, and `staleTime: Infinity` also skips the fetch on mount, so a page that must only not reload on focus keeps `staleTime` 0 with `refetchOnWindowFocus` and `refetchOnReconnect` false (`HELD_PAGE` in `api/queries.ts`), and a running run's queries reload at each stream connection's first message (B3-live-view R1.1, R3.1).
5. Chart elements render from what the strategy type declares (B1.34): one renderer per element kind (indicator, level, zone, marker, pending order), with no per-strategy-type code in the UI.
6. The chart is imperative. Create it once in an effect that holds it in a ref, call `chart.remove()` in the cleanup (StrictMode mounts twice in dev), push data with `setData`/`update`, and never rebuild it on a React render. Bar arrays don't go into React state. Before changing `chart/` or the run viewer's chart code, read [CHART.md](CHART.md): the library's quirks and the wrapper's contracts.
7. Live runs (B3.9): one `EventSource` per open live run, closed on unmount. A bar or element event makes the chart reload its visible range from the chart endpoint, not `series.update()`: the server builds higher-timeframe bars and element `before`/`after` values, which the UI must not compute (rule 2; founder, B3-live-view). `EventSource` never passes SSE comment lines (`: ping`) to page code and `onerror` misses a connection that drops without a reset, so a dead connection is found from silence with a named `event: ping` (`api/live.ts` `SILENCE_MS`). Other events invalidate the matching queries (tables, stats). Disconnected and reconnecting are visible states. After a reconnect, refetch before appending again.
8. Lightweight Charts takes UTC seconds unchanged; local time shows only through `tickMarkFormatter` and `localization.timeFormatter` with `Intl`. Never shift bar times by the local offset, as the docs suggest: at a DST fall-back two bars get the same time and `setData` refuses them. One helper in `lib/time.ts` converts; which time zone the UI shows is a spec decision.
9. Long runs (B2.4): every chart change is tried on a 5-year M1 run. Whether bars load whole or by visible range is decided in the B2 spec; don't change it in passing.
10. Run viewer screens work from 360 px wide; the control panel and data view are desktop-first (BTS-1.43).
11. One action, one paint (`backtester/main-spec.md` 2.10). An action changes the screen once: never paint an intermediate state, such as bars of another range or timeframe under the target view, or a placeholder of another size than what it replaces. A view that needs a load waits for the answer to its own request and lands once; one rule decides each thing shown, whatever path led there. Hold answers from immutable run files (`staleTime: Infinity`) so going back shows them with no request; a loading table keeps its bars, count and height with placeholder rows of its row height.

## Testing

- Pure mapping (run result → series data, markers, legend entries), formatting and time: Vitest unit tests with fixtures typed by the generated schema.
- Components with behaviour (legend toggles, table row → chart jump, forms): Testing Library, with fetch stubbed at the API client. No mocking of the project's own modules.
- The chart canvas isn't unit-tested. Playwright runs the built app, served by FastAPI with fixture runs, at desktop (1440×900) and phone (390×844) sizes: the run opens from its link, the chart draws, the legend hides an element, live updates arrive.
- The fast `./check.sh` runs no e2e test, so a step that adds or changes an e2e spec runs that file in its `Check`. `./check.sh --full` builds and runs the whole suite once, after the `slow` tests, so a change to a shared part (top bar, `components/`, `lib/`) shows in every page's tests: B4-launcher's Launch link overflowed the top bar at 390 px and broke 10 tests in six e2e files that no step ran (2026-12-13).
- Vitest runs each test file on one worker, so the longest file sets the `web` check's time (`RunViewer.test.tsx` at 16.5 s made it 18 s; split into 4 files, 10 s). Keep a file under about 5 s; the RunViewer files share `runViewerHarness.tsx` and mock through `chartRecorder.ts`.
- Traps that let a test pass whatever the code does: TanStack's `focusManager` refetches only on `visibilitychange` fired on `window` (`window.dispatchEvent(new Event("visibilitychange"))`); `focus`, or `visibilitychange` on `document`, starts nothing. Playwright `test.fail()` also passes on a typo or a timeout: run a repro test once without it to see it fail on its assertion.
- A query in `TopBar` (such as `GET /api/v1/access`) runs on every route, so a test that renders `routes` and counts its fetch stub's requests puts top-bar paths in the stub's ignore list (`DataPage.test.tsx` `serve`).
- No pixel-snapshot assertions unless a spec asks for them; screenshots are for design checks (`ui-design`).
- Test the path, not only the end state (`backtester/main-spec.md` 2.10). An action's test records every chart load, chart draw, view placement and table render from the action until the UI is quiet (no load in flight, debounces over) and asserts the whole sequence: Vitest with a recorder (`chartRecorder.ts`, a `MutationObserver` over the panel); Playwright with a `requestAnimationFrame` loop that records per frame what the screen shows (`e2e/one-paint.spec.ts`). Press at a button's place in those checks: a locator click on a phone scrolls the button into view first.

## Commands (`cd backtester/web`)

- Install `npm ci` · dev server `npm run dev` (proxies API and SSE paths to the local FastAPI) · build `npm run build`
- Unit and component tests `npm run test` (`vitest run`, single run; `npm run test -- <file>` for one file) · lint and format `npx biome check --write <files>`
- `npm run check`: `biome ci`, `tsc -p tsconfig.app.json --noEmit` (the root tsconfig only holds references), `vitest run`, and the schema freshness check. `backtester/check.sh` runs it.
- E2E `npm run build && npm run e2e` (one file: `npm run e2e -- e2e/<file>.spec.ts`); `../check.sh --full` runs the whole suite

## Serving and deploy

- FastAPI in `entrypoints/` serves `web/dist` and falls back to `index.html` for client routes. An API path never falls back: an unknown API path stays a 404.
- The Docker build is multi-stage: a Node stage runs `npm ci && npm run build`, and the Python image copies `dist/`. No Node in the runtime image.
- SSE responses send `Cache-Control: no-cache` and `X-Accel-Buffering: no`; check streaming through every proxy in front of the server.
