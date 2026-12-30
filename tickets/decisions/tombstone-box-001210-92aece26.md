---
id: tombstone-box-001210-92aece26
kind: tombstone
link: declined-box-001208-0ef82322
reopen_after_days: 30
---
docs/mcp-server-notes.md line 44 still says hosts need the managed block from `clutch host core`. The merged retire-host-core-and-file-intake-hostfiles change retired that command. The Implement run left the line alone because the file was outside its scope fence.

Registry record declined-box-001208-0ef82322 already decided this same stale line (docs/mcp-server-notes.md:44 naming the retired `clutch host core` managed block), reported from the same retire-host-core-and-file-intake-hostfiles run. This message adds no new runtime evidence. Reopen if a running verb or a shipped host guide sends operators to the retired command.

- Message: docs/mcp-server-notes.md:44 still says hosts require the managed block from clutch host core; outside the scope fence; origin retire-host-core-and-file-intake-hostfiles
- declined-box-001208-0ef82322 covers the same line and the same retired command
- retire-host-core-and-file-intake-hostfiles is in the merged set

Message: box-001210-92aece26
