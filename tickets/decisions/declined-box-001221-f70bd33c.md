---
id: declined-box-001221-f70bd33c
kind: declined
link: box-001221-f70bd33c
reopen_after_days: 30
---
During a retire-host-core-and-file-intake Implement run that ended premise_failed, the agent reported that the planning document docs/upstream-issue-plan.md still uses a file-intake example, even though file intake has been retired. The note does not identify any wrong runtime behavior, failing test or harmed run.

This is stale example wording in a forward-looking planning document. It matches the plan-wording mismatches from the same retire work that were already declined (declined-box-001218-009a7ea1, declined-box-001219-494df235 and declined-box-001220-e9cfc5bf). It does not tie to any incorrect behavior a run can reach, so it does not meet the bar for authoring a ticket. Reopen if an operator or agent follows the file-intake example in docs/upstream-issue-plan.md and that causes a failed run or a wrong command, with the run or output cited.

- message class suggestion, origin retire-host-core-and-file-intake, stage implement, outcome premise_failed
- message names only docs/upstream-issue-plan.md wording, with no runtime path, test or run harm
- declined-box-001218-009a7ea1, declined-box-001219-494df235 and declined-box-001220-e9cfc5bf declined the same kind of stale plan wording from the same retire work
- neighbors unavailable: index_unreadable (no neighbor evidence)

Message: box-001221-f70bd33c
