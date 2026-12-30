---
id: declined-box-001233-cc1857a6
kind: declined
link: box-001233-cc1857a6
reopen_after_days: 30
---
A lift-retire Implement run that ended premise_failed reports that the planning document docs/training-data-plan.md (line 41) still says worktree outbox artifacts are committed to main as records. The lift-retire change stopped landing those artifacts on main, so the plan's wording is now out of date.

This is only a wording mismatch in a forward-looking planning document. The message names no wrong runtime behavior, failing test or harmed run, and it gives no evidence that training export or any other engine path reads the stale description. The registry has declined the same kind of stale-plan note many times (for example declined-box-001218-009a7ea1, declined-box-001220-e9cfc5bf and declined-box-000964-b77f2c02, which was also about docs/training-data-plan.md). Reopen within 30 days only if training export or another runtime path is shown to depend on outbox artifacts committed to main and to produce wrong output because of it.

- message class suggestion, origin retire-host-core-and-file-intake-lift-retire, stage implement, outcome premise_failed
- target is docs/training-data-plan.md:41, a planning document
- no runtime failure, test output or harmed run cited
- precedent: declined-box-001218-009a7ea1, declined-box-001220-e9cfc5bf, declined-box-000964-b77f2c02

Message: box-001233-cc1857a6
