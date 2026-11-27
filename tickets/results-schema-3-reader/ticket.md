---
state: confirmed
source: human
priority: P0
kind: chore
---

## Depends on
- none

## Context
- clutch/testreport.py
- clutch/stages.py
- tests/integration/test_testreport.py
- tests/unit/test_testreport_reader.py
- docs/how-clutch-works.md#12. Host projects
- clutch/docs/host-contract.md#Python host test setup

## Goal / Why
Check reads a candidate's `results` file with the running engine's `read_results`, which is main's code, not the candidate's. `soft-hard-test-time-budget` moves the writer to schema 3 (adds `elapsed`), so main's schema-2-only reader rejects its results with "Missing or invalid results file" and it can never pass Check (2026-11-26, attempts 0 and 1, `premise_failed`). The same skew was fixed once before by `results-schema-2-reader`. After this change `read_results` also accepts schema 3, so the writer change can land next. The writer stays on schema 2. Accepting both versions is deliberate and lasts one merge: `soft-hard-test-time-budget` drops schema 2.

## Boundary contract

### Test results schema (`clutch.testreport`)
- disposition: extend
- owner: clutch/testreport.py
- consumers: clutch/stages.py (`_check_host_results`)
- observable change: `read_results` accepts `schema_version` 2 with exactly the keys `{schema_version, tests, seconds}`, or `schema_version` 3 with exactly `{schema_version, tests, seconds, elapsed}`. For schema 3, `elapsed` must be a finite float `>= 0` (not a bool or int). It returns the same `Results` for both; `elapsed` is validated and not stored. Any other version is refused.
- compatibility: additive and temporary; the writer still emits schema 2, and `soft-hard-test-time-budget` removes schema 2 acceptance in its own change.
- acceptance: a valid schema-3 document is accepted; schema 3 without `elapsed`, or with a negative, `NaN`, infinite, bool or int `elapsed`, is refused with `ResultsInvalid`.
- tests: `tests/unit/test_testreport_reader.py` and `tests/integration/test_testreport.py`.
- post-merge source of truth: clutch/testreport.py

## Scope in / Scope out
- In: `clutch/testreport.py` `read_results` accepts schema 2 or schema 3 as in the boundary contract. The `Results` dataclass and the writer (`pytest_sessionfinish`) are unchanged.
- In: `tests/unit/test_testreport_reader.py`: a valid schema-3 document returns the same `Results` as its schema-2 equivalent; schema 3 without `elapsed`, with negative, `NaN`, `inf`, bool or int `elapsed`, and schema 3 with an extra key are refused; `schema_version` 4 stays refused. The existing `schema_version: 3` entry (no `elapsed`) stays in the invalid cases as the missing-`elapsed` case; the valid schema-3 document is a new one with `"elapsed": 0.5`.
- In: `tests/integration/test_testreport.py`: no edit is forced; its schema-3 entry has no `elapsed` and stays invalid, and the writer test stays on schema 2.
- In: `docs/how-clutch-works.md` section 12 and `clutch/docs/host-contract.md` `## Python host test setup`: say the reader accepts schema 2 and 3 and the plugin still writes schema 2.
- Out: the writer, the `Results` shape, `clutch/stages.py`, and every time-budget behavior (all `soft-hard-test-time-budget`).

## Scope fence
- clutch/testreport.py
- tests/unit/test_testreport_reader.py
- tests/integration/test_testreport.py
- docs/how-clutch-works.md
- clutch/docs/host-contract.md

## Acceptance criteria
1. `./dev.py test tests/unit/test_testreport_reader.py` exits 0; it fails if a valid schema-3 document is refused or if a missing, negative, `NaN`, infinite, bool or int `elapsed` is accepted.
2. The plugin still writes `schema_version: 2`; `./dev.py test tests/integration/test_testreport.py` exits 0 with its writer test unchanged.
3. `./dev.py test` exits 0.

## Verification
```
./dev.py test tests/unit/test_testreport_reader.py tests/integration/test_testreport.py
./dev.py test
```

## Definition of rejected
- the writer emits schema 3;
- `read_results` returns anything other than the existing `Results` shape;
- a schema-3 document with a missing or invalid `elapsed` is accepted;
- schema 1 becomes readable.

## Runs before
- soft-hard-test-time-budget

## Time budget
- expected: 15m
- stuck: 30m
