---
id: tombstone-box-001247-e17c2f48
kind: tombstone
link: declined-box-001246-f7653528
reopen_after_days: 30
reason_code: already-covered
---
Another note from the plans-into-docsets Implement run, which ended ok. It says the planning documents that were not moved into docsets still cite flat docs/ paths that the change removed. Those documents sit outside the ticket's scope fence. The message says this repeats box-001246-f7653528.

This is the same finding as registry record declined-box-001246-f7653528. That record covers the same run and the same unmigrated plan documents that still cite removed flat docs/ paths. The note names no wrong runtime behavior, failing test or harmed run. It only reports stale citations in forward-looking plan documents. Reopen if a stale citation is shown to break a tool that reads these paths, such as doc render, doc review or index build.

- message origin plans-into-docsets, stage implement, outcome ok
- message summary says it was previously tracked as box-001246-f7653528
- decision declined-box-001246-f7653528 covers nine unmigrated plan documents citing removed flat docs/ paths from the same run

Message: box-001247-e17c2f48
