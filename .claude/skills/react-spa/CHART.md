# Lightweight Charts 5.3 in the run viewer

Library quirks and contracts of our chart wrapper that no test catches. Read before changing `web/src/chart/` or the run viewer's chart code.

## Library quirks

1. Bar spacing is kept after a resize, a price-axis width change or the first `setData`, so the view shifts, and `subscribeVisibleLogicalRangeChange` reports that as a pan. Put the wanted range back after layout; count a change as the user's only after a pointer or wheel event (`RunChart.tsx`).
2. The library handles `wheel` on its canvas before a bubble-phase listener on the container sees it, so mark user input in the capture phase. One wheel event zooms at most about 7 %, whatever its `deltaY`.
3. A pressed drag is followed by `mousemove`/`touchmove` on `document.documentElement`, after a container `pointermove`; correct its result from a `document` listener. The drag recomputes from its start range, so re-setting `priceScale().setVisibleRange` there holds a limit without jitter.
4. The logical-range change fires lazily: at paint, or inside your own `getVisibleRange`/`getVisibleLogicalRange` call. `setVisible*Range` applies only in the library's own rAF draw, so `getVisibleRange()` right after `setData` and a placement returns the range `setData` shifted to. A view tracker ignores changes fired inside its programmatic block and treats the next deferred one as layout (`view.ts`); the shown state is published from a rAF requested after the change, which runs after the library's (`RunChart.tsx` `publishFrame`).
5. The price-scale recalculation calls `visibleStrictRange()` before a series' `autoscaleInfoProvider`, which fires the lazy range change first, so a provider reading state set in `subscribeVisibleLogicalRangeChange` sees the current range (`scale.ts`).
6. `subscribeVisibleTimeRangeChange` reports the range clamped to the loaded bars. To see the view leave the loaded range, use the logical range and convert indexes to times (`range.ts`).
7. `setVisibleRange` snaps each end to a whole bar, so re-placing a time range after every reload walks the view by up to a bar a step. Place with `setVisibleLogicalRange` and fractional indexes (`view.ts` `timeIndex`).
8. Bar spacing is clamped to `timeScale.minBarSpacing` (default 0.5 px): a 1138 px chart shows at most about 2,143 bars, and `setVisibleRange` silently narrows a wider range, keeping its right end (`e2e/run-viewer-zoom.spec.ts` AC-92).
9. `priceScale().getVisibleRange()` covers the range between the scale margins, not the whole pane; add the margins back (`scale.ts` `clampPan`).
10. A pane can't be hidden or stretched, only sized with `setHeight` or emptied. `RunChart.setVisible` removes a pane's series and re-adds them from cached data, with no request.
11. The pane-separator div has `z-index: 50` and isn't isolated, so it covers overlays such as the phone legend sheet (`z-30`). Keep `isolate` on the chart wrapper (`RunViewer.tsx` `ChartArea`).
12. A mousedown within 500 ms of the previous one, anywhere on the chart, counts toward a double click, so `subscribeClick` doesn't fire for it. An e2e test that clicks two bars waits over 500 ms between the clicks.

## Wrapper contracts

13. ‹ › trade stepping relies on `RunChart.setVisibleRange` calling `onVisibleRangeChange` synchronously with the exact range, so React batches `setStepped` and `setVisible` in one render. Made async or debounced, the clearing effect in `ChartHeader` drops the step on every press and equal-time trades get skipped again, with no test failing. A placed jump calls `onJumped` before `onVisibleRangeChange`: `ChartArea` reads a range change while its `waiting` ref is set as a dropped jump and clears the step (B2-run-viewer R4.1).
14. Views from − and + are exact halves and doubles of a pan or zoom view rounded to whole seconds (JS doubles hold quarter seconds near 1.7e9), so + then − returns to the earlier view and its held answer. Round only pan and zoom views (`RunViewer.tsx` `onRange`).
15. A jump or view change lands only on the answer to its own range: placed on bars drawn for another range, it redraws stale bars over the view. Chart queries are `staleTime: Infinity` and the opening range keeps a second observer in `Loaded`, so a held answer redraws with no fetch (B6-one-paint 2.2). Test fetch stubs answer only the asked `from`/`to`.
