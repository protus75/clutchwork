---
id: declined-box-001176-e08d284f
kind: declined
link: box-001176-e08d284f
reopen_after_days: 30
---
After mcp-dashboard-vscode-parity merged, its Implement run reported that the planning document docs/antigravity-plan.md still describes dashboard tabs and a Details artifact row that the change removed. The run could not update the plan because the file was outside its scope fence.

This is only stale wording in a forward-looking planning document. No runtime behavior is wrong, because the engine and dashboard do not read that text. Earlier records turned down the same kind of report for docs/antigravity-plan.md (declined-box-001154-a6e797fc, declined-box-001157-4d6a9f8b, declined-box-001161-4ece8026, declined-box-001171-d1e45337) and for other plan documents. Reopen this if an engine stage, prompt or gate starts reading the dashboard description in docs/antigravity-plan.md as authority and acts wrongly because of it.

- Message class suggestion, origin mcp-dashboard-vscode-parity, stage implement, outcome ok, so the run succeeded.
- The message describes only a wording mismatch between docs/antigravity-plan.md and the merged dashboard layout. It names no incorrect runtime behavior.
- Earlier stale-wording reports about docs/antigravity-plan.md were declined: declined-box-001154-a6e797fc, declined-box-001157-4d6a9f8b, declined-box-001161-4ece8026, declined-box-001171-d1e45337.
- mcp-dashboard-vscode-parity is in the merged set.

Message: box-001176-e08d284f
