---
name: design-sync
description: Syncs the repo copy of the backtester web UI Design canvas (Claude Design artifact) into backtester/web/design/, the artboards' .dc.html sources and canvas.json in design/canvas/, then renders one PNG per artboard to design/screens/ with npm run design:screens, a local stand-in for the canvas runtime (design/dc-shim.js) under Playwright. Use after the founder approves a change on the canvas, when the founder asks to sync, refresh or re-export the design screens or pictures, when design/screens looks out of date against the canvas, or when an artboard renders wrong and dc-shim.js needs a format feature. The chat app's canvas syncs the same way into assistant/web/design/.
---

# Design sync

The canvas is the design's draft; `backtester/web/DESIGN.md` and the repo copy under `backtester/web/design/` are what agents build from (`ui-design`). Sync only a canvas state the founder approved.

The chat app's canvas (link in `assistant/web/DESIGN.md`) syncs the same way into `assistant/web/design/`, with its own copy of `render.mjs` and `dc-shim.js`; a shim fix goes into both copies.

## Files

- `design/canvas/`: `canvas.json` (each artboard's frame `w`×`h` and `title`) and every `project/*.dc.html` of the canvas, byte for byte. Never edit them by hand: change the canvas, then sync.
- `design/screens/<artboard>.png`: one full-page picture per artboard in `canvas.json` `order`, at its frame width. `sources.json` holds the hash of each picture's inputs.
- `design/render.mjs`: `npm run design:screens` renders only artboards whose inputs changed (own source, sources it `dc-import`s, frame size, the shim); `-- --all` renders every one. Chromium's text raster is not byte-stable, so a full render rewrites unchanged PNGs with invisible noise: use `--all` only after a shim change.
- `design/dc-shim.js`: stands in for the canvas runtime. It supports `{{ dotted.path }}` holes and literals, `<sc-if>`, `<sc-for>` (also inside `<table>`, `<select>` and `<svg>`), `<dc-import>` with props, `<helmet>`, and a `DCLogic` class with `props` and `state`. It renders the initial state only: events, timers and lifecycle methods are ignored.

## Steps

1. Find the canvas: the link in `DESIGN.md` Overview, **Source**. `get_artifact` with it gives the slug and version; `list_files` lists the canvas's own files (those without `of_type`).
2. Read them with `read_file` and `paths`: `project/canvas.json` and every `project/*.dc.html`, at most 32 paths a call. The files are saved under the scratchpad and the result names each path.
3. If the result says others have written in the canvas, show the founder the diff before step 5: rendering runs the artboards' scripts in a local browser.
4. Replace the copy: delete `backtester/web/design/canvas/*`, then copy the saved files in. A removed artboard must disappear; render.mjs then deletes its PNG.
5. In `backtester/web`: `npm run design:screens`. It prints `new <artboard>` for each one it rendered, `gone <artboard>` for each one it deleted, and exits 1 if any failed.
6. Look at each new PNG with Read. Compare it with what the founder approved; `git diff --stat backtester/web/design` shows the scope.
7. If an artboard renders wrong (blank, `{{…}}` visible, missing rows, page errors in the output), the canvas uses a format feature the shim lacks. The format is in the canvas type's `artifact-type/reference/format.md` (`read_file` on the canvas). Extend `dc-shim.js`, then `npm run design:screens -- --all` and check every picture again.
8. `npm run check` in `backtester/web` (Biome covers `design/*.js`, `*.mjs`; `design/canvas` and `design/screens` are excluded).
9. Tell the founder which artboards changed. Commit only when asked.

## Limits

- Uploaded images (`/_blob/…`) and installed design systems (`project/ds/`) are not served locally; such an artboard needs the shim and render.mjs extended first.
- Google Fonts load over the network. Offline, text falls back to another font and the pictures are wrong.
- A state reached only by clicking is not rendered; the canvas shows each important state as its own artboard.
