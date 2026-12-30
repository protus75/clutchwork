---
id: declined-box-001214-f16aa4db
kind: declined
link: box-001214-f16aa4db
reopen_after_days: 30
---
The multi-project-parallel-dispatch-merge Implement run, which ended ok, noted that the final squash writes on main still go through the shared `Git.main_write` and `CommitLock` locks. Squash writes from different projects therefore run one at a time. The run said this needs to be coordinated with the ticket that retires CommitLock.

This is a coordination note, not a report of a harmful behavior gap. Running final squash writes on main one at a time is a deliberate safety property. The note names no failed merge, no deadlock, no timeout and no measured wait that harmed a run. multi-project-parallel-dispatch-merge itself ended ok and has merged. The CommitLock retirement work it refers to (retire-host-core-and-file-intake-commit-lock) has also merged. So no open ticket is left to coordinate with, and the note proposes no change with a measurable effect. Reopen if a multi-project serve run shows a squash write stalling or timing out, or a merge being refused, because another project holds the lock. The report should include the journal or engine log evidence and how long the wait lasted.

- message class suggestion, stage implement, outcome ok, origin multi-project-parallel-dispatch-merge
- multi-project-parallel-dispatch-merge is in the merged set
- retire-host-core-and-file-intake-commit-lock is in the merged set
- message cites no failure, timeout, lock contention measurement or harmed run
- neighbors unavailable (index_unreadable); no neighbor evidence used

Message: box-001214-f16aa4db
