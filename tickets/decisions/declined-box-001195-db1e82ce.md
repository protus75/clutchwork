---
id: declined-box-001195-db1e82ce
kind: declined
link: box-001195-db1e82ce
reopen_after_days: 30
---
While implementing automate-queue-rules-and-prompts, the agent found that decision 5 of the planning document docs/roadmap-driver-plan.md still says fixes for causes found by diagnosis are never authored. The merged change files queue blockers as immediate P0 tickets, so the plan's wording now contradicts current behavior. The run ended ok.

This is a mismatch between a forward-looking planning document and the merged code. It names no wrong runtime behavior: the engine and the shipped prompts follow the merged automate-queue-rules-and-prompts change, not the plan text. The registry has declined many stale roadmap-driver-plan wording notes on the same grounds (for example 000526, 000530, 000646, 000990, 001130). Reopen if a run, prompt or supervising session reads decision 5 and refuses or skips authoring a P0 cause-fix ticket for a queue blocker.

- Message class suggestion, origin automate-queue-rules-and-prompts, stage implement, outcome ok
- automate-queue-rules-and-prompts is in the merged set
- Comparable declines of stale docs/roadmap-driver-plan.md wording: declined-box-000526-6842d927, declined-box-000530-c9630ad6, declined-box-000646-618509dc, declined-box-000990-1de662e4, declined-box-001130-6d860266

Message: box-001195-db1e82ce
