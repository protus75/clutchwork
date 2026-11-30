---
id: declined-box-001186-83eba4bf
kind: declined
link: box-001186-83eba4bf
reopen_after_days: 30
---
An Implement run of antigravity-auto-open-dashboard, which ended ok, reported that README.md's list of files in the Antigravity plugin bundle left out the new rules/AGENTS.md. README.md was outside the ticket's scope fence, so the run did not edit it.

On current main the gap is already closed. Line 128 of README.md lists `rules/AGENTS.md` among the plugin bundle files and describes the rule that opens the dashboard. Nothing is still wrong at runtime or in the docs, so no ticket is needed. Reopen only if a later change drops `rules/AGENTS.md` from the bundle list in README.md while the bundle still ships it.

- README.md:128 lists `plugin.json`, `mcp_config.json`, `hooks.json`, `assets/logo.png`, `rules/AGENTS.md`, and `skills/clutch-*/SKILL.md`
- README.md:128 says the rule opens the dashboard on the tickets tab after a chat drafts and lints a ticket
- antigravity-auto-open-dashboard is in the merged set
- The message comes from an Implement run that ended ok and reports only a documentation gap outside its fence

Message: box-001186-83eba4bf
