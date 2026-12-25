# Insights: proxy

Findings about `proxy` only, including its deploy. Findings about several projects, the server host or repo tooling go in `../INSIGHTS.md`. Rules: the `engineering-insights` skill of the sdd plugin. Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

_None yet._

## What Doesn't Work

_None yet._

## Codebase Patterns

_None yet._

## Tool & Library Notes

- **2026-12-14**: Caddy `{$VAR:default}` uses the default only when `VAR` is unset; set but empty, it expands to empty, so `import {$VAR:default}` fails with "wrong argument count". Prefix it (`import access-{$PUBLIC_ACCESS:read-only}`) and add an empty-suffix snippet `(access-)`. Ref: `deploy/Caddyfile` (moved from `backtester` by A0-skeleton)

## Recurring Errors & Fixes

_None yet._

## Open Questions

_None yet._
