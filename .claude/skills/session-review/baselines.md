# Implement run baselines

One row per reviewed implement run, written by `session-review` step 6 from `session_metrics.py --row`. The transcripts behind a row are pruned after about 30 days, so these rows are the lasting record. Founder wait is the sum of the gaps before each founder prompt. Suite calls count the `./check.sh` and `verify-plan.py` commands the agents ran; before 2026-12-09, `verify-plan.py` also ran `check.sh` inside every step Check, which these counts leave out. Review rounds are reviewer calls.

| Spec | Date (Kyiv) | Criteria | Wall min | Founder wait min | Cost | Cost / criterion | Cache read | Suite calls | Compactions | Review rounds | Escalations | Tooling |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B1-market-data | 2026-12-08 | 50 | 74 | 15 | $20.39 | $0.41 | 45.1 M | 6 | 2 | 2 | – | main session does every step; Opus reviewer |
| B1-reference-data | 2026-12-08 | 54 | 183 | 15 | $21.63 | $0.40 | 51.3 M | 8 | 1 | 3 | – | main session does every step; Sonnet reviewer; third round after a reopen |
| B1-strategy-sdk | 2026-12-08 | 47 | 367 | 262 | $31.77 | $0.68 | 61.5 M | 10 | 3 | 3 | – | main session does every step; Opus reviewer |
| B1-execution | 2026-12-09 | 61 | 139 | 30 | $23.42 | $0.38 | 44.6 M | 21 | 0 | 1 | – | Opus chunk agents (`general-purpose`); step Checks end in `&& ./check.sh`; Sonnet reviewer |
| B1-costs-margin | 2026-12-09 | 40 | 157 | 23 | n/a | n/a | 33.7 M | 16 | 0 | 3 | 0 | Sonnet `implementer` chunks, one `check.sh` per chunk; Opus reviewer; window includes the planner session (15 min, $4.15); cost n/a: implement session not ended; third round with founder approval |
| B1-run-store | 2026-12-10 | 57 | 186 | 126 | n/a | n/a | 44.7 M | 22 | 1 | 2 | 0 | Sonnet `implementer` chunks; fast/full `check.sh` tiers (fast ~15 s), round limit 4, `git stash` allowed (test-time-budgets); window includes planner `cb1c6ec5` (44 min, $4.83, incl. a 24 min `check-spec.py` fix) and the spec-fix sessions (`8e90de65`, `a3be03e9` $0.59); 66 min founder block on a spec problem (D-11); compaction in the planner after its work; cost n/a: implement session went on to the server deploy |
