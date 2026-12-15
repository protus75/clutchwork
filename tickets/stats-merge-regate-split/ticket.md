---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- stats-serve-utilization

## Context
- clutch/stats.py::project_stats
- clutch/mergequeue.py::MergeQueue._admit
- clutch/runner.py
- clutch/artifacts.py::StageResult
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
- owner: clutch/runner.py (the `with ctx.driver.stage(..., surface="merge") as event:` block that calls `event.end(result.outcome)`)
- consumers: `clutch/stagetimes.py::stage_intervals` (created by `stats-serve-utilization`; its tuples carry the stage's extra fields), `clutch/stats.py`
- observable change: `clutch/artifacts.py::StageResult` gains `regate: bool | None = None`. `MergeQueue._admit` sets `regate=not skip` on both of its successful returns: the early `not receipt and not tree_check` return that builds a `StageResult` directly, and the final `return await self._finish(...)`, where the result is wrapped with `dataclasses.replace(result, regate=not skip)` when `result.outcome == "ok"` (`_finish` itself is unchanged). Any non-`ok` result keeps `regate=None`. `runner.py` passes `regate=result.regate` to `event.end(...)` only when it is not `None`. A merge that ended earlier or was refused carries no `regate` field and is excluded from the split (the split covers admitted merges only). `_admit` adds no `isinstance` or `getattr` guard for non-`StageResult` values: `_finish` returns a `StageResult`, so a test mock returning anything else is fixed in the test
- compatibility: engine.log is non-authoritative and additive; older lines without `regate` are excluded from both buckets
- acceptance: criteria 1 and 3
- tests: `tests/unit/test_stats_merge_split.py`, `tests/unit/test_merge_admission_params.py`, plus the existing merge stage tests stay green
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
- Add `regate` to `StageResult` in `clutch/artifacts.py`, set it on both `ok` returns of `clutch/mergequeue.py::_admit` as described in the Boundary contract, and forward it in `clutch/runner.py` as described in the Boundary contract.
- Add the `merge_split` projection in `clutch/stats.py` from `stage_intervals` merge intervals, read through the `stage_events` keyword that `stats-serve-utilization` adds to `project_stats`; no new signature change and no caller edits.
- Add the `merge_split` entry to the `stat` topic in `clutch/help.py` ("Splits merge stage durations into clean merges and merges that re-ran the post-rebase gates.") and the pinned key list in `tests/integration/test_stats.py`.
- Update the `view stats` rows in `docs/how-clutch-works.md` and `clutch/docs/host-running.md`.
- In `tests/unit/test_merge_admission_params.py::test_serve_parameters_use_integration_stage_and_signal_conflict`, change the `queue._finish` mock (line 91, today `AsyncMock(return_value="finished")`) to return a real `clutch/artifacts.py::StageResult` with outcome `"ok"`, and change the line 94 assertion to check the returned result's outcome is `"ok"` and its `regate` is `True` (that case runs with `receipt` and `tree_check` on by default, so `skip` is false).
- Create `tests/unit/test_stats_merge_split.py` covering criteria 1-4, including the `_admit` ok-return tests (both returns) and the runner `stage_end` field, driven with the existing fakes.

Scope out:
- No change to when the regate runs or to gate behavior; no journal event.
- No defensive guard in `_admit` for non-`StageResult` `_finish` results.
- Utilization and sizing are other tickets.

## Scope fence
- clutch/mergequeue.py
- clutch/runner.py
- clutch/artifacts.py
- clutch/stats.py
- clutch/help.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/integration/test_stats.py
- tests/unit/test_merge_admission_params.py
- tests/unit/test_stats_merge_split.py

## Acceptance criteria
1. `StageResult.regate` is `True` on an `_admit` ok result (through either `ok` return) when `skip` is false and `False` when `skip` is true, not `None`, and stays `None` on a refused result, and `runner.py`'s merge `stage_end` line carries it (absent when `None`); checked by `tests/unit/test_stats_merge_split.py` and `tests/unit/test_merge_admission_params.py`.
2. Given `stage_events` records (the keyword added by `stats-serve-utilization`) for one 5m clean merge and two regate merges of 10m and 20m, `merge_split` is `clean` n 1 / total_hours about 0.083 and `post_rebase_regate` n 2 / total_hours 0.5 / p50 15.0, and the two buckets sum to the merges counted, no merge in both; checked by `tests/unit/test_stats_merge_split.py`.
3. A merge `stage_end` without a `regate` field is in neither bucket, not counted as clean; checked by `tests/unit/test_stats_merge_split.py`.
4. With no engine.log records both buckets are `n` 0 with null percentiles, not a division error; the pinned key list and help topics agree; checked by `tests/unit/test_stats_merge_split.py`, `tests/integration/test_stats.py` and `tests/unit/test_help.py`.

## Verification
```
./dev.py test tests/unit/test_stats_merge_split.py tests/unit/test_merge_admission_params.py tests/unit/test_conflict_rerun_swap.py tests/integration/test_stats.py tests/unit/test_help.py tests/integration/test_help.py tests/unit/test_stats_utilization.py
```

## Definition of rejected
- Regate behavior or any gate decision changes.
- A merge is classified without a recorded `regate` field.
- Existing `durations.merge` values change.
- `_admit` gains an `isinstance` or `getattr` guard to tolerate a non-`StageResult` `_finish` result.

## Time budget
- expected: 20m
- stuck: 40m