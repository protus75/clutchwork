---
id: tombstone-box-001244-0bfbec73
kind: tombstone
link: declined-box-001240-0295327f
reopen_after_days: 30
reason_code: already-covered
---
After index-parquet-vss-sidecar, a note from its Implement run, which ended ok, says two planning documents outside its scope fence, docs/roadmap.md and docs/annotations-index-plan.md, still describe the old index.duckdb storage layout. That change replaced the layout with a Parquet and VSS sidecar.

Registry records declined-box-001240-0295327f (docs/annotations-index-plan.md) and declined-box-001241-5bd9de07 (docs/roadmap.md) already cover this same stale index.duckdb wording from the same origin ticket. This message puts both in one note. It is stale wording in forward-looking plan documents and names no wrong runtime behavior, failing test or harmed run. Reopen if a runtime path or a shipped guide is shown to act on the old index.duckdb layout.

- message origin index-parquet-vss-sidecar, stage implement, outcome ok
- declined-box-001240-0295327f: docs/annotations-index-plan.md still describes the old index.duckdb layout
- declined-box-001241-5bd9de07: docs/roadmap.md still names <state_dir>/index.duckdb
- index-parquet-vss-sidecar is in the merged set

Message: box-001244-0bfbec73
