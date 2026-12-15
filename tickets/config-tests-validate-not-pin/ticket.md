---
state: draft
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
- clutch/providers.py::panel_slots_finding
- clutch/doctor.py
- config.yaml

## Goal / Why
The repository `config.yaml` is covered by a validity test, `tests/integration/test_repository_config_valid.py`, that fails on a bad key, a bad value or a bad combination and passes on any valid edit. It asserts no model, provider, tier, route or number that appears in the file, and it replaces `tests/integration/test_config_implement_sol.py`, which hardcodes every route's provider and model.

Why: changing a model or a limit in `config.yaml` to another valid value fails the old test (owner rule, repeated: tests never pin config values; they fail only when the config is invalid). The test still reads `config.yaml`, because proving the real file is valid is the point.

## Boundary contract
none
- reason: tests encoding an existing contract; the existing loader, reference checks and resolution functions define validity, and no production code, config or format changes.

## Scope in / Scope out
Scope in:
- Create `tests/integration/test_repository_config_valid.py`. It loads the repository `config.yaml` through `load_config` (which already refuses unknown keys, wrong types, explicit nulls and dangling references) and then, in a named helper `config_problems(config)` returning a list of problem strings, checks combinations through existing owners: every `routing` row's candidates resolve through `candidates(...)` without `ProviderSetupError` (no placeholder left), `panel_slots_finding(config)` is `None`, and every check `clutch/doctor.py` already exposes as a pure function over a loaded config (parallel provider concurrency against `scheduler.parallel.max_runs`, graphics judge independence) reports no problem. The test asserts `config_problems(real_config) == []`.
- The same file proves the helper catches each class, using copies of the loaded config built in the test with `model_copy(update=...)` or a `model_dump` edit re-validated: an unknown key is refused by `load_config` from a temp file under `tmp_path`; a non-positive provider concurrency; a route naming a provider not in `providers`; a candidate model set to the placeholder; a panel larger than its candidates; and an empty `routing` list, each yielding a problem or `ConfigError`, never a pass.
- Delete `tests/integration/test_config_implement_sol.py`.

Scope out:
- `config.yaml`, `clutch/config.py`, `clutch/providers.py` and `clutch/doctor.py` are unchanged; a doctor check that needs I/O or a process is not called.
- Other tests that read `config.yaml` are not swept here.

## Scope fence
- tests/integration/test_config_implement_sol.py
- tests/integration/test_repository_config_valid.py

## Acceptance criteria
1. `config_problems(load_config(config.yaml))` returns `[]` for the repository file, and the test file contains no model, provider, tier or surface name literal and no number copied from `config.yaml`; checked by `tests/integration/test_repository_config_valid.py` and by inspection in review.
2. Each bad-config case listed in Scope in (unknown key, non-positive concurrency, unknown provider reference, placeholder model, oversized panel, empty routing) is rejected, with a problem string or `ConfigError`, not accepted; checked by `tests/integration/test_repository_config_valid.py`.
3. Editing the repository `config.yaml` to another valid model, tier route or concurrency leaves the test green, because no expectation depends on a file value; checked by `tests/integration/test_repository_config_valid.py` building a valid altered copy from the loaded config and asserting `config_problems(altered) == []`.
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
