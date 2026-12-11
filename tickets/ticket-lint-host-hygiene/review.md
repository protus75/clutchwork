# Review: approve

The diff adds a validated `review.ticket_lint` config entry and runs its checks through the `exec_` seam with a secret-stripped child environment, a 30s timeout and the ticket path as the final argument; a failing check makes `lint_tickets` exit 1 and makes `intake` refuse the ticket without committing it, unconfigured callers keep their existing call shape, and both host docs and the new unit tests cover every acceptance criterion inside the fence.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "667e2056ef6a59deccc47716b46ff157838e0b6b",
  "stem": "ticket-lint-host-hygiene",
  "reviewed_sha": "667e2056ef6a59deccc47716b46ff157838e0b6b",
  "summary": "The diff adds a validated `review.ticket_lint` config entry and runs its checks through the `exec_` seam with a secret-stripped child environment, a 30s timeout and the ticket path as the final argument; a failing check makes `lint_tickets` exit 1 and makes `intake` refuse the ticket without committing it, unconfigured callers keep their existing call shape, and both host docs and the new unit tests cover every acceptance criterion inside the fence.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
