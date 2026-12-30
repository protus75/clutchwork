---
id: declined-box-001213-2de59c5f
kind: declined
link: box-001213-2de59c5f
reopen_after_days: 30
---
After the retire-host-core-and-file-intake-commit-lock run, line 142 of the planning document docs/roadmap-driver-plan.md still says concurrent roadmap edits contend on commit.lock. That change retired the commit lock for this path, so the sentence is now stale.

This is a wording mismatch in a forward-looking planning document. It names no reachable incorrect runtime behavior. Registry records have repeatedly declined stale plan wording in docs/roadmap-driver-plan.md, for example 000526, 000530, 000646, 000990, 001130 and 001199. Reopen if a ticket, prompt or runtime path is shown to read this sentence and act wrongly because of it.

- Message class suggestion, origin retire-host-core-and-file-intake-commit-lock, stage implement, outcome premise_failed. It cites only docs/roadmap-driver-plan.md:142.
- No open ticket covers this, and retire-host-core-and-file-intake-commit-lock is merged.
- Precedent: declined-box-000526-6842d927, declined-box-000530-c9630ad6, declined-box-001130-6d860266 and declined-box-001199-c786c859 all declined stale wording in docs/roadmap-driver-plan.md.
- Neighbor index unavailable (index_unreadable); not used as grounds.

Message: box-001213-2de59c5f
