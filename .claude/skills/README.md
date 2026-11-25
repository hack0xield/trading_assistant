# Project skills

Skills checked into this repo. Claude Code loads each skill's `description` at startup and the body only when a task matches it.

| Skill | What it does | Triggers |
|---|---|---|
| [engineering-insights](engineering-insights/SKILL.md) | Appends confirmed, non-obvious findings to the nearest `INSIGHTS.md` (root, `backtester/`, `agents/`) | Automatically after a confirmed finding or at the end of a code task; or "remember this", "note that", "add an insight", "wrap up" |
