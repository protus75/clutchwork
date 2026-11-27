---
state: confirmed
source: human
priority: P2
kind: chore
---

## Depends on
none

## Context
- config.yaml
- clutch/config.py::MechanicalCheck
- clutch/stages.py::_check_host_results
- tests/unit/test_check_time_budget.py
- docs/how-clutch-works.md#5.4 Host checks

## Goal / Why
Apply the same suite-level timing policy to the integration Check entry as the unit entry. Today the integration entry reports the first pytest session's elapsed time but has neither a soft budget nor a hard budget. A passing integration run may take up to 120 seconds, with a Suggestion Box entry when it exceeds 60 seconds. A run over 120 seconds fails Check and identifies the slowest recorded tests.

## Boundary contract
### Host mechanical check configuration
- disposition: extend
- owner: config.yaml
- consumers: clutch/config.py::MechanicalCheck and the ticket Check stage
- observable change: the integration entry sets soft_budget_seconds to 60 and hard_budget_seconds to 120
- compatibility: the integration command, results path, trigger and severity stay the same, and the unit entry keeps its existing budgets
- acceptance: the integration entry loads with both budgets and its existing results file
- tests: inspect config.yaml and run the existing test_check_time_budget.py suite
- post-merge source of truth: config.yaml

### Check stage suite timing
- disposition: reuse
- owner: clutch/stages.py
- consumers: ticket Check verdict, findings and Suggestion Box
- observable change: the existing timing path applies to the configured integration entry using its first pytest session elapsed time
- compatibility: test failures, retries, flake handling, standalone pytest and release roadmap commands keep their existing behavior
- acceptance: a passing run at exactly the soft threshold produces no suggestion, a passing run above it through the hard threshold produces one deduplicated suggestion, and a run above the hard threshold adds a failing finding
- tests: tests/unit/test_check_time_budget.py covers the shared threshold and suggestion behavior with fake elapsed values
- post-merge source of truth: clutch/stages.py

## Scope in / Scope out
Add the two budget fields to the integration entry in config.yaml. Update section 5.4 of docs/how-clutch-works.md to describe the two suite budgets for this checkout and their effect in Check. The shipped host setup example remains a generic profile with optional budgets. Engine code, pytest timeouts, the release gate, merge safety commands and test performance tuning are outside scope.

## Scope fence
- config.yaml
- docs/how-clutch-works.md

## Acceptance criteria
1. In `config.yaml`, the integration mechanical entry sets `soft_budget_seconds: 60` and `hard_budget_seconds: 120` alongside its existing results path. The same two values remain set on the unit entry.
2. `./dev.py test tests/unit/test_check_time_budget.py` passes. The shared behavior tests distinguish a passing run at the soft threshold, a passing run at the hard threshold with a deduplicated suggestion, and a timing failure above the hard threshold. A failing run between thresholds remains a failure.
3. `docs/how-clutch-works.md#5.4 Host checks` documents the 60-second soft and 120-second hard budgets for both suite entries and identifies Check as the enforcement point.

## Verification
```
./dev.py test tests/unit/test_check_time_budget.py
```

## Definition of rejected
Reject a change that introduces a new timing mechanism, changes either suite's pytest command, or applies these budgets to the release gate.

## Time budget
- expected: 5m
- stuck: 10m
