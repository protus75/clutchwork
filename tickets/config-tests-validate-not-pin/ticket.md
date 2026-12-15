---
state: confirmed
source: human
priority: P1
kind: chore
---

## Depends on
- none

## Context
- tests/integration/test_config_implement_sol.py
- clutch/config.py::load_config
- clutch/config.py::_check_references
- clutch/providers.py::candidates
- clutch/providers.py::_candidate
- clutch/providers.py::PLACEHOLDER
- clutch/providers.py::panel_slots_finding
- clutch/providers.py::judge_independence_finding
- config.yaml

## Goal / Why
The repository `config.yaml` is covered by a validity test, `tests/integration/test_repository_config_valid.py`, that fails on a bad key, a bad value or a bad combination and passes on any valid edit. It asserts no model, provider, tier, route or number that appears in the file, and it replaces `tests/integration/test_config_implement_sol.py`, which hardcodes every route's provider and model.

Why: changing a model or a limit in `config.yaml` to another valid value fails the old test (owner rule, repeated: tests never pin config values; they fail only when the config is invalid). The test still reads `config.yaml`, because proving the real file is valid is the point.

## Boundary contract
none
- reason: tests encoding an existing contract; the existing loader, reference checks and resolution functions define validity, and no production code, config or format changes.

## Scope in / Scope out
Scope in:
- Create `tests/integration/test_repository_config_valid.py`. It loads the repository `config.yaml` through `load_config` (which already refuses unknown keys, wrong types, explicit nulls and dangling references with `ConfigError`) and then, in a named helper `config_problems(config)` returning a list of problem strings, checks combinations through the existing pure owners only: `routing` is non-empty; every `routing` row's candidates resolve through `candidates(...)` without `ProviderSetupError` (no placeholder left); `panel_slots_finding(config)` is `None`; `judge_independence_finding(config)` is `None`. The test asserts `config_problems(real_config) == []`.
- The same file proves each class is caught. Every bad case starts from the loaded repository file's YAML mapping, edits one thing, writes the result under `tmp_path`, and calls `load_config`. The observation per case: an unknown key, a non-positive provider concurrency, and a route naming a provider not in `providers` (the name is a generated string such as `"no-such-provider"` plus a uuid, never a configured name) each raise `ConfigError`; a candidate model set to the `PLACEHOLDER` constant imported from `clutch.providers` (never a literal), a review panel of size greater than 1 whose candidates are all single-concurrency providers (the case `panel_slots_finding` reports), and an empty `routing` list each make `config_problems(loaded)` return a non-empty list.
- Delete `tests/integration/test_config_implement_sol.py`.

Scope out:
- `config.yaml`, `clutch/config.py`, `clutch/providers.py` and `clutch/doctor.py` are unchanged; the doctor's inline parallel-concurrency check is not duplicated here.
- Other tests that read `config.yaml` are not swept here.

## Scope fence
- tests/integration/test_config_implement_sol.py
- tests/integration/test_repository_config_valid.py

## Acceptance criteria
1. `config_problems(load_config(config.yaml))` returns `[]` for the repository file, and the test file contains no model, provider, tier or surface name literal and no number copied from `config.yaml`; checked by `tests/integration/test_repository_config_valid.py` and by inspection in review.
2. Each bad-config case in Scope in is rejected with its stated observation: `ConfigError` for the unknown key, non-positive concurrency and unknown provider reference, and a non-empty `config_problems` result for the placeholder model, single-concurrency panel and empty routing, not accepted; checked by `tests/integration/test_repository_config_valid.py`.
3. A valid altered copy (a different model name taken from another configured route, written to `tmp_path` and loaded through `load_config`) yields `config_problems(altered) == []`, so no expectation depends on a file value; checked by `tests/integration/test_repository_config_valid.py`.
4. `tests/integration/test_config_implement_sol.py` no longer exists; checked by `tests/integration/test_repository_config_valid.py` asserting that file's path is absent next to itself.

## Verification
```
./dev.py test tests/integration/test_repository_config_valid.py
```

## Definition of rejected
- Any test asserts a provider, model, tier or numeric value read from `config.yaml`.
- A bad-config case passes unflagged, or the check passes when `routing` is empty.
- The value-pinning test remains.

## Time budget
- expected: 12m
- stuck: 24m
