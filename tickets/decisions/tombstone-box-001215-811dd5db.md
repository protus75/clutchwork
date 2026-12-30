---
id: tombstone-box-001215-811dd5db
kind: tombstone
link: declined-box-001213-2de59c5f
reopen_after_days: 30
---
The retire-host-core-and-file-intake-commit-lock Implement run, which ended premise_failed, reports that line 142 of the planning document docs/roadmap-driver-plan.md still says commit.lock protects concurrent roadmap edits. That change retired the commit lock for this path.

This repeats registry record declined-box-001213-2de59c5f. That record covers the same stale sentence at docs/roadmap-driver-plan.md:142, which still says concurrent roadmap edits contend on commit.lock, and it came from the same retire-host-core-and-file-intake-commit-lock run. The sentence is stale wording in a planning document and causes no wrong runtime behavior. Reopen if a ticket or agent acts on the stale commit.lock description and that action produces wrong runtime behavior.

- Message origin retire-host-core-and-file-intake-commit-lock, stage implement, outcome premise_failed; the message names docs/roadmap-driver-plan.md:142 and commit.lock.
- Registry record declined-box-001213-2de59c5f already declined the same stale line 142 sentence about commit.lock from the same origin run.
- retire-host-core-and-file-intake-commit-lock is in the merged set.
- Neighbors index unavailable (index_unreadable); the duplicate was found in the decision registry.

Message: box-001215-811dd5db
