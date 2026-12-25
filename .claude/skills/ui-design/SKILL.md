---
name: ui-design
description: How the backtester web UI looks and how its design is made. Covers the domain design rules (chart first, reserved data colours, never colour alone, used vs final values, number formatting, states), making or changing the design as a Design artifact in Claude (Claude Design), writing the approved design to backtester/web/DESIGN.md and the shadcn theme, and building screens that match it, checked with screenshots. Use when designing or restyling any screen, choosing colours, type or layout, specifying or planning a spec with UI, or building a screen in backtester/web/ or the chat app in assistant/web/.
---

# UI design

The approved design is the source of truth: the Design artifact until it is approved, then `backtester/web/DESIGN.md`. The founder approves every design change; `DESIGN.md` changes only after that. Code structure: the `react-spa` skill.

The chat app has its own approved design, `assistant/web/DESIGN.md` (`assistant/main-spec` D-11), with its brief in its Overview; the brief below is the backtester's, and the domain rules apply to the chat where they fit (it draws no chart). Changing or building a chat screen follows the same steps with `assistant/web/` in place of `backtester/web/`.

## Brief

- **Users.** The founder, for now the only user, on desktop: control panel, data view, run viewer. Traders open run links from chat on their phones: run viewer only (BTS-1.43, BIZ-7.1).
- **Main job.** Judge a run quickly: what the strategy did, where and why it entered and exited (its chart elements), and how it performed.
- **Character.** A precise analysis instrument. The data carries the page: hierarchy comes from type, spacing and alignment, not decoration. No gradients, glass or identical card grids; one accent for actions.

## Domain rules

1. The chart is the largest element in the run viewer. The legend sits beside it on desktop and in a sheet on phones (BTS-1.34).
2. Data colours are reserved: buy, short, profit, loss and the chart element colours never style buttons, links or chrome. Actions use the primary token.
3. Never colour alone. Direction is also marker shape (▲ buy, ▼ short) and P&L is also its sign. Paired colours stay apart for red-green colour blindness and reach 3:1 against the chart background in both themes.
4. One line language in the chart and legend: solid for what happened (fills, values the strategy used), dashed for pending orders and for final values that differed from the used ones (BTS-1.33).
5. Numbers use tabular figures and are right-aligned in tables. Prices use the instrument's digits, P&L carries its sign and currency, R multiples end in `R`, and units sit in column headers. The same metric looks the same everywhere.
6. The stats panel always shows the strategy tier (BTS-1.36).
7. Every data view has designed states: loading, empty, error, partial (gaps, warnings), and for live runs, live with the last update time and disconnected.
8. Density: compact on desktop (about 32 px controls, tight tables). On phones: one column, 44 px touch targets, chart full width, then stats, then tables. shadcn `Button` `size="sm"` is 28 px and `size="icon"` 32 px, so a button shown on phones adds `max-md:h-11` or `max-md:size-11`. The shared `components/ui/table.tsx` (`TableHead h-10 … text-foreground`) doesn't meet DESIGN.md's table rule (28 px rows, headers 12/500 muted); meet it as the Data page's wrappers in `features/data-view/parts.tsx` do.
9. Light and dark themes come from one token set; both are designed and checked.
10. Mock numbers appear only in mockups, labelled as mock. Built screens show only API values.

## Making or changing the design (Claude Design)

Claude Design is a Design artifact type in Claude; standalone claude.ai/design closes on 2026-12-14.

1. Read BTS-1.29–1.43, roadmap items B2, B3.9, B3.11, B4.16–4.17 and `docs/glossary.md`. Screen content comes only from these; anything else is a question for the founder.
2. Plan before drawing: colour roles as named hex values for both themes, the type scale, density, and an ASCII wireframe per screen. Check the plan against the brief and the domain rules, and replace any choice that would fit any dashboard rather than this one. Show the plan to the founder.
3. Create the artifact through the claude-artifacts connector: `guide` with intent `design`, then `create_from_type` with the type it names.
4. Foundations first (colour roles with measured contrast, type, spacing, the chart element styles from rule 4, component states). Then the screens: run viewer on desktop, on a phone (390 px) and live; control panel; data view. Mock runs look real, e.g. EURUSD M5 with a few dozen trades.
5. The founder reviews and comments in Claude. Read the comments with `read_comments`, answer, revise. Approval is the founder saying so.
6. On approval, write `DESIGN.md` (format below) with the artifact link. Then apply it to the theme with the `shadcn` skill's design-system flow (`design-system.md` Steps 3–4) in `backtester/web`, never in a newly scaffolded app. Pick a compact shadcn style (`mira` or `nova`) and say why.
7. After every approved change, refresh the repo copy of the canvas and its pictures with the `design-sync` skill.

## `DESIGN.md` format

YAML frontmatter with `colors`, `typography`, `rounded`, `spacing` and `components` (the shape the `shadcn` skill reads), then these sections: Overview (brief, artifact link), Colors (roles for light and dark, with contrast), Typography, Layout (desktop and phone), Chart (one row per element kind: buy and short entries, exit, limit and stop orders, indicator used and final, level, zone, marker: colour token, line style, shape), States, Components, Do's and Don'ts, Known Gaps.

## Building a screen

1. Read `DESIGN.md` and look at the screen's pictures in `<app>/web/design/screens/` (`<artboard>.png`; `design/canvas/canvas.json` titles each artboard); exact markup and values are in `design/canvas/<artboard>.dc.html`. Use shadcn components and semantic tokens only. The chart takes its colours from the same CSS variables, read with `getComputedStyle` when it is created and when the theme changes.
2. When the design doesn't cover a need, use the closest existing pattern, add the need to Known Gaps and tell the founder. Don't invent tokens.
3. Check with Playwright screenshots at 1440×900 and 390×844, in light and dark, against those pictures. Fix the differences, then run the `web-design-guidelines` review on the changed files before the step reports.
