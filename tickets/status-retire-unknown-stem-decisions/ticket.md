---
state: confirmed
source: human
priority: P1
kind: bug
---

## Depends on
- none

## Context
- clutch/control.py
- clutch/status.py::project
- clutch/status.py::render
- tests/unit/test_status_verdict_decisions.py
- tests/unit/test_verdict_decisions_display.py
- tests/regress_verdict_decisions_retire_on_resolution.py

## Goal / Why
Stop `clutch/status.py::project()` from permanently projecting `stale` `control_decision` entries whose reason is `"name a journaled stem or an existing ticket.md"` (unknown-stem requests that do not belong to this repository).

Why: when an admission request (`confirm` or `reject`) for a ticket stem that does not exist in this repository reaches a running engine's inbox (for example, a mistyped stem or a cross-repo dashboard click), `clutch/control.py` journals a `control_decision` signal with `decision: "stale"` and `reason: "name a journaled stem or an existing ticket.md"`. Today `clutch/status.py::project()` only retires stem-scoped stale decisions when a later `draft_confirmed` or `reject_verdict` signal appears for that stem. Because a nonexistent or foreign-repo stem will never receive a `draft_confirmed` or `reject_verdict` signal in this repository, those orange decision rows stay pinned at the top of `clutch view status` and the dashboard's Tickets view forever, even after the engine stops.

## Boundary contract
### Status projection of unknown-stem stale control decisions
- disposition: extend
- owner: clutch/control.py (reason constant `UNKNOWN_STEM_REASON`) and clutch/status.py::project (projection filter)
- consumers: `clutch/status.py::render`, `clutch/observe.py::snapshot` (`verdictDecisions`), and CLI/MCP status callers
- observable change: `clutch/control.py` exports `UNKNOWN_STEM_REASON = "name a journaled stem or an existing ticket.md"` and uses it when journaling unknown-stem admission rejections; `clutch/status.py::project()` omits `control_decision` signals where `decision == "stale"`, `stem` is non-empty, and `reason == UNKNOWN_STEM_REASON` from `Status.verdict_decisions`, while continuing to keep the raw `control_decision` event in the journal and continuing to project all other `stale` and `rejected` decisions unchanged
- compatibility: existing `stale` decisions for known stems (such as `"hold changed"`, `"changed"`, `"read the current lifecycle and submit a new request"`, `"read the current admission and publish a fresh matching request"`) and stemless `rejected` decisions remain projected and retired by the existing rules; `clutch/control.py`'s journaled event shape and reason string are unchanged
- acceptance: unit tests prove that a `stale` `control_decision` for a stem with `reason == UNKNOWN_STEM_REASON` is omitted from `project(...).verdict_decisions` and `render(...)`, while other `stale` and `rejected` decisions (and `control.py` writing `UNKNOWN_STEM_REASON`) continue to work unchanged
- tests: `tests/unit/test_status_unknown_stem_decisions.py`, existing `tests/unit/test_status_verdict_decisions.py`, `tests/unit/test_verdict_decisions_display.py`, `tests/integration/test_status.py`, and carried reproducer `tests/regress_status_unknown_stem_decisions.py`
- post-merge source of truth: clutch/control.py and clutch/status.py

## Scope in / Scope out
In scope:
- In `clutch/control.py`:
  - Define module-level constant `UNKNOWN_STEM_REASON = "name a journaled stem or an existing ticket.md"` and reference it in the `AdmissionRequest` stale branch (replacing the inline string literal on line 303).
- In `clutch/status.py`:
  - Import `UNKNOWN_STEM_REASON` from `clutch.control`.
  - In `project()`, exclude `control_decision` signals where `e.body.get("decision") == "stale"` and `e.body.get("stem")` is truthy and `e.body.get("reason") == UNKNOWN_STEM_REASON` from `decisions` (leaving all other `stale` and `rejected` decisions unchanged).
