# Review: approve

The diff meets every acceptance criterion, stays inside the scope fence, and fixes the prior finding: the catch condition's `|| isLoading` now shows the error when switching to Auto fails with `invalid_repo` instead of leaving the loading notice up, and the harness has an assertion for this case.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "ecae6f71f261501b899df6a244a96498737c83ba",
  "stem": "mcp-dashboard-repo-switch-and-errors",
  "reviewed_sha": "ecae6f71f261501b899df6a244a96498737c83ba",
  "summary": "The diff meets every acceptance criterion, stays inside the scope fence, and fixes the prior finding: the catch condition's `|| isLoading` now shows the error when switching to Auto fails with `invalid_repo` instead of leaving the loading notice up, and the harness has an assertion for this case.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
