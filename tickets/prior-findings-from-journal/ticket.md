---
state: confirmed
source: box:suggestion
priority: P1
kind: feature
agent_tier: medium
agent_effort: medium
---

## Depends on
none

## Context
- clutch/stages.py::_prior_findings
- clutch/stages.py::prior_attempts
- tests/unit/test_invoice_tolerant_reader.py::test_readers

## Goal / Why
After the lift-retire merge nothing writes `tickets/<stem>/review.md` or `checks.json` to main, but `_prior_findings` in `clutch/stages.py` still reads them from `ctx.repo`. So a retry after a `gate_failed` Check or Review gets an empty findings list and shows only `no findings artifact`. The attempt cannot clear findings it never sees, and it repeats the same failure (Suggestion Box box-001222, filed by the lift-retire ticket).

The `check_invoice` and `review_record` signals are already journaled per attempt, and `clutch/triage.py` reads them the same way when attributing an escape. When this ticket is done, `_prior_findings` takes the terminal attempt's findings from those signals in the journal history that `prior_attempts` already folds. A retry after a `gate_failed` Check or Review then renders that attempt's finding codes in the prior-attempts block, with no file on main.

The harvest and conflict-rerun reads in `prior_attempts` (`harvest.json`, `run.md`, `prior.diff`) are outside this ticket and keep their current behavior.

## Boundary contract
### Prior-attempt findings source
- disposition: replace
- owner: clutch/stages.py
- consumers: prior_attempts and the Implement and Rework prompt renderers that call it
- observable change: findings for a `gate_failed` terminal at `check` or `review` come from the journaled `check_invoice` or `review_record` signal for that attempt, not from `review.md` or `checks.json` under `ctx.repo`. A missing signal yields an empty list.
- compatibility: restores the findings block that worked before lift-retire. The rendered line format and the `no findings artifact` fallback are unchanged. The old file reads are removed in the same change, with no dual path, and every call site is updated.
- acceptance: a journal-only retry renders the finding codes, and a repo file with different findings is ignored
- tests: a new unit test file plus the existing `_prior_findings` callers updated to the new input
- post-merge source of truth: clutch/stages.py

## Scope in / Scope out
Scope in:
- Change `_prior_findings` in `clutch/stages.py` to take the journal history and the terminal attempt number instead of reading `ctx.repo`. For `stage == "review"` it reads the `review_record` signal for that attempt and returns its findings. For `stage == "check"` it reads the `check_invoice` signal and returns the findings of reports whose verdict is `fail`, using `read_invoice` as `clutch/triage.py` does. Read the signal emission sites first to confirm the body shape.
- Update the call in `prior_attempts` to pass the history it already has and `attempt`.
- Update the existing callers of `_prior_findings` to the new signature. Only that call site and its setup change in `tests/integration/test_host_mechanical.py`, `tests/integration/test_stages.py` and `tests/unit/test_invoice_tolerant_reader.py`. Their assertions on the returned codes stay.
- Add a new test file for the behavior.

Scope out: the `harvest.json`, `run.md`, `prior.diff` and conflict-rerun approval-findings reads in `prior_attempts`, the signal writers, and the journal schema.

## Scope fence
- clutch/stages.py
- tests/unit/test_stages_prior_findings_journal.py
- tests/unit/test_invoice_tolerant_reader.py
- tests/integration/test_host_mechanical.py
- tests/integration/test_stages.py

## Acceptance criteria
1. With a journal holding a `gate_failed` terminal at `check` and a `check_invoice` signal whose failing report carries code `scope_fence`, and no `checks.json` on disk, `prior_attempts` output contains `[scope_fence]`, not `no findings artifact`; checked by `./dev.py test tests/unit/test_stages_prior_findings_journal.py`.
2. The same holds for a `gate_failed` terminal at `review` with a `review_record` signal: the finding code appears in the prior-attempts block, and an empty list is not returned; checked by `./dev.py test tests/unit/test_stages_prior_findings_journal.py`.
3. A `review.md` or `checks.json` on disk carrying a different finding code does not appear in the output, so the repo files are not read; checked by `./dev.py test tests/unit/test_stages_prior_findings_journal.py`.
4. A signal from a different attempt number or a different stem is not used; the result is `[]`, not that signal's findings; checked by `./dev.py test tests/unit/test_stages_prior_findings_journal.py`.
5. Existing callers still return their expected codes (`["scope_fence"]`, `["verification"]`, and the `invoice.reports[1].findings` comparison); checked by `./dev.py test tests/unit/test_invoice_tolerant_reader.py tests/integration/test_host_mechanical.py tests/integration/test_stages.py`.

## Verification
```
./dev.py test tests/unit/test_stages_prior_findings_journal.py tests/unit/test_invoice_tolerant_reader.py tests/integration/test_host_mechanical.py tests/integration/test_stages.py
```

## Definition of rejected
The branch is rejected if `_prior_findings` still reads `review.md` or `checks.json` from the repo, if a file fallback is kept beside the journal read, or if the change touches the harvest or conflict-rerun reads.

## Time budget
- expected: 12m
- stuck: 24m
