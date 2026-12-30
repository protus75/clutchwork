---
id: tombstone-box-001217-18f089ef
kind: tombstone
link: declined-box-001213-2de59c5f
reopen_after_days: 90
---
This is a third report that line 142 of the planning document docs/roadmap-driver-plan.md still says commit.lock protects concurrent roadmap edits. The retire-host-core-and-file-intake-commit-lock change retired that lock for this path. The message itself says box-001215-811dd5db already reported this.

Registry record declined-box-001213-2de59c5f already decided this same stale sentence. Tombstones 001215 and 001216 already linked repeats from the same run to that record. The only problem is out-of-date wording in a forward-looking plan document, which causes no wrong runtime behavior. Reopen if wrong behavior at runtime is shown to come from this sentence.

- declined-box-001213-2de59c5f covers the same docs/roadmap-driver-plan.md:142 commit.lock sentence
- tombstone-box-001215-811dd5db and tombstone-box-001216-5fa02a32 link repeats from the same origin to 001213
- The message itself says box-001215-811dd5db already reported this

Message: box-001217-18f089ef
