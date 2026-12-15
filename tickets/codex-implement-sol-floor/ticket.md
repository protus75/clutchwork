---
state: confirmed
source: human
priority: P1
kind: chore
---

## Depends on
- none

## Context
- config.yaml
- docs/how-clutch-works.md#6.4 Caps and escalation
- clutch/config.py
- tests/config_helpers.py
- tests/integration/test_repo_requisition_sonnet.py

## Goal / Why
Every `implement` routing row in `config.yaml` (tiers low, medium, high, max) pins codex to `gpt-6.1-sol`, e.g. `{tier: medium, surface: implement, candidates: [{provider: codex, model: gpt-6.1-sol}]}`. No implement run uses `gpt-6-luna`, `gpt-6.1-terra` or `gpt-6-astra`.

Why: owner decision 2026-12-14. Weaker gpt models fail and cause ticket splits, and astra is not to run on code. With every tier on the same Implement model, the escalation rule in docs/how-clutch-works.md section 6.4 (next higher tier whose Implement model differs, else one effort level higher) finds no differing tier, so a failing ticket gets one effort bump and then, at the top rung, goes to the Reject queue, which forces a ticket split instead of a model change.

## Boundary contract
### Instance routing config
- disposition: extend
- owner: config.yaml (`routing` rows with `surface: implement`)
- consumers: the router in `clutch/config.py` and every Implement dispatch; the escalation rung rule
- observable change: the four `implement` rows each carry `model: gpt-6.1-sol` on their codex candidate; `providers[].models_by_tier` for codex is unchanged, because claude and antigravity rows, author and review routing, and codex's other uses stay as they are
- compatibility: the `model` key on a routing candidate is already valid config; only the resolved Implement model changes
- acceptance: criteria 1-2
- tests: `tests/integration/test_config_implement_sol.py`, `tests/integration/test_repo_requisition_sonnet.py`
- post-merge source of truth: config.yaml

## Scope in / Scope out
Scope in:
- Edit the four `surface: implement` rows in `config.yaml`.
- Create `tests/integration/test_config_implement_sol.py`, which reads `config.yaml` through a `Path(__file__)` anchor and the production config loader and covers criteria 1-2.
- In `tests/integration/test_repo_requisition_sonnet.py`, change the `implement` expectations for tiers low, medium and max (lines 28, 29 and 31: `gpt-6-luna`, `gpt-6.1-terra`, `gpt-6-astra`) to `gpt-6.1-sol`. Leave its `review` and `requisition_review` rows as they are.

Scope out:
- `models_by_tier`, concurrency, claude review/author rows, the `config init` suggested output and any other provider stay as they are.
- No change to the escalation algorithm; this relies on it as documented.

## Scope fence
- config.yaml
- tests/integration/test_config_implement_sol.py
- tests/integration/test_repo_requisition_sonnet.py

## Acceptance criteria
1. Loading `config.yaml` resolves every `implement` route at tiers low, medium, high and max to provider `codex` with model `gpt-6.1-sol`, not `gpt-6-luna`, `gpt-6.1-terra` or `gpt-6-astra`; checked by `tests/integration/test_config_implement_sol.py`.
2. The `author`, `review` and `requisition_review` routes are unchanged from main (claude models as before); checked by `tests/integration/test_config_implement_sol.py`.

## Verification
```
./dev.py test tests/integration/test_config_implement_sol.py tests/integration/test_repo_requisition_sonnet.py
```

## Definition of rejected
- Any implement route resolves to a model other than `gpt-6.1-sol`.
- A non-implement route or a provider's `models_by_tier` changes.

## Time budget
- expected: 5m
- stuck: 10m