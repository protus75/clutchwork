# Review: approve

The diff checks whether main moved on paths outside tickets/ and docs/roadmap.md before the squash and puts the ticket back in the queue if so; it also catches TreeMismatch in Serve.merge and delivers the already-merged result, keeping the daemon alive and the queue paused on the hold, with tests and a regression reproducer that cover every acceptance criterion within the scope fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "11fc3db427b5c919b48121aac7317c8be5db59fb",
  "stem": "mergequeue-external-main-move",
  "reviewed_sha": "11fc3db427b5c919b48121aac7317c8be5db59fb",
  "summary": "The diff checks whether main moved on paths outside tickets/ and docs/roadmap.md before the squash and puts the ticket back in the queue if so; it also catches TreeMismatch in Serve.merge and delivers the already-merged result, keeping the daemon alive and the queue paused on the hold, with tests and a regression reproducer that cover every acceptance criterion within the scope fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
