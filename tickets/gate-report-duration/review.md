# Review: approve

The diff adds an optional `duration_s` that is left out of JSON when unset and set by `run_gates`, host, autofix and render reports; the scorecard gains total hours and p50 seconds once per completion with the new columns in the required order, and docs and the pinned tests are updated within the fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "7f9e732228ddb1d7cbfe0835296f7e44173f25ce",
  "stem": "gate-report-duration",
  "reviewed_sha": "7f9e732228ddb1d7cbfe0835296f7e44173f25ce",
  "summary": "The diff adds an optional `duration_s` that is left out of JSON when unset and set by `run_gates`, host, autofix and render reports; the scorecard gains total hours and p50 seconds once per completion with the new columns in the required order, and docs and the pinned tests are updated within the fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
