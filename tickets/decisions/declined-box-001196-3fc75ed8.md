---
id: declined-box-001196-3fc75ed8
kind: declined
link: box-001196-3fc75ed8
reopen_after_days: 30
---
The automate-queue-rules-and-prompts Implement run ended ok and reported that decision 16 in the planning document docs/roadmap.md still describes the older, narrower delegation for supervisor verdicts and publishing. The merged change widened that delegation, so the decision text is now out of date.

This is a wording mismatch in a forward-looking planning document. No runtime behavior reads docs/roadmap.md decision text, and the message names no wrong engine action, failed run or misled decision. The registry has declined many reports of stale plan wording after a merge. The closest is declined-box-001195-db1e82ce, which came from the same run and covered decision 5 of docs/roadmap-driver-plan.md. Others include declined-box-000627-7999f5b8 (supervising-session restriction still in the roadmap plans) and declined-box-000990-1de662e4. Reopen if a supervising session or engine component is shown to have refused or limited a verdict or publish action because it followed decision 16.

- message class suggestion, origin automate-queue-rules-and-prompts, stage implement, outcome ok
- automate-queue-rules-and-prompts is in the merged set
- declined-box-001195-db1e82ce: same run, stale planning-doc decision wording, declined
- declined-box-000627-7999f5b8: stale supervising-session restriction in docs/roadmap.md and docs/roadmap-driver-plan.md, declined
- no runtime reader of docs/roadmap.md decision prose is cited

Message: box-001196-3fc75ed8
