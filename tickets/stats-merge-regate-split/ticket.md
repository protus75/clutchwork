---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- stats-serve-utilization

## Context
- clutch/stats.py::project_stats
- clutch/mergequeue.py
- clutch/driver.py::Driver.stage
- clutch/help.py
- tests/integration/test_stats.py

## Goal / Why
`clutch view stats` gains an additive `merge_split` section separating `merge` stage durations into `clean` (the post-rebase regate was skipped) and `post_rebase_regate` (it ran), each with count, total hours, p50 and p90 minutes.

Why: in a 7-day `serve` window 32% of merges hit slow post-rebase re-gates (p50 8.6m, p90 22.7m, 8.1h total), but `durations.merge` blends them with clean merges, so the cost of the regate is invisible.

The signal: `clutch/mergequeue.py` already computes `skip` (main's code is unchanged since review, so the regate is skipped). It is not recorded anywhere today. This ticket records it as a `regate` boolean (true when `skip` is false) on the merge stage's `stage_end` engine.log line, and the projection reads it.

## Boundary contract
### Merge stage_end engine.log line
- disposition: extend
- owner: clutch/driver.py::Driver.stage (the `end(outcome, **end_fields)` hook) and the merge call site that ends the merge stage
- consumers: `clutch/stagetimes.py::stage_intervals` (carries end fields), `clutch/stats.py`
- observable change: the merge stage's `stage_end` line carries `regate: bool` when the merge reached the `skip` decision; a merge that ended earlier (rebase refused, conflict) carries no `regate` field and is excluded from the split
- compatibility: engine.log is non-authoritative and additive; older lines without `regate` are excluded from both buckets
- acceptance: criteria 1 and 3
- tests: `tests/unit/test_stats_merge_split.py`, plus the existing merge stage tests stay green
- post-merge source of truth: clutch/mergequeue.py

### Stats merge_split section
- disposition: extend
- owner: clutch/stats.py::project_stats
- consumers: `clutch view stats` text/`--json`/`--tree`, the extension Stats view, `tests/unit/test_help.py`
- observable change: new top-level `merge_split`: `{"clean": bucket, "post_rebase_regate": bucket}` where bucket is `{"n": int, "total_hours": float, "p50": float|null, "p90": float|null}` (minutes); an empty bucket has `n` 0, `total_hours` 0.0, null percentiles
- compatibility: `durations.merge` and every existing key are unchanged
- acceptance: criteria 1-4
- tests: `tests/unit/test_stats_merge_split.py`, `tests/integration/test_stats.py`
- post-merge source of truth: clutch/stats.py

## Scope in / Scope out
Scope in:
- Find where the merge stage is opened and ended (read `clutch/mergequeue.py` and its callers first) and pass `regate=not skip` to `end(...)` on the path that computes `skip`; if the stage ends in a place that cannot see `skip`, return it through the existing stage result, the smallest route that works.
- Add the `merge_split` projection in `clutch/stats.py` from `stage_intervals` merge intervals inside the window.
- Add the `merge_split` entry to the `stat` topic in `clutch/help.py` ("Splits merge stage durations into clean merges and merges that re-ran the post-rebase gates.") and the pinned key list in `tests/integration/test_stats.py`.
- Update the `view stats` rows in `docs/how-clutch-works.md` and `clutch/docs/host-running.md`.

Scope out:
- No change to when the regate runs or to gate behavior; no journal event.
- Utilization and sizing are other tickets.

## Scope fence
- clutch/mergequeue.py
- clutch/stats.py
- clutch/help.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/integration/test_stats.py
- tests/unit/test_stats_merge_split.py

## Acceptance criteria
1. A merge `stage_end` line written when `skip` is false carries `regate: true`, and when `skip` is true `regate: false`, not absent; checked by `tests/unit/test_stats_merge_split.py`.
2. Given records for one 5m clean merge and two regate merges of 10m and 20m, `merge_split` is `clean` n 1 / total_hours about 0.083 and `post_rebase_regate` n 2 / total_hours 0.5 / p50 15.0, and the two buckets sum to the merges counted, no merge in both; checked by `tests/unit/test_stats_merge_split.py`.
3. A merge `stage_end` without a `regate` field is in neither bucket, not counted as clean; checked by `tests/unit/test_stats_merge_split.py`.
4. With no engine.log records both buckets are `n` 0 with null percentiles, not a division error; the pinned key list and help topics agree; checked by `tests/unit/test_stats_merge_split.py`, `tests/integration/test_stats.py` and `tests/unit/test_help.py`.

## Verification
```
./dev.py test tests/unit/test_stats_merge_split.py tests/integration/test_stats.py tests/unit/test_help.py tests/integration/test_help.py tests/unit/test_stats_utilization.py
```

## Definition of rejected
- Regate behavior or any gate decision changes.
- A merge is classified without a recorded `regate` field.
- Existing `durations.merge` values change.

## Time budget
- expected: 20m
- stuck: 40m