- Add `tests/unit/test_status_unknown_stem_decisions.py` (unit test using only in-memory `SimpleNamespace` events and `tmp_path` if needed, covering the new line in `clutch/status.py` and verifying `UNKNOWN_STEM_REASON` in `clutch/control.py`) proving:
  1. `project([unknown_stem_decision]).verdict_decisions == ()` and `"Verdict decisions:" not in render(project([unknown_stem_decision]))` when `decision == "stale"`, `stem == "foreign-stem"`, and `reason == UNKNOWN_STEM_REASON`.
  2. Other `stale` decisions for a stem (e.g., `reason == "hold changed"` or `reason == "read the current lifecycle and submit a new request"`), stemless `stale` decisions, and `rejected` decisions still appear in `project(...).verdict_decisions` unchanged.
  3. `UNKNOWN_STEM_REASON == "name a journaled stem or an existing ticket.md"` and a `ControlInbox` / `control.py` unknown-stem admission rejection journals `reason == UNKNOWN_STEM_REASON`.
- Add `tests/regress_status_unknown_stem_decisions.py` following `tests/regress_verdict_decisions_retire_on_resolution.py` using only the existing `clutch.journal.EventType` and `clutch.status.project` API (no new symbol imports from `clutch.control`, so it runs cleanly on merge base and returns `defect` rather than crashing with `ImportError`): it checks that a `stale` `control_decision` with `stem="foreign-stem"` and `reason="name a journaled stem or an existing ticket.md"` produces `verdict_decisions == ()` while a `stale` decision with `reason="hold changed"` is still projected, printing exactly one JSON object (`{"regression_result": "pass"}` with exit 0, `{"regression_result": "defect"}` with exit 1, or `{"regression_result": "error"}` with exit 2 on unexpected prerequisite/import error with diagnostics on stderr).

Out of scope:
- Modifying `clutch/observe.py`, `clutch/runner.py`, `clutch/ui/app.js`, or any existing test file.
- Changing how `clutch/control.py` validates or journals `control_decision` events (the journal retains the audit record).
- Retiring `stale` decisions for existing stems that have not yet been resolved.

## Scope fence
- clutch/control.py
- clutch/status.py
- tests/unit/test_status_unknown_stem_decisions.py
- tests/regress_status_unknown_stem_decisions.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_status_unknown_stem_decisions.py` proves that `project()` omits a `stale` `control_decision` with a non-empty `stem` and `reason == "name a journaled stem or an existing ticket.md"` (`verdict_decisions == ()` and `"Verdict decisions:"` absent from `render()`), not leaving it permanently projected.
2. `./dev.py test tests/unit/test_status_unknown_stem_decisions.py` proves that `stale` decisions with other reasons (such as `"hold changed"`), stemless `stale` decisions, and `rejected` decisions remain projected in `verdict_decisions`, and that `clutch/control.py` uses `UNKNOWN_STEM_REASON` when rejecting an unknown-stem admission request.
3. `./dev.py test tests/unit/test_status_verdict_decisions.py tests/unit/test_verdict_decisions_display.py tests/integration/test_status.py` passes unchanged.
4. `uv run python tests/regress_status_unknown_stem_decisions.py` prints `{"regression_result": "pass"}` and exits 0 on the branch, and prints `{"regression_result": "defect"}` with non-zero exit on merge base.

## Verification
```
./dev.py test tests/unit/test_status_unknown_stem_decisions.py tests/unit/test_status_verdict_decisions.py tests/unit/test_verdict_decisions_display.py tests/integration/test_status.py
```

## Definition of rejected
- Any change that drops `stale` decisions for known stems (such as `"hold changed"` or lifecycle-mismatch stale decisions) or stemless `rejected` decisions.
- Any change that stops `clutch/control.py` from journaling the `control_decision` signal itself.
- A duplicate literal copy of `"name a journaled stem or an existing ticket.md"` in `clutch/status.py` instead of importing `UNKNOWN_STEM_REASON` from `clutch.control`.
- Any edit to files outside `## Scope fence`.

## Time budget
- expected: 8m
- stuck: 16m

## Regression
```
uv run python tests/regress_status_unknown_stem_decisions.py
```
- carries: tests/regress_status_unknown_stem_decisions.py
