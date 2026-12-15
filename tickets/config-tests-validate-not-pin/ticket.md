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
- clutch/providers.py::resolve
- clutch/config.py::load_config
- config.yaml

## Goal / Why
`tests/integration/test_config_implement_sol.py` proves the repository `config.yaml` is valid and routable, and no longer asserts which provider or model any route names. Editing a model, tier or provider in `config.yaml` to another valid value fails no test; only an invalid config fails.

Why: the test merged with `codex-implement-sol-floor` hardcodes every route's provider and model (`gpt-6.1-sol`, `claude-opus-5-5`, and so on), so an operator's normal config change breaks it (owner rule, repeated: tests never pin config values; they fail only on a bad value). Reading `config.yaml` in a test is fine; asserting what it says is not.

## Boundary contract
none
- reason: tests encoding an existing contract; the test changes from pinning values to checking validity and no production code, config or format changes.

## Scope in / Scope out
Scope in:
- Rewrite `test_repository_routes` in `tests/integration/test_config_implement_sol.py` so that, with the repository `config.yaml` loaded through `load_config`, it enumerates every tier and surface pair present in the loaded `routing` rows (read from the config, not typed in the test) and asserts `resolve` returns a served route with a non-empty provider name that is one of `config.providers` and a non-empty model, never a specific name.
- Rename the file to `tests/integration/test_repository_config_routes.py` with `git mv` semantics (create the new file, delete the old one); the old name encodes a value.

Scope out:
- `config.yaml`, `clutch/providers.py` and `clutch/config.py` are unchanged.
- Other tests that read `config.yaml` are not swept here.

## Scope fence
- tests/integration/test_config_implement_sol.py
- tests/integration/test_repository_config_routes.py

## Acceptance criteria
1. `tests/integration/test_repository_config_routes.py` contains no model or provider name literal (no `gpt-`, `claude-`, `codex`, `claude` string) and no tier or surface list typed in the test; checked by `tests/integration/test_repository_config_routes.py` itself passing on the current `config.yaml` and by direct inspection in review.
2. Pointing the loaded config at a route whose provider is not among `config.providers`, built in the test from a copy of the loaded config, makes the check fail, not pass vacuously; checked by `tests/integration/test_repository_config_routes.py`.
3. The old file `tests/integration/test_config_implement_sol.py` no longer exists, so no value-pinning test remains for the sol routes; checked by `./dev.py test tests/integration/test_repository_config_routes.py`.

## Verification
```
./dev.py test tests/integration/test_repository_config_routes.py
```

## Definition of rejected
- Any test asserts a provider, model or tier name from `config.yaml`.
- A test that passes when the routing list is empty.

## Time budget
- expected: 5m
- stuck: 10m
