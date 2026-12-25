# Insights: assistant

Findings about `assistant` only, including its deploy. Findings about both projects, the server host or repo tooling go in `../INSIGHTS.md`.

Rules: the `sdd` plugin's `engineering-insights` skill. Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

_None yet._

## What Doesn't Work

_None yet._

## Codebase Patterns

- **2026-12-25**: Anthropic requests send no server-side `fallbacks`, although the `claude-api` skill adds them by default for `claude-sonnet-5-6` (founder): a refusal ends the reply and the ledger keeps one model per call. Why: rare in trading chat, and a fallback model breaks one-model ledger entries and the price table. Ref: `A0-runtime` 6.4, AC-45, AC-26

## Tool & Library Notes

- **2026-12-25**: Sonnet 5.6 rejects (400) a replayed thinking block once the `system`, tools or any earlier message before it changed, so editing `instructions/` would break old chats. Store raw assistant blocks with a fingerprint of instructions and tools, replay them unchanged, and drop a chat's earlier thinking blocks when the fingerprint differs; remove only trailing turns. Ref: `claude-api` skill (history-editing check), `A0-runtime` AC-31, AC-45, AC-46

## Recurring Errors & Fixes

_None yet._

## Open Questions

_None yet._
