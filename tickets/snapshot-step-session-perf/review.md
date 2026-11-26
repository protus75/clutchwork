# Review: approve

The diff lists `evidence/calls` once per `snapshot()` and passes those entries to `_open_calls` and `step_session`; `step_session` now skips any directory whose name does not start with the URL-encoded `llm/<stem>/<run_seq>/<surface>/<attempt>/` prefix (the same `quote(key, safe="")` encoding `EvidenceStore` uses) before reading `start.json`; it keeps its signature, return shape, tie-breaking and error tolerance; and the new unit tests and regression script cover every acceptance criterion without touching files outside the fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "a12227c1aa18990731f8173c10390e5b60b4c503",
  "stem": "snapshot-step-session-perf",
  "reviewed_sha": "a12227c1aa18990731f8173c10390e5b60b4c503",
  "summary": "The diff lists `evidence/calls` once per `snapshot()` and passes those entries to `_open_calls` and `step_session`; `step_session` now skips any directory whose name does not start with the URL-encoded `llm/<stem>/<run_seq>/<surface>/<attempt>/` prefix (the same `quote(key, safe=\"\")` encoding `EvidenceStore` uses) before reading `start.json`; it keeps its signature, return shape, tie-breaking and error tolerance; and the new unit tests and regression script cover every acceptance criterion without touching files outside the fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
