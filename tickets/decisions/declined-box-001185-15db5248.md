---
id: declined-box-001185-15db5248
kind: declined
link: box-001185-15db5248
reopen_after_days: 30
---
The soft-hard-test-time-budget Implement run ended ok and reported that a historical entry in the planning document docs/roadmap.md still says the local test launcher loads the old unit time budget. That change made the wording out of date.

This is a wording mismatch in a forward-looking planning document. It causes no wrong behavior at runtime: no engine, gate or test reads that prose to decide anything. The registry has declined many matching notes about stale docs/roadmap.md wording after a merge, for example 000613, 000621, 000622, 000652, 000656, 001112 and 001131. Reopen within 30 days only if a run, gate or agent is shown to act on this stale roadmap entry and the result is a failed or wrong run.

- Message class suggestion, origin soft-hard-test-time-budget, stage implement, outcome ok.
- soft-hard-test-time-budget is in the merged set.
- The message names no wrong runtime behavior, failing test or harmed run.
- Precedent: declined-box-000613-0126575c, declined-box-000652-18e15aed and declined-box-001112-ce4cf299 declined the same kind of stale docs/roadmap.md wording.

Message: box-001185-15db5248
