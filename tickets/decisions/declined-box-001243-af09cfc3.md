---
id: declined-box-001243-af09cfc3
kind: declined
link: box-001243-af09cfc3
reopen_after_days: 30
reason_code: not-worth-churn
---
After the doc-render Implement run, which ended ok, the agent reported that sections 8 and 9 of the planning document docs/document-agent/plan.md still name markdown-it-py as the renderer and clutch/config.py as the configuration home. The merged doc-render change uses a renderer built on the standard library and keeps its configuration in the workspace, so the plan's wording is out of date.

The report is only a wording mismatch in a planning document that looks ahead. It names no wrong runtime behavior, failing test or harmed run, so it does not meet the admission bar for authoring a ticket. The registry has declined the same kind of stale plan wording many times before, for example box-001240, box-001241 and box-001122, which also concerns docs/document-agent/plan.md. Reopen if an engine stage, agent prompt or operator workflow is shown to read this plan text and act wrongly because of it, such as an agent adding markdown-it-py or putting doc-render settings in clutch/config.py.

- message class suggestion, origin doc-render, stage implement, outcome ok
- doc-render is in the merged set
- declined-box-001122-65397968 declined stale wording in docs/document-agent/plan.md
- declined-box-001240-0295327f and declined-box-001241-5bd9de07 declined similar plan-wording mismatches

Message: box-001243-af09cfc3
