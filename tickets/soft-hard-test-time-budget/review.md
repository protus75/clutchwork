# Review: approve

The diff meets every acceptance criterion and stays in scope: it adds the soft/hard budget fields with load-time checks, moves the results file to schema 3 with `elapsed` (the reader refuses schema 2), compares `first.elapsed` after the rerun/flake block (keeping test-failure findings when the hard budget is exceeded, and filing one deduplicated suggestion by `reason` when only the soft budget is exceeded), removes the `[unit]` budget from covgate, testguard and test-gate.toml, and updates the docs and fixtures that named the old behavior.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "e353520f61c64ee5232c41760397f5fb5cbee7eb",
  "stem": "soft-hard-test-time-budget",
  "reviewed_sha": "e353520f61c64ee5232c41760397f5fb5cbee7eb",
  "summary": "The diff meets every acceptance criterion and stays in scope: it adds the soft/hard budget fields with load-time checks, moves the results file to schema 3 with `elapsed` (the reader refuses schema 2), compares `first.elapsed` after the rerun/flake block (keeping test-failure findings when the hard budget is exceeded, and filing one deduplicated suggestion by `reason` when only the soft budget is exceeded), removes the `[unit]` budget from covgate, testguard and test-gate.toml, and updates the docs and fixtures that named the old behavior.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
