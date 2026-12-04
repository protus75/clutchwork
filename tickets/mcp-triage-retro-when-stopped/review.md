# Review: approve

The diff adds the `group` and `args` parameters to `start_detached`, replaces the `engine_not_running` refusal in place with a detached spawn that still submits to the inbox for serve/drain and still refuses with `lock_held` for other writers, shows Run Retro and Bulk Triage (only when items are pending) in the top bar when the engine is stopped along with start notices, and covers every acceptance criterion with in-fence tests and the regression script.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "44a97e0266ebeafdd31d4c212402ddeef4b6bbb1",
  "stem": "mcp-triage-retro-when-stopped",
  "reviewed_sha": "44a97e0266ebeafdd31d4c212402ddeef4b6bbb1",
  "summary": "The diff adds the `group` and `args` parameters to `start_detached`, replaces the `engine_not_running` refusal in place with a detached spawn that still submits to the inbox for serve/drain and still refuses with `lock_held` for other writers, shows Run Retro and Bulk Triage (only when items are pending) in the top bar when the engine is stopped along with start notices, and covers every acceptance criterion with in-fence tests and the regression script.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
