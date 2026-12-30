# Review: rma

The previous dict-indexing snag is fixed, but removing the harvest, run-record, checks and review lifts breaks several test modules outside the scope fence, which still read those artifacts from the main checkout after the worktree is gone, so the fix needs paths outside the fence.

## Findings

- [ticket] tests/integration/test_daemon_composition.py:- The diff deletes `await lift_outbox(ctx, stem, kind, ...)` from `clutch/runner.py::harvest`, so `attempts/0/harvest.json` now exists only in the worktree, and `runner.drive` removes that worktree. The unfenced test at lines 1179 and 1192 still runs `json.loads((ctx.repo / f"tickets/{ticket.stem}/attempts/0/harvest.json").read_text())` after `runner.drive` returns. With no lift, that file is never on the main checkout, so the test raises FileNotFoundError. This is one of the CLAUDE.md hot test files and is not in the fence. (do instead: Add tests/integration/test_daemon_composition.py to `## Scope fence`. Make those two reads use the `tests/daemon_helpers.py::captured_outbox` fixture, which is the shared captured-outbox path the ticket prescribes.)
- [ticket] tests/integration/test_provider_cooldown_failover.py:- With the harvest and run-record lifts removed (`clutch/runner.py` harvest and `clutch/stages.py::implement`), this unfenced module still reads them from main after the worktree is cleaned up. Line 125 reads `root / "tickets/quota/attempts/0/harvest.json"` and line 127 reads `root / "tickets/quota/run.md"`, right after asserting `not writer.ctx.worktree(ticket.stem).exists()`. Line 267 asserts `(root / "tickets/midrun/attempts/0/harvest.json").exists()`, and line 663 reads `root / "tickets/failure/attempts/0/harvest.json"`. These all fail because those files are no longer written to main. (do instead: Add tests/integration/test_provider_cooldown_failover.py to `## Scope fence`. Make it read the harvest and run.md through a captured worktree outbox, and assert that no harvest lift is created.)
- [ticket] tests/harness/shakeout/stages.py:- After `bench.drain()` cleans up worktrees, the unfenced shakeout harness reads lifted artifacts from `bench.repo`: `harvest.json` at line 107, `checks.json` at lines 123, 143 and 212, and `review.md` at line 164. The sibling modules do the same: `tests/harness/shakeout/driver.py:79` and `recovery.py:51` read `harvest.json`, `providers.py:136` and `runner.py:29` read `run.md`, and `drain.py:89` reads `review.md`. The diff deletes every lift that produced those files, so the shakeout members run by `tests/integration/test_shakeout.py` hit FileNotFoundError. (do instead: Add tests/harness/shakeout/*.py and tests/integration/test_shakeout.py to `## Scope fence`. Have the bench capture worktree outbox writes, as `OutboxCapture` in tests/harness/daemon_soak.py does, or read the journaled `check_invoice` and `review_record` signals instead of main-checkout files.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "82264627cc89e47f6eaa5b0b12351629e3e0f9c0",
  "stem": "retire-host-core-and-file-intake-lift-retire",
  "reviewed_sha": "82264627cc89e47f6eaa5b0b12351629e3e0f9c0",
  "summary": "The previous dict-indexing snag is fixed, but removing the harvest, run-record, checks and review lifts breaks several test modules outside the scope fence, which still read those artifacts from the main checkout after the worktree is gone, so the fix needs paths outside the fence.",
  "findings": [
    {
      "code": "ticket",
      "path": "tests/integration/test_daemon_composition.py",
      "line": null,
      "message": "The diff deletes `await lift_outbox(ctx, stem, kind, ...)` from `clutch/runner.py::harvest`, so `attempts/0/harvest.json` now exists only in the worktree, and `runner.drive` removes that worktree. The unfenced test at lines 1179 and 1192 still runs `json.loads((ctx.repo / f\"tickets/{ticket.stem}/attempts/0/harvest.json\").read_text())` after `runner.drive` returns. With no lift, that file is never on the main checkout, so the test raises FileNotFoundError. This is one of the CLAUDE.md hot test files and is not in the fence.",
      "paved_road": "Add tests/integration/test_daemon_composition.py to `## Scope fence`. Make those two reads use the `tests/daemon_helpers.py::captured_outbox` fixture, which is the shared captured-outbox path the ticket prescribes.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "tests/integration/test_provider_cooldown_failover.py",
      "line": null,
      "message": "With the harvest and run-record lifts removed (`clutch/runner.py` harvest and `clutch/stages.py::implement`), this unfenced module still reads them from main after the worktree is cleaned up. Line 125 reads `root / \"tickets/quota/attempts/0/harvest.json\"` and line 127 reads `root / \"tickets/quota/run.md\"`, right after asserting `not writer.ctx.worktree(ticket.stem).exists()`. Line 267 asserts `(root / \"tickets/midrun/attempts/0/harvest.json\").exists()`, and line 663 reads `root / \"tickets/failure/attempts/0/harvest.json\"`. These all fail because those files are no longer written to main.",
      "paved_road": "Add tests/integration/test_provider_cooldown_failover.py to `## Scope fence`. Make it read the harvest and run.md through a captured worktree outbox, and assert that no harvest lift is created.",
      "kind": null,
      "unit": null
    },
    {
      "code": "ticket",
      "path": "tests/harness/shakeout/stages.py",
      "line": null,
      "message": "After `bench.drain()` cleans up worktrees, the unfenced shakeout harness reads lifted artifacts from `bench.repo`: `harvest.json` at line 107, `checks.json` at lines 123, 143 and 212, and `review.md` at line 164. The sibling modules do the same: `tests/harness/shakeout/driver.py:79` and `recovery.py:51` read `harvest.json`, `providers.py:136` and `runner.py:29` read `run.md`, and `drain.py:89` reads `review.md`. The diff deletes every lift that produced those files, so the shakeout members run by `tests/integration/test_shakeout.py` hit FileNotFoundError.",
      "paved_road": "Add tests/harness/shakeout/*.py and tests/integration/test_shakeout.py to `## Scope fence`. Have the bench capture worktree outbox writes, as `OutboxCapture` in tests/harness/daemon_soak.py does, or read the journaled `check_invoice` and `review_record` signals instead of main-checkout files.",
      "kind": null,
      "unit": null
    }
  ],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "rma"
}
```
