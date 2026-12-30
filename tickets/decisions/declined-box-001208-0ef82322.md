---
id: declined-box-001208-0ef82322
kind: declined
link: box-001208-0ef82322
reopen_after_days: 30
---
Line 44 of docs/mcp-server-notes.md still says a host needs the managed rules block from `clutch host core`. The merged retire-host-core-and-file-intake-hostfiles change retired that command. The Implement run, which ended ok, could not fix the line because the file was outside its scope fence.

docs/mcp-server-notes.md is a planning document (meta kind: plan). Its header says it holds exploratory chat notes from 2026-11-19 that were never decided, ticketed or built. The stale line names a retired command, but no runtime path, gate or shipped guide reads that file, so no wrong runtime behavior can result. Earlier stale-plan-wording reports, such as declined-box-001199-c786c859 and declined-box-001200-3e75784e, were declined for the same reason. Reopen if a shipped host guide, a prompt spec or an engine string tells operators or agents to run `clutch host core`, or if this document becomes a source that a gate or prompt reads.

- docs/mcp-server-notes.md:3 meta kind: plan
- docs/mcp-server-notes.md:12 'Status: exploratory notes ... Nothing is decided, ticketed, or built. Not on the roadmap.'
- docs/mcp-server-notes.md:44 names `clutch host core` in a 'host still needs' bullet
- retire-host-core-and-file-intake-hostfiles is in the merged set
- Precedent: declined-box-001199-c786c859, declined-box-001200-3e75784e (stale wording in plan documents after a merged removal)

Message: box-001208-0ef82322
