---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- none

## Context
- clutch/gates.py::GateReport
- clutch/gates.py::run_gates
- clutch/stages.py::_check
- clutch/stages.py::Invoice
- clutch/retro.py::render_report
- clutch/scorecard.py::project_scorecard
- clutch/scorecard.py::SurfaceScorecardRow
- tests/integration/test_scorecard.py

## Goal / Why
Every `reports` entry in `checks.json` records `duration_s`, and retro's Surface scorecard table shows each gate's total hours and p50 seconds beside `Catches` and `Prune candidate`.

Why: a gate that is slow and never catches anything cannot be seen today; the scorecard has catch counts but no cost, so pruning is guesswork.

## Boundary contract
### GateReport duration
- disposition: extend
- owner: clutch/gates.py::GateReport
- consumers: `clutch/stages.py::_check` (writes `checks.json`), `clutch/retro.py` and `clutch/scorecard.py` (read it), every gate that builds a `GateReport`
- observable change: `GateReport` gains `duration_s: float | None = None`, excluded from JSON when `None`. `run_gates` sets it from a monotonic timer around each `gate.check`. Host, autofix and render reports built in `clutch/stages.py` (`check_hosts`, `check_autofix`, `check_render`) set it from the elapsed seconds they already measure through `ctx.driver.clock` (`CommandResult.seconds` where present). The `required_report` verification report is built with the elapsed it has or `None`.
- compatibility: historical `checks.json` without the field still parses (default `None`); `GateReport` stays `extra="forbid"`, frozen
- acceptance: criteria 1-3
- tests: `tests/unit/test_gate_report_duration.py`
- post-merge source of truth: clutch/gates.py

### Scorecard gate timing
- disposition: extend
- owner: clutch/scorecard.py::SurfaceScorecardRow
- consumers: `clutch/retro.py::render_report`
- observable change: `SurfaceScorecardRow` gains `total_hours: float` and `p50_seconds: float | None`, folded from the `duration_s` of that gate's reports in the window's completed checks (`None` and 0 when no report carried a duration). `render_report` adds `Total hours` and `p50 seconds` columns after `Catch rate`/`Escape rate` and before `Prune candidate`; the retro `measurements` JSON is otherwise unchanged
- compatibility: additive columns; no existing column changes position relative to its neighbors except `Prune candidate` moving last as before
- acceptance: criteria 4-5
- tests: `tests/unit/test_gate_report_duration.py`, `tests/integration/test_scorecard.py`
- post-merge source of truth: clutch/scorecard.py

## Scope in / Scope out
Scope in:
- Add `duration_s` in `clutch/gates.py` and set it in `run_gates` with a monotonic timer; set it on the host/autofix/render/verification reports in `clutch/stages.py`.
- Carry duration through `clutch/retro.py` in a new `Window` field `check_durations` (check key to a tuple of `(code, duration_s)`) filled where `completed_checks` is filled; `completed_checks` tuples and `evidence["check_observations"]` stay 4-tuples, so existing fixtures and the measurements JSON are unchanged. `clutch/scorecard.py` reads `check_durations`; then add the two columns in `render_report`.
- Create `tests/unit/test_gate_report_duration.py` covering criteria 1-4.
- Update `tests/integration/test_scorecard.py` only where its pinned header or row expectations change (the new columns). In `tests/unit/test_panel_scorecard.py` (lines 71-72) the pinned review row gains the two new cells before `Prune candidate`, e.g. `| 0.0000 | 0.0000 | 0.0000 | - | false |`; in `tests/unit/test_stages_host_lock.py` (line 38) the expected `GateReport` gains `duration_s=0.0`. Nothing else changes in those two files. `tests/unit/test_retro_measurements.py` and `tests/integration/test_stages.py` are unaffected and stay unfenced.
- Update the retro description in `docs/how-clutch-works.md` if it lists scorecard columns.

Scope out:
- No pruning decision uses duration; `prune_candidate` stays `count >= 25 and catches == escapes == 0`.
- Merge-stage reports (`merge.py`, `mergequeue.py`) get no `duration_s` here; they are not in `checks.json`.
- `clutch view stats` is unchanged.

## Scope fence
- clutch/gates.py
- clutch/stages.py
- clutch/retro.py
- clutch/scorecard.py
- docs/how-clutch-works.md
- tests/integration/test_scorecard.py
- tests/unit/test_panel_scorecard.py
- tests/unit/test_stages_host_lock.py
- tests/unit/test_gate_report_duration.py

## Acceptance criteria
1. `run_gates` over two fake gates returns reports whose `duration_s` is a non-negative float for each, not `None`; checked by `tests/unit/test_gate_report_duration.py`.
2. `GateReport(...).model_dump_json()` omits `duration_s` when `None`, and an old `checks.json` payload without it parses through `Invoice`; checked by `tests/unit/test_gate_report_duration.py`.
3. A host-command report built in `_check` carries `duration_s` equal to the command's measured seconds, not `None`; checked by `tests/unit/test_gate_report_duration.py`.
4. Given completed checks with durations 60, 120 and 180 seconds for one gate, its scorecard row has `total_hours` 0.1 and `p50_seconds` 120.0, and a gate whose reports carry no duration has `total_hours` 0.0 and `p50_seconds` None, not 0; checked by `tests/unit/test_gate_report_duration.py`.
5. `render_report` output contains `Total hours` and `p50 seconds` columns before `Prune candidate` and every row has the same cell count as the header; checked by `tests/integration/test_scorecard.py`.

## Verification
```
./dev.py test tests/unit/test_gate_report_duration.py tests/integration/test_scorecard.py tests/unit/test_retro_measurements.py tests/unit/test_panel_scorecard.py tests/unit/test_stages_host_lock.py
```

## Definition of rejected
- A gate's pass/fail verdict or severity changes.
- An old `checks.json` without `duration_s` no longer parses.
- Durations come from wall-clock reads outside the clock seam or a monotonic timer.

## Time budget
- expected: 30m
- stuck: 60m
- reason: touches the gate runner, check stage and scorecard; the three edits share one field and cannot be tested apart
