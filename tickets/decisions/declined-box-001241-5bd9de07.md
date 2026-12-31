---
id: declined-box-001241-5bd9de07
kind: declined
link: box-001241-5bd9de07
reopen_after_days: 30
reason_code: not-worth-churn
---
During the index-parquet-vss-sidecar Implement run, which ended premise_failed, the agent noted that the planning document docs/roadmap.md still names `<state_dir>/index.duckdb` as the project index cache. That change replaced the cache with a Parquet and VSS sidecar layout, so the sentence is out of date. The note names no wrong runtime behavior, failing test or harmed run.

This is only stale wording in a forward-looking planning document. No code reads docs/roadmap.md to find the index location, and the note shows no wrong runtime behavior. It matches earlier plan-wording declines, including declined-box-001240-0295327f, which covers the same layout change in docs/annotations-index-plan.md from the same run. Reopen if an engine path, verb or operator guide is shown to read or follow docs/roadmap.md's index path and fail because of it.

- message class suggestion, origin index-parquet-vss-sidecar, stage implement, outcome premise_failed
- index-parquet-vss-sidecar is in the merged set
- declined-box-001240-0295327f declined the same stale index.duckdb wording in docs/annotations-index-plan.md from the same run
- the note names no runtime failure, test or harmed run

Message: box-001241-5bd9de07
