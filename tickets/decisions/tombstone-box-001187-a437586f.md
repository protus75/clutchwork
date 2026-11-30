---
id: tombstone-box-001187-a437586f
kind: tombstone
link: declined-box-001185-15db5248
reopen_after_days: 90
---
The soft-hard-test-time-budget Implement run, which ended ok, noted that a historical entry in the planning document docs/roadmap.md still says testguard loads the time budget from test-gate.toml. That change made the wording out of date, and the run could not edit the file because it was outside the ticket's scope fence.

Registry record declined-box-001185-15db5248 already settled this report. It came from the same soft-hard-test-time-budget run and describes the same stale historical roadmap entry about where the test launcher gets its time budget. This message is only another copy of that note. It is also wording drift in a forward-looking plan document and causes no wrong behavior at runtime. Reopen if a stale statement in docs/roadmap.md is shown to mislead a run or a gate.

- message origin: soft-hard-test-time-budget, stage implement, outcome ok
- declined-box-001185-15db5248: same run, same stale historical roadmap entry about the test time budget source
- soft-hard-test-time-budget is in the merged set
- Similar out-of-fence planning-doc wording notes were declined consistently (e.g. declined-box-001112-ce4cf299, declined-box-001131-43b6d880)

Message: box-001187-a437586f
