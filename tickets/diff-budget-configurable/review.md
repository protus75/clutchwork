# Review: approve

The diff moves `DIFF_BUDGET_INSERTED` into `clutch/config.py` unchanged, adds the `Review.diff_budget_inserted: PositiveInt` setting, wires it through `gather_safety_evidence` into `Evidence.diff_budget` and `DiffBudgetGate`, sets 4000 in `config.yaml`, updates both docs, and adds unit tests that pass explicit values for all four acceptance criteria without pinning a config value or changing the engine default.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "4b608ca5b2c05237c5cb876f3927ae7edfdea4da",
  "stem": "diff-budget-configurable",
  "reviewed_sha": "4b608ca5b2c05237c5cb876f3927ae7edfdea4da",
  "summary": "The diff moves `DIFF_BUDGET_INSERTED` into `clutch/config.py` unchanged, adds the `Review.diff_budget_inserted: PositiveInt` setting, wires it through `gather_safety_evidence` into `Evidence.diff_budget` and `DiffBudgetGate`, sets 4000 in `config.yaml`, updates both docs, and adds unit tests that pass explicit values for all four acceptance criteria without pinning a config value or changing the engine default.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
