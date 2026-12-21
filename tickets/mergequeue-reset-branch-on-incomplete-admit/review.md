# Review: approve

The diff adds Git.reset_hard and its GitFake twin, has MergeQueue._admit capture the pre-rebase head and undo the rebase with a shielded hard reset when it exits after rebasing without squashing, sets admitted right after write_squash in both paths, and covers every case the acceptance criteria name with in-memory tests and a regression script that gives a clear defect result on the merge base.

## Findings

none

## Record

```json
{
  "artifact_schema_version": 1,
  "produced_by_spec_version": 1,
  "produced_at_sha": "3a170a07993538a098f546eeeaff6a3428bc760f",
  "stem": "mergequeue-reset-branch-on-incomplete-admit",
  "reviewed_sha": "3a170a07993538a098f546eeeaff6a3428bc760f",
  "summary": "The diff adds Git.reset_hard and its GitFake twin, has MergeQueue._admit capture the pre-rebase head and undo the rebase with a shielded hard reset when it exits after rebasing without squashing, sets admitted right after write_squash in both paths, and covers every case the acceptance criteria name with in-memory tests and a regression script that gives a clear defect result on the merge base.",
  "findings": [],
  "spec_version": "1.9",
  "provider": "claude",
  "model": "claude-opus-5-5",
  "verdict": "approve"
}
```
