---
id: tombstone-box-001203-1ff4169d
kind: tombstone
link: declined-box-001200-3e75784e
reopen_after_days: 30
---
Once remove-roadmap-phase-gates merged, the planning document docs/antigravity-plan.md still tells operators to use the roadmap gate and accept commands that the change removed. This is stale wording in a plan document that looks ahead. It does not describe any wrong runtime behavior.

This repeats registry record declined-box-001200-3e75784e. That record came from the same remove-roadmap-phase-gates Implement run and covers the same docs/antigravity-plan.md wording about removed roadmap commands and release gates. Record tombstone-box-001202-ba040fcd already linked another copy of it there. Reopen only if an operator or agent actually runs a removed command because of this document and a run goes wrong as a result.

- declined-box-001200-3e75784e: same run (remove-roadmap-phase-gates), same file (docs/antigravity-plan.md), same removed roadmap commands
- tombstone-box-001202-ba040fcd: an earlier duplicate linked to declined-box-001200-3e75784e
- remove-roadmap-phase-gates is in the merged set; message outcome is ok and names no runtime failure

Message: box-001203-1ff4169d
