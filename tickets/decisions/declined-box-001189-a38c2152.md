---
id: declined-box-001189-a38c2152
kind: declined
link: box-001189-a38c2152
reopen_after_days: 30
---
The ticket-lint-host-hygiene Implement run ended ok. It reported that docs/how-clutch-works.md says ticket lint writes no files, but a command configured by the host can write files during lint. The document was outside the ticket's scope fence, so the run left it unchanged.

This is a mismatch between the document's wording and the code. It does not show any wrong runtime behavior. The run ended ok, and the message names no run, operator decision or command that went wrong because of the sentence. It cites no line, no host command that wrote a file, and no harm. The registry declines the same kind of note many times, for example 000998, 001007, 001060 and 001145: a design doc made slightly stale by a merged change, reported by a run fenced out of the doc. Reopen within 30 days if evidence shows a run or operator acted wrongly because they relied on lint writing no files. Examples would be a dirty checkout or a refused merge caused by lint output, or an engine path that runs lint where it assumes lint has no side effects.

- message class suggestion, stage implement, outcome ok, origin ticket-lint-host-hygiene
- ticket-lint-host-hygiene is in the merged set
- no failing test, run, journal event or harmful outcome is cited
- the same kind of out-of-fence doc-staleness note is declined in records 000998, 001007, 001060, 001145
- neighbors index unavailable (index_unreadable); not used as grounds

Message: box-001189-a38c2152
