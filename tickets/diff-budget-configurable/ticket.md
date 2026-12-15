---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- none

## Context
- clutch/stages.py::DiffBudgetGate
- clutch/stages.py::Evidence
- clutch/stages.py::gather_safety_evidence
- clutch/config.py::Review
- clutch/docs/host-contract.md#Host contract
- config.yaml
- tests/integration/test_host_contract.py

## Goal / Why
A host sets `review.diff_budget_inserted` in `config.yaml` to change the inserted-line cap that the `diff_budget` gate enforces, and this repo's `config.yaml` sets it to 4000. When the key is unset the gate keeps the existing engine default, so other hosts see no change.

Why: the cap is hardcoded (`DIFF_BUDGET_INSERTED = 1_500`) and a host cannot move it, and 1,500 is about a fifth of what the 400,000-character review prompt bound (`RENDER_BOUND_CHARS`) admits. A host's greenfield UI tickets of 4,350 and 5,468 inserted lines passed every verification on `gpt-6.1-sol` in about 20 minutes and were rejected only by `diff_budget`, then spent rework calls on automatic splits (owner report, 2026-12-15). The value is operator policy, so it lives in `config.yaml` (owner decision, 2026-12-15).

## Boundary contract
### Review diff budget setting
- disposition: extend
- owner: clutch/config.py::Review
- consumers: `clutch/stages.py::gather_safety_evidence` (the production `Evidence` builder), `DiffBudgetGate`, the host-contract schema table
- observable change: `DIFF_BUDGET_INSERTED` moves unchanged from `clutch/stages.py` into `clutch/config.py` (its single owner; `clutch/stages.py` imports it, so existing `stages.DIFF_BUDGET_INSERTED` readers still resolve). `Review` gains `diff_budget_inserted: PositiveInt = DIFF_BUDGET_INSERTED` (`PositiveInt` from pydantic). `Evidence` gains `diff_budget: int = DIFF_BUDGET_INSERTED`, set from `ctx.config.review.diff_budget_inserted` where `gather_safety_evidence` builds it. `DiffBudgetGate` compares `inserted_lines` to `artifact.diff_budget`, and its finding message reads `diff is N inserted lines, over the budget of B lines` with B that evidence value. This repo's `config.yaml` gains `review: diff_budget_inserted: 4000`.
- compatibility: a config without the key behaves exactly as before and the message text for the default is unchanged; the key is optional, so existing `config.yaml` files stay valid; zero and negative values are refused by config validation
- acceptance: criteria 1-4
- tests: `tests/unit/test_diff_budget_config.py`, `tests/integration/test_host_contract.py`
- post-merge source of truth: clutch/config.py for the default, `config.yaml` for this repo's value

## Scope in / Scope out
Scope in:
- Move the constant, add the config key, the `Evidence` field and the gate change described above.
- Add `diff_budget_inserted: 4000` under `review:` in `config.yaml`, with a one-line comment that the review prompt bound is `RENDER_BOUND_CHARS`.
- In `clutch/docs/host-contract.md`, add `diff_budget_inserted: <engine default>` to the `Review` defaults line (as the schema table's existing form requires) and one sentence under the gate text: the cap keeps the rendered review prompt within its bound, so raise it only for hosts whose reviewers handle larger diffs.
- In `docs/how-clutch-works.md`, change the `diff_budget` row to say the limit is `review.diff_budget_inserted`, default as in the engine constant.
- Create `tests/unit/test_diff_budget_config.py`. Its tests pass every number they need explicitly (to `Evidence`, to `Review(...)`, to a built config) and compare defaults only against the `DIFF_BUDGET_INSERTED` constant; they may load `config.yaml` to prove it validates, but never assert a value in it or any literal that a config edit could change.

Scope out:
- No existing test is edited: `test_closed_sets.py` and `test_stages.py` keep their current expectations because the engine default is unchanged.
- The review prompt, its bound and `RenderOverBound` are untouched; a diff near the bound still fails there with its own finding.
- No per-kind or per-surface budgets; no change to `drain.py` diff_budget handling or the gate-code vocabulary.

## Scope fence
- clutch/config.py
- clutch/stages.py
- config.yaml
- clutch/docs/host-contract.md
- docs/how-clutch-works.md
- tests/unit/test_diff_budget_config.py

## Acceptance criteria
1. With `review.diff_budget_inserted` unset, `Review().diff_budget_inserted == DIFF_BUDGET_INSERTED`, not a different or separately written value; checked by `tests/unit/test_diff_budget_config.py`.
2. For any budget B passed explicitly, `Evidence(diff_budget=B, inserted_lines=B)` passes the gate and `inserted_lines=B + 1` fails with `diff is <B+1> inserted lines, over the budget of <B> lines`, not the engine default; checked by `tests/unit/test_diff_budget_config.py` with at least two distinct B values.
3. A config with `diff_budget_inserted: 0` or `-1` is refused by validation, not accepted as unlimited; checked by `tests/unit/test_diff_budget_config.py`.
4. `gather_safety_evidence` copies the configured value into `Evidence.diff_budget`, using a built config whose value differs from the default, so a host setting reaches the gate; checked by `tests/unit/test_diff_budget_config.py`, and the host-contract schema table still matches the config model; checked by `tests/integration/test_host_contract.py`.

## Verification
```
./dev.py test tests/unit/test_diff_budget_config.py tests/integration/test_host_contract.py tests/integration/test_closed_sets.py tests/integration/test_gates.py tests/integration/test_stages.py tests/unit/test_help.py
```

## Definition of rejected
- Any test asserts a value from `config.yaml`, or a literal budget that editing the config would change (loading it to prove it is valid is fine).
- A second hardcoded copy of the default appears beside `DIFF_BUDGET_INSERTED`.
- The key accepts zero or a negative number.
- The engine default changes.

## Time budget
- expected: 15m
- stuck: 30m
