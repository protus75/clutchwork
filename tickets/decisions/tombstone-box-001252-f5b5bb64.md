---
id: tombstone-box-001252-f5b5bb64
kind: tombstone
link: declined-box-001251-1b977a0f
reopen_after_days: 30
reason_code: already-covered
---
The training-eval-triage-lens Implement run ended ok. It noted that line 28 of the planning document docs/provider-roles-plan.md still describes training eval as review-only. That is out of date now that the change added a triage lens. The file was outside the ticket's scope fence, so the run did not edit it.

This is the same kind of stale wording, at the same line of the same planning document, as the earlier declined record declined-box-001251-1b977a0f. That record covered lines 28 and 53 of docs/provider-roles-plan.md describing triage and labeling as they worked before a recent change. The note shows only a mismatch in a forward-looking plan document. It names no wrong runtime behavior, failing test or harmed run. Reopen if a run or operator is shown acting on this wording in a way that produces incorrect behavior.

- message: docs/provider-roles-plan.md line 28 still describes training eval as review-only; outside scope fence; stage implement, outcome ok
- declined-box-001251-1b977a0f: lines 28 and 53 of docs/provider-roles-plan.md still describe the old triage labeling
- training-eval-triage-lens is in the merged set

Message: box-001252-f5b5bb64
