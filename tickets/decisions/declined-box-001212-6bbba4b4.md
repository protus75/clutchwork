---
id: declined-box-001212-6bbba4b4
kind: declined
link: box-001212-6bbba4b4
reopen_after_days: 30
---
The note said the `meta refresh` row in the run guide clutch/docs/host-running.md still described the verb as taking the commit lock. On current main the row (line 59) says the verb inserts or refreshes configured file metadata without taking a lock, and nothing in the file mentions the commit lock.

The stale wording the note describes is no longer in the shipped run guide. The `meta refresh` row already says the verb takes no lock, and a search for 'commit lock' in clutch/docs/host-running.md finds nothing. Even if the wording were stale, it would be a documentation mismatch with no incorrect runtime behavior, and earlier run-guide wording notes such as 000798 were declined. Reopen if the run guide again tells operators that `meta refresh` takes a lock, and that wording makes an operator or engine run go wrong.

- clutch/docs/host-running.md:59: `meta refresh` | Yes | Insert or refresh configured file metadata without taking a lock.
- Grep for 'commit lock' in clutch/docs/host-running.md returns no matches
- Origin retire-host-core-and-file-intake-commit-lock is in the merged set
- Comparable run-guide wording note declined-box-000798-3d88a6b2

Message: box-001212-6bbba4b4
