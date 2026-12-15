---
state: draft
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
- tests/integration/test_host_contract.py

## Goal / Why
A host sets `review.diff_budget_inserted` in `config.yaml` to change the inserted-line cap that the `diff_budget` gate enforces. When it is unset the cap stays 1,500, so no existing host changes behavior.

Why: the cap is hardcoded (`DIFF_BUDGET_INSERTED = 1_500`) and a host cannot move it. A host's greenfield UI tickets of 4,350 and 5,468 inserted lines passed every verification (101/101 and 85/85 tests) on `gpt-6.1-sol` in about 20 minutes and were rejected only by `diff_budget`, then spent rework calls on automatic splits (owner report, 2026-12-15). The cap exists so the review prompt fits its bound, so a host that raises it owns that trade-off; the ticket `review-reads-large-diff-from-worktree` removes the trade-off.

## Boundary contract
### Review diff budget setting
- disposition: extend
- owner: clutch/config.py::Review
- consumers: `clutch/stages.py::gather_safety_evidence` (the production `Evidence` builder), `DiffBudgetGate`, the host-contract schema table
- observable change: `DIFF_BUDGET_INSERTED = 1_500` moves from `clutch/stages.py` into `clutch/config.py` (its single owner; `clutch/stages.py` imports it, so `stages.DIFF_BUDGET_INSERTED` still resolves to 1500 for existing readers). `Review` gains `diff_budget_inserted: PositiveInt = DIFF_BUDGET_INSERTED` (`PositiveInt` from pydantic, imported in config). `Evidence` gains `diff_budget: int = DIFF_BUDGET_INSERTED`, set from `ctx.config.review.diff_budget_inserted` where `gather_safety_evidence` builds it. `DiffBudgetGate` compares `inserted_lines` to `artifact.diff_budget`, and its finding message reads `diff is N inserted lines, over the budget of B lines` with B the configured value
- compatibility: a config without the key behaves exactly as before and the finding text for the default is byte-identical; the key is optional, so existing `config.yaml` files stay valid; zero and negative values are refused by config validation
- acceptance: criteria 1-4
- tests: `tests/unit/test_diff_budget_config.py`, `tests/integration/test_host_contract.py`
- post-merge source of truth: clutch/config.py

## Scope in / Scope out
Scope in:
- Move the constant, add the config key, the `Evidence` field and the gate change described above.
- In `clutch/docs/host-contract.md`, add `diff_budget_inserted: 1500` to the `Review` defaults line and one sentence under the gate text: the cap keeps the rendered review prompt within its bound, so raise it only for hosts whose reviewers handle larger diffs.
- In `docs/how-clutch-works.md`, change the `diff_budget` row to say the limit defaults to 1,500 inserted lines and is set by `review.diff_budget_inserted`.
- Create `tests/unit/test_diff_budget_config.py` covering the criteria with in-memory `Evidence`.

Scope out:
- The review prompt, its bound and `RenderOverBound` are untouched; the cause is the `review-reads-large-diff-from-worktree` ticket.
- No per-kind or per-surface budgets and no change to `config.yaml` in this repo.
- Prompt specs, `drain.py` diff_budget handling and the gate-code vocabulary are untouched.

## Scope fence
- clutch/config.py
- clutch/stages.py
- clutch/docs/host-contract.md
- docs/how-clutch-works.md
- tests/unit/test_diff_budget_config.py

## Acceptance criteria
1. With `review.diff_budget_inserted` unset, `Review().diff_budget_inserted` is 1500 and a gate run at 1,501 inserted lines fails with the unchanged message `diff is 1501 inserted lines, over the budget of 1500 lines`, not a different wording; checked by `tests/unit/test_diff_budget_config.py`.
2. `Evidence(diff_budget=5000, inserted_lines=4350)` passes the gate and `inserted_lines=5001` fails with `over the budget of 5000 lines`, not 1500; checked by `tests/unit/test_diff_budget_config.py`.
3. A config with `diff_budget_inserted: 0` or `-1` is refused by validation, not accepted as unlimited; checked by `tests/unit/test_diff_budget_config.py`.
4. `gather_safety_evidence` copies the configured value into `Evidence.diff_budget`, so a host setting reaches the gate; checked by `tests/unit/test_diff_budget_config.py`, and the host-contract schema table still matches the config model; checked by `tests/integration/test_host_contract.py`.

## Verification
```
./dev.py test tests/unit/test_diff_budget_config.py tests/integration/test_host_contract.py tests/integration/test_closed_sets.py tests/integration/test_gates.py tests/unit/test_help.py
```

## Definition of rejected
- The default cap or its message changes for a config without the key.
- A second hardcoded 1500 literal appears beside `DIFF_BUDGET_INSERTED`.
- The key accepts zero or a negative number.

## Time budget
- expected: 15m
- stuck: 30m
