---
id: tombstone-box-001181-c4d3edba
kind: tombstone
link: ui-bundle-worktree-node-modules
reopen_after_days: 30
---
The mcp-dashboard-ux-parity run reported that ticket worktrees have no node_modules of their own, so the dashboard bundle check could not find esbuild and failed. The note asks for worktree provisioning to supply the JavaScript dependencies so this kind of failure stops.

The merged ticket ui-bundle-worktree-node-modules already fixes this exact failure. It was written to run before mcp-dashboard-ux-parity. It changes dev.build_ui_bundle so that, inside a linked git worktree with no node_modules, it follows the worktree's gitdir pointer back to the main checkout. It then runs esbuild from the main checkout's node_modules and sets NODE_PATH to that folder, so the dashboard bundle builds inside ticket worktrees. The note suggests copying the dependencies into each worktree instead, but the harm it describes, bundle checks failing in worktrees, is already gone. It cites no new failure since that merge. Reopen if a dashboard bundle check fails again in a ticket worktree with a missing-esbuild error after ui-bundle-worktree-node-modules merged.

- Message origin: mcp-dashboard-ux-parity at the implement stage, outcome ok. That ticket is in the merged set.
- tickets/ui-bundle-worktree-node-modules/ticket.md Goal: fix dev.build_ui_bundle so it finds node_modules/.bin/esbuild and sets NODE_PATH from the main checkout when run inside a linked git worktree; its Runs before section lists mcp-dashboard-ux-parity.
- ui-bundle-worktree-node-modules is in the merged set.
- Neighbor index unavailable (index_unreadable); the decision rests on the ticket I read.

Message: box-001181-c4d3edba
