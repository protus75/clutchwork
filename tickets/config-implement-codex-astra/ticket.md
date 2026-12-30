---
state: confirmed
source: human
priority: P0
kind: chore
---

## Depends on
- none

## Context
- config.yaml
- clutch/providers.py::resolve
- tests/integration/test_repository_config_valid.py
- tests/integration/test_repo_config_parallel.py

## Goal / Why
Every `implement` routing row in `config.yaml` (tiers `low`, `medium`, `high`, `max`) routes to `codex` model `gpt-6.3-astra` instead of `gpt-6.2-sol`, and the header comment at the top of `config.yaml` reflects `IMPLEMENT pins codex astra` instead of `IMPLEMENT pins codex sol`.

Why: owner decision to run `implement` on `codex` `gpt-6.3-astra` at all tiers while keeping `author`, `review`, `requisition_review`, and `providers[].models_by_tier` unchanged.

## Boundary contract
### Instance routing config
- disposition: extend
- owner: config.yaml
- consumers: `clutch/providers.py::resolve` / `candidates`, every Implement stage dispatch, and `tests/integration/test_repository_config_valid.py`
- observable change: the four `surface: implement` rows (`low`, `medium`, `high`, `max`) in `config.yaml` set `model: gpt-6.3-astra` on their `codex` candidate instead of `gpt-6.2-sol`, and the header comment on line 2 says `IMPLEMENT pins codex astra` instead of `IMPLEMENT pins codex sol`; all other routes (`author`, `review`, `requisition_review`) and `providers[].models_by_tier` stay unchanged
- compatibility: `gpt-6.3-astra` is already a valid `codex` model and candidate `model` pinning is existing config syntax; only the resolved Implement model changes
- acceptance: criteria 1-3
- tests: `tests/integration/test_repository_config_valid.py`, `tests/integration/test_repo_config_parallel.py` (config validity tests; no standing value-pinning test is added per `config-tests-validate-not-pin`)
- post-merge source of truth: config.yaml

## Scope in / Scope out
Scope in:
- In `config.yaml`, update the four `surface: implement` rows (`tier: low`, `tier: medium`, `tier: high`, `tier: max`) from `model: gpt-6.2-sol` to `model: gpt-6.3-astra`.
- In `config.yaml`, update line 2 of the top header comment from `IMPLEMENT pins codex sol` to `IMPLEMENT pins codex astra`.

Scope out:
- All other lines in `config.yaml` (`providers[].models_by_tier`, `limits`, `author`/`review`/`requisition_review` routing rows, `scheduler`, `release`, `review`, `drain`, `caps`, `engine_plane_safety_inventory`, `meta`, `retro`) stay unchanged.
- No standing test pinning `gpt-6.3-astra` is added (config tests validate structure and resolution rather than pinning model values, per `config-tests-validate-not-pin`).
- No engine code or documentation files change.

## Scope fence
- config.yaml

## Acceptance criteria
1. Loading `config.yaml` resolves every `implement` route at tiers `low`, `medium`, `high`, and `max` to provider `codex` with model `gpt-6.3-astra` (not `gpt-6.2-sol`), while `author`, `review`, and `requisition_review` routes and `providers[].models_by_tier` remain unchanged; checked by `config.yaml` and the `uv run python -c` check in `## Verification`.
2. Line 2 of `config.yaml` states `IMPLEMENT pins codex astra` rather than `IMPLEMENT pins codex sol`; checked by `config.yaml` and the `uv run python -c` check in `## Verification`.
3. `config.yaml` loads cleanly with no schema, reference, placeholder, panel, judge, or parallel-concurrency problems; checked by `./dev.py test tests/integration/test_repository_config_valid.py tests/integration/test_repo_config_parallel.py`.

## Verification
```
./dev.py test tests/integration/test_repository_config_valid.py tests/integration/test_repo_config_parallel.py
uv run python -c "from pathlib import Path; from clutch.config import load_config; from clutch.providers import resolve; text = Path('config.yaml').read_text(); assert 'IMPLEMENT pins codex astra' in text.splitlines()[1] and 'IMPLEMENT pins codex sol' not in text; cfg = load_config(Path('config.yaml'), cwd=Path('.')); assert all((s.provider.name, s.model) == ('codex', 'gpt-6.3-astra') for t in ('low', 'medium', 'high', 'max') for s in (resolve(cfg, t, 'implement'),))"
```

## Definition of rejected
- Any `implement` route at `low`, `medium`, `high`, or `max` resolves to a provider or model other than `codex` / `gpt-6.3-astra`.
- The top comment of `config.yaml` still says `IMPLEMENT pins codex sol`.
- Any non-`implement` route, `providers[].models_by_tier`, or other setting in `config.yaml` changes.
- A value-pinning test is added to `tests/`.

## Time budget
- expected: 3m
- stuck: 6m
