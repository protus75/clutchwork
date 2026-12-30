# ClutchWork chat workflow

Load the `clutchwork` MCP tools. Check `clutch_service_status` and use
`clutch_project_list` to match the repository path to a registered project.
Open `clutch_open_dashboard` to check for work already queued or running.

Never edit application code directly on `main` unless the user explicitly
asks to edit `main` or do it inline this turn. Limit an inline edit to the
requested change. Otherwise choose the path that fits the request.

## Planned changes

Write or revise a Markdown plan in `<project>/docs/`. For designs spanning
repositories, use `<workspace>/docs/`. Agree on the behavior, project owners
and dependencies with the user. Keep iterating there while decisions are open.
Once settled, get `clutch_prompt(kind="fold")` and explicitly call
`clutch_roadmap_fold` to preview and apply the plan.

## Urgent bugs, small tweaks and ad-hoc tasks

Call `clutch_impromptu_add` with the project slug, a unique stem, kind,
priority and content describing the change and how to verify it. For a
recurring bug, queue the smallest fix for the reported instance first.
Add a separate cause row describing how to prevent recurrence across cases.

Review queue state with `clutch_open_dashboard`. Keep project `AGENTS.md`
and `CLAUDE.md` for project rules. Leave Clutch workflow instructions in MCP.
