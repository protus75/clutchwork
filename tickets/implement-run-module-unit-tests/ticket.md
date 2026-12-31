---
state: confirmed
source: human
priority: P1
kind: chore
agent_tier: medium
agent_effort: medium
---

## Depends on
- none

## Context
- tests/integration/test_implement_spec_runs.py
- tests/unit/test_specs.py::test_implement_spec_consumer_read

## On-demand
- clutch/specs/implement.md

## Goal / Why
Implement keeps replying `ok` after editing a production module in a way that breaks unit tests outside the ticket's fence that exercise that module, leaving Check to catch the regression only in the next stage (retro/73 finding `box-001237-517af078`). On `retire-host-core-and-file-intake-lift-retire`, attempt 6 added an unrequested pre-rebase outbox-preservation block to `clutch/mergequeue.py::MergeQueue.process`, breaking 4 tests in `tests/unit/test_mergequeue_external_main_move.py`. The diagnosis lesson told Implement to remove the unrequested block, but attempt 7 instead rewrote the same behavior using `status_porcelain`, ran only `## Verification` and 12 targeted mergequeue tests, and replied `ok`, breaking 17 tests in `tests/unit/test_mergequeue_reset_on_incomplete_admit.py`.

When this ticket is done, `clutch/specs/implement.md` step 3 requires Implement to run the unit tests that import or drive each changed production module (or the whole unit suite when that is quicker) before replying `ok`, while leaving integration suites, coverage gates, and base comparisons to Check (narrowing rather than reversing `implement-skips-full-suites`). Step 2 states that when a retry lesson tells Implement to remove unrequested code, Implement follows it by removing the code rather than rewriting the same behavior another way. Frontmatter `version` advances to the next minor above `main`, and tests pin the updated version and both spec rules.

## Boundary contract
### Implement prompt spec steps 2 and 3
- disposition: extend
- owner: clutch/specs/implement.md
- consumers: Implement stage prompt, retry execution, Check handoff
- observable change: step 2 requires removing unrequested code named by a retry lesson rather than rewriting the same behavior another way; step 3 requires running unit tests that import or drive each changed production module (or the whole unit suite when quicker) before replying `ok` while leaving full integration suites, coverage gates, and base comparisons to Check; frontmatter `version` advances to the next minor above `main`
- compatibility: sequential `## Verification` execution, base-commit comparison rules, and Check ownership of integration suites, coverage gates, and base comparisons remain intact; the spec stays within `SPEC_MAX_LINES` and passes `lint_spec`
- acceptance: spec tests fail if either new directive is omitted, if integration suites or coverage gates are pushed onto Implement, or if the version pin lags the bumped spec
- tests: `tests/integration/test_implement_spec_unit_check.py`, `tests/integration/test_implement_spec_runs.py`, and `tests/unit/test_specs.py`
- post-merge source of truth: clutch/specs/implement.md

## Scope in / Scope out
Scope in:
- In `clutch/specs/implement.md` step 2, add a rule stating that when a retry lesson tells Implement to remove unrequested code, Implement removes it rather than rewriting the same behavior another way.
- In `clutch/specs/implement.md` step 3, require running the unit tests that import or drive each changed production module (or the whole unit suite when that is quicker) before replying `ok`, and narrow the Check-handoff sentence so lint and format run only on changed files while integration suites, coverage gates, and base comparisons stay with Check (whose failures come back as retry findings). Preserve all sequential-run and base-commit verification rules in step 3 and keep the file within `SPEC_MAX_LINES`.
- Bump `version` in `clutch/specs/implement.md` frontmatter to the next minor above the version on `main`.
- Update the sole Implement version pin in `tests/unit/test_specs.py::test_implement_spec_consumer_read` to match the bumped minor version.
- Update only the narrowed step 3 Check-handoff string expectation in `tests/integration/test_implement_spec_runs.py` while keeping all other assertions intact.
- Add `tests/integration/test_implement_spec_unit_check.py` verifying that the rendered `## Task` section of `clutch/specs/implement.md` includes both the step 2 remove-not-rewrite retry-lesson rule and the step 3 changed-module unit-test requirement, while still keeping integration suites, coverage gates, and base comparisons with Check.

Scope out:
- Engine Python modules (`clutch/*.py`), Check gates, Diagnose or Review specs, and any Implement spec rules outside steps 2 and 3 and frontmatter `version`.

## Scope fence
- clutch/specs/implement.md
- tests/integration/test_implement_spec_unit_check.py
- tests/integration/test_implement_spec_runs.py
- tests/unit/test_specs.py

## Acceptance criteria
1. `./dev.py test tests/integration/test_implement_spec_unit_check.py` passes and proves the rendered `## Task` section of `clutch/specs/implement.md` requires running unit tests that import or drive each changed production module (or the whole unit suite when quicker) before replying `ok`; the test fails if that requirement is absent or if integration suites or coverage gates are pushed onto Implement.
2. `./dev.py test tests/integration/test_implement_spec_unit_check.py` proves `clutch/specs/implement.md` step 2 instructs Implement to remove unrequested code named by a retry lesson rather than rewriting the same behavior another way; the test fails if that instruction is omitted.
3. `./dev.py test tests/integration/test_implement_spec_runs.py` passes with the narrowed step 3 Check-handoff sentence (leaving integration suites, coverage gates, and base comparisons to Check) while still failing if Check-owned full runs or coverage gates are reintroduced or if Verification and base-commit handoff rules are dropped.
4. `./dev.py test tests/unit/test_specs.py` passes with `lint_spec` clean, line count within `SPEC_MAX_LINES`, and the Implement version pin updated to the next minor above `main`; the test fails if the version pin still holds the pre-bump version.

## Verification
```
./dev.py test tests/integration/test_implement_spec_unit_check.py tests/integration/test_implement_spec_runs.py tests/unit/test_specs.py
```

## Definition of rejected
The branch requires Implement to run integration suites or coverage gates, modifies Implement spec rules outside steps 2 and 3 and frontmatter `version`, drops any existing Verification or base-commit handoff rule, exceeds `SPEC_MAX_LINES`, or edits files outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m
