# ClutchWork chat workflow

Load the `clutchwork` MCP tools. Check `clutch_service_status` and use
`clutch_project_list` to match the repository path to a registered project.
Open `clutch_open_dashboard` to check for work already queued or running.

Never edit application code directly on `main` unless the user explicitly
asks to edit `main` or do it inline this turn (for example, brand-new doc
files or changes that would lose context). Limit an inline edit to the
requested change. Otherwise choose the path that fits the request.

## Open questions with the user

When there are open questions to settle before acting:
- Walk through them **one question at a time** and wait until all questions
  are answered before making changes.
- Write **only in plain English** (no code jargon or internal symbol names
  unless the user needs them).
- For each question, include only: the **Overview**, **Why it's needed**,
  and **Choices**.
- Use **Number then Letter** labeling (`1.` with `a.`, `b.`, `c.`) and mark
  the AI's recommended option with `(Recommended)`.

## Planned changes

Write or revise a Markdown plan in `<project>/docs/`. For designs spanning
repositories, use `<workspace>/docs/`. Agree on the behavior, project owners
and dependencies with the user. Keep iterating there while decisions are open.
Once settled, get `clutch_prompt(kind="fold")` and explicitly call
`clutch_roadmap_fold` to preview and apply the plan.

## Urgent bugs, small tweaks, rule changes and ad-hoc tasks

Call `clutch_impromptu_add` with the project slug, a unique stem, kind,
priority and content describing the change and how to verify it. Use
impromptu tasks (not the roadmap) for small, non-spec changes such as rule
updates. For a recurring bug, queue the smallest fix for the reported
instance first. Add a separate cause row describing how to prevent recurrence
across cases.

Review queue state with `clutch_open_dashboard`. Keep project `AGENTS.md`
and `CLAUDE.md` for project rules. Leave Clutch workflow instructions in MCP.
