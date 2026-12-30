---
id: declined-box-001197-030d0dcf
kind: declined
link: box-001197-030d0dcf
reopen_after_days: 30
---
The automate-queue-rules-and-prompts Implement run ended ok and reported that section 5 of the planning document docs/antigravity-plan.md still has subagents running phase-closing reviews and roadmap gates. The shipped prompts no longer include those steps, so the plan's wording is out of date.

This is a wording mismatch in a forward-looking planning document. The engine never reads docs/antigravity-plan.md at runtime, and the message names no wrong runtime behavior, failed run or bad decision that this stale text caused. Earlier stale-plan notes about this same document were declined for the same reason (001154, 001157, 001161, 001171, 001176), as were the two sibling notes from this run (001195, 001196). Reopen if an agent or supervising session is shown to follow section 5 and run a removed phase-closing review or roadmap gate.

- message class suggestion, origin automate-queue-rules-and-prompts, stage implement, outcome ok
- automate-queue-rules-and-prompts is in the merged set
- declined-box-001161-4ece8026 and declined-box-001176-e08d284f declined stale wording in docs/antigravity-plan.md with no runtime harm
- declined-box-001195-db1e82ce and declined-box-001196-3fc75ed8 declined sibling stale-plan notes from the same run

Message: box-001197-030d0dcf
