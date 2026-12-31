---
id: tombstone-box-001253-8e59d3b6
kind: tombstone
link: tombstone-box-001252-f5b5bb64
reopen_after_days: 30
reason_code: already-covered
---
The training-eval-triage-lens run reported again that line 28 of the planning document docs/provider-roles-plan.md still calls training eval review-only, even though that change added a triage lens. The run did not edit the file because it was outside the ticket's scope fence.

This repeats the stale line-28 wording that registry record tombstone-box-001252-f5b5bb64 already recorded from the same training-eval-triage-lens run. That record links to declined-box-001251-1b977a0f, which covers the same out-of-date lines in the same planning document. The note points only to wrong wording in a forward-looking plan and names no wrong runtime behavior, failing test or harmed run. Reopen if out-of-date wording in provider-roles-plan.md is shown to make an engine stage or agent act wrongly.

- Message: docs/provider-roles-plan.md line 28 calls training eval review-only; origin training-eval-triage-lens; implement outcome already_satisfied
- Registry tombstone-box-001252-f5b5bb64: the same line-28 report from the training-eval-triage-lens run
- Registry declined-box-001251-1b977a0f: stale lines 28 and 53 of docs/provider-roles-plan.md declined as plan wording only
- training-eval-triage-lens is in the merged set

Message: box-001253-8e59d3b6
