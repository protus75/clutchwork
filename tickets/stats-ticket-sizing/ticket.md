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
- clutch/stats.py::collect_stats
- clutch/stages.py::Invoice
- clutch/help.py
- tests/integration/test_stats.py

## Goal / Why
`clutch view stats` gains an additive `sizing` section: per size bucket of `inserted_lines` (0-50, 51-150, 151-350, 351-700, 701+) the ticket count, first-pass yield, mean attempts, median `implement` minutes, median `check`+`merge` minutes and AI share of attempt time; and an `incomplete_implement` breakdown of `incomplete@implement` terminals by diagnosis verdict and by fast-quit versus timeout/cap.

Why: in a 7-day window tiny/small tickets (<=150 lines) had 69-93% first-pass yield but 11-15% AI time share, while 351-700 line tickets fell to 28% yield and drove 19 of 33 `incomplete` diagnoses to `split`; gate time dominates small tickets and nothing reports it by size.

Definitions:
- A ticket's size is `inserted_lines` of its latest `checks.json` report in the window (already read by `collect_stats`); tickets with no `checks.json` are in no bucket.
- AI share of attempt time is `implement` interval minutes divided by the `attempt` minutes (the existing `attempt` sample), summed per bucket.
- `incomplete@implement` terminals are the existing `failures.terminals` key `incomplete@implement`. Verdict is the `verdict` of the ticket's latest `diagnosis` signal (`split`, `retry`, `escalate`; absent is `none`). Fast-quit is an `implement` interval under 60s on an attempt whose `checks.json` has an empty `changed_files`; everything else is `timeout_or_cap`.

## Boundary contract
### Stats sizing section
- disposition: extend
- owner: clutch/stats.py::project_stats
- consumers: `clutch view stats` text/`--json`/`--tree`, the extension Stats view, `tests/unit/test_help.py`
- observable change: new top-level `sizing`: `{"buckets": {"0-50": row, "51-150": row, "151-350": row, "351-700": row, "701+": row}, "incomplete_implement": {"by_verdict": {"split": int, "retry": int, "escalate": int, "none": int}, "by_cause": {"fast_quit": int, "timeout_or_cap": int}}}` where row is `{"tickets": int, "first_pass_yield": float|null, "attempts_mean": float|null, "implement_minutes_p50": float|null, "check_merge_minutes_p50": float|null, "ai_share": float|null}`; every bucket key is always present, empty buckets have `tickets` 0 and null values. `project_stats` takes `stage_events` as in `stats-serve-utilization` for implement/merge intervals.
- compatibility: every existing key is unchanged; `checks.json` is read, not changed
- acceptance: criteria 1-5
- tests: `tests/unit/test_stats_sizing.py`, `tests/integration/test_stats.py`
- post-merge source of truth: clutch/stats.py

## Scope in / Scope out
Scope in:
- Add the `sizing` projection in `clutch/stats.py`, using `stagetimes.stage_intervals` and the `checks` already passed to `project_stats`; extend `collect_stats` to pass every in-window `checks.json` it reads (it already loads them per check completion).
- Add `sizing` to the `stat` topic in `clutch/help.py` ("Breaks ticket outcomes, timing and AI share down by diff size, and incomplete implements by diagnosis verdict and cause.") and to the pinned key list in `tests/integration/test_stats.py`.
- Update the `view stats` rows in `docs/how-clutch-works.md` and `clutch/docs/host-running.md`.
- Surfacing sizing in the `retro` receipt is out of this ticket and is filed as a Suggestion Box item, not built here.

Scope out:
- No new gate, config knob, or ticket-splitting policy; this ticket only measures.
- No change to `checks.json` or journal events.

## Scope fence
- clutch/stats.py
- clutch/help.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/integration/test_stats.py
- tests/unit/test_stats_sizing.py

## Acceptance criteria
1. Tickets with `inserted_lines` 50, 51, 150, 151, 350, 351, 700 and 701 land in buckets `0-50`, `51-150`, `51-150`, `151-350`, `151-350`, `351-700`, `351-700` and `701+` respectively, boundaries inclusive on the upper edge, not shifted by one; checked by `tests/unit/test_stats_sizing.py`.
2. For one bucket with three merged tickets using 1, 1 and 3 attempts, `first_pass_yield` is 0.667 and `attempts_mean` is 1.667, and a bucket with no tickets has `tickets` 0 and `first_pass_yield` null, not 0.0; checked by `tests/unit/test_stats_sizing.py`.
3. With `implement` 2m and `attempt` 10m for one ticket, `ai_share` is 0.2 and `check_merge_minutes_p50` sums its `check` and `merge` samples, not `attempt` minus `implement`; checked by `tests/unit/test_stats_sizing.py`.
4. Two `incomplete@implement` terminals with latest diagnosis verdicts `split` and none count `by_verdict` `split` 1 / `none` 1; an implement interval of 45s with empty `changed_files` counts `fast_quit` and a 45s one with a non-empty diff counts `timeout_or_cap`; checked by `tests/unit/test_stats_sizing.py`.
5. With no events `sizing` has all five buckets with `tickets` 0, `stats_tree` renders it, and the pinned key list and help topics agree; checked by `tests/unit/test_stats_sizing.py`, `tests/integration/test_stats.py` and `tests/unit/test_help.py`.

## Verification
```
./dev.py test tests/unit/test_stats_sizing.py tests/integration/test_stats.py tests/unit/test_help.py tests/integration/test_help.py tests/unit/test_stats_utilization.py
```

## Definition of rejected
- Any existing `stats` key changes value.
- Size is taken from anything other than `checks.json` `inserted_lines`.
- A ticket-splitting rule, gate, or config knob is added.

## Time budget
- expected: 30m
- stuck: 60m
- reason: one projection section with two breakdowns over the same inputs
