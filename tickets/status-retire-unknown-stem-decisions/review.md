# Review: approve

The diff adds `UNKNOWN_STEM_REASON` to `control.py`, imports it into `status.py` without creating an import cycle, and stops `project()` from showing only stale, non-empty-stem decisions that carry that reason; the tests and regression check cover every criterion and all changes stay inside the scope fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "bac86024159264b21a189feedf3b4c63c04910fc",
  "stem": "status-retire-unknown-stem-decisions",
  "reviewed_sha": "bac86024159264b21a189feedf3b4c63c04910fc",
  "summary": "The diff adds `UNKNOWN_STEM_REASON` to `control.py`, imports it into `status.py` without creating an import cycle, and stops `project()` from showing only stale, non-empty-stem decisions that carry that reason; the tests and regression check cover every criterion and all changes stay inside the scope fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
