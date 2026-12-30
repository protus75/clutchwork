# Review: snag

The lift retirement is mostly correct and stays inside the fence, but merge admission now reads `review.md` and `run.md` from the worktree after `MergeQueue` runs `git restore --source <stem> -- tickets`, so a rerun of a ticket whose old artifacts are still tracked on main gets the stale committed copies back.

## Findings

- [logic] clutch/merge.py:199 `read_candidate` now reads `review.md` from the ticket worktree. `MergeQueue` admission calls `ctx.git.restore(worktree, [TICKETS_DIR], source=stem)` (clutch/mergequeue.py:392) before `read_candidate`. For any stem whose earlier lifts left `tickets/<stem>/review.md` committed on main (historical lifted files stay, per Scope out), the fresh worktree tracks that file. Review overwrites it, and the restore puts the old committed approval back. CorrectnessReviewGate then judges a stale review with the wrong `reviewed_sha`, so a valid approval is refused. The diff deleted `test_a_rerun_worktree_with_lifted_tracked_copies_is_restored_and_merges` instead of rewriting it for the worktree outbox, so nothing covers this rerun case. (do instead: In clutch/mergequeue.py, keep the restore from touching this stem's outbox files: restore only tracked paths outside `tickets/<stem>/`, or read the outbox artifacts before the restore and carry them through. Rewrite the deleted rerun test in tests/integration/test_merge.py so a ticket with tracked prior `run.md`/`checks.json`/`review.md` on main still merges using the fresh worktree approval.)
- [logic] clutch/stages.py:1064 `gather_safety_evidence` now reads `run.md` from the worktree, and MergeQueue admission calls it after the same `restore(worktree, [TICKETS_DIR], source=stem)`. When main still tracks a historical `tickets/<stem>/run.md`, the restore replaces this run's record with the old one, so the merge-time `run_record` gate judges stale content. The same restore also puts back a purged, main-tracked registered report, which the empty-diff `write_squash` path could then admit as this run's report. (do instead: Use the same fix as the merge.py finding: exclude `tickets/<stem>/` from the pre-rebase restore in clutch/mergequeue.py, or capture the worktree outbox before it. Add a regression test that runs merge admission on a stem with tracked historical outbox files on main.)

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "a404d890f95e94a9f8d9972ceee9b5bf37384ad9",
  "stem": "retire-host-core-and-file-intake-lift-retire",
  "reviewed_sha": "a404d890f95e94a9f8d9972ceee9b5bf37384ad9",
  "summary": "The lift retirement is mostly correct and stays inside the fence, but merge admission now reads `review.md` and `run.md` from the worktree after `MergeQueue` runs `git restore --source <stem> -- tickets`, so a rerun of a ticket whose old artifacts are still tracked on main gets the stale committed copies back.",
  "findings": [
    {
      "code": "logic",
      "path": "clutch/merge.py",
      "line": 199,
      "message": "`read_candidate` now reads `review.md` from the ticket worktree. `MergeQueue` admission calls `ctx.git.restore(worktree, [TICKETS_DIR], source=stem)` (clutch/mergequeue.py:392) before `read_candidate`. For any stem whose earlier lifts left `tickets/<stem>/review.md` committed on main (historical lifted files stay, per Scope out), the fresh worktree tracks that file. Review overwrites it, and the restore puts the old committed approval back. CorrectnessReviewGate then judges a stale review with the wrong `reviewed_sha`, so a valid approval is refused. The diff deleted `test_a_rerun_worktree_with_lifted_tracked_copies_is_restored_and_merges` instead of rewriting it for the worktree outbox, so nothing covers this rerun case.",
      "paved_road": "In clutch/mergequeue.py, keep the restore from touching this stem's outbox files: restore only tracked paths outside `tickets/<stem>/`, or read the outbox artifacts before the restore and carry them through. Rewrite the deleted rerun test in tests/integration/test_merge.py so a ticket with tracked prior `run.md`/`checks.json`/`review.md` on main still merges using the fresh worktree approval.",
      "kind": null,
      "unit": null
    },
    {
      "code": "logic",
      "path": "clutch/stages.py",
      "line": 1064,
      "message": "`gather_safety_evidence` now reads `run.md` from the worktree, and MergeQueue admission calls it after the same `restore(worktree, [TICKETS_DIR], source=stem)`. When main still tracks a historical `tickets/<stem>/run.md`, the restore replaces this run's record with the old one, so the merge-time `run_record` gate judges stale content. The same restore also puts back a purged, main-tracked registered report, which the empty-diff `write_squash` path could then admit as this run's report.",
      "paved_road": "Use the same fix as the merge.py finding: exclude `tickets/<stem>/` from the pre-rebase restore in clutch/mergequeue.py, or capture the worktree outbox before it. Add a regression test that runs merge admission on a stem with tracked historical outbox files on main.",
      "kind": null,
      "unit": null
    }
  ],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "snag"
}
```
