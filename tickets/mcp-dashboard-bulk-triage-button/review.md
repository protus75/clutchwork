# Review: approve

The diff adds a Bulk Triage button to the top toolbar that follows the existing Run Retro pattern: it shows only while the engine is running with pending box messages, calls clutch_box_triage with empty ids (plus repo through callTool), refreshes, shows the submitted message or surfaces errors through showError, and the dashboard test covers every acceptance criterion inside the scope fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "65ffe774d730e8d4d22fa6a121d0b53c0848d2cc",
  "stem": "mcp-dashboard-bulk-triage-button",
  "reviewed_sha": "65ffe774d730e8d4d22fa6a121d0b53c0848d2cc",
  "summary": "The diff adds a Bulk Triage button to the top toolbar that follows the existing Run Retro pattern: it shows only while the engine is running with pending box messages, calls clutch_box_triage with empty ids (plus repo through callTool), refreshes, shows the submitted message or surfaces errors through showError, and the dashboard test covers every acceptance criterion inside the scope fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
