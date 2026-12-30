---
id: declined-box-001224-3e181a8c
kind: declined
link: box-001224-3e181a8c
reopen_after_days: 30
---
A note from the retire-host-core-and-file-intake-lift Implement run says escape attribution in clutch/triage.py still depends on old lift completions, so tickets merged after the lift was retired could never get attribution. Current main does not support this: attribute_escape reads only events that the engine still writes.

On current main, attribute_escape (clutch/triage.py:168-214) and _passed_surfaces (clutch/triage.py:124-165) read three kinds of journal evidence: the `ticket-plane/<stem>/author` completion, `merge/<stem>/<n>` completions, and the `check_invoice` and `review_record` signals. All of these are still written. clutch/author.py:561 writes the author completion, clutch/mergequeue.py records the merge completion, and clutch/stages.py:1895 and :1990 append the two signals. Nothing in triage.py reads a lift completion or a lifted artifact. The message names no bug report whose attribution failed, gives no journal evidence and shows no harmed run. It describes a gap that does not exist in the current code. Reopen if a resolved bug_report ticket merged after the lift retirement gets `Attribution unavailable` even though its merge, check_invoice and review_record evidence is in the journal, or if the run logs `escape_attribution_incomplete` because lift evidence is missing.

- clutch/triage.py:183 reads the `ticket-plane/{stem}/author` completion, which clutch/author.py:561 still writes
- clutch/triage.py:137 matches `merge/{stem}/[0-9]+` completions, which clutch/mergequeue.py still records
- clutch/triage.py:150 reads `check_invoice` and `review_record` journal signals, which clutch/stages.py:1895 and :1990 still append
- no lift key or lifted-artifact read appears in clutch/triage.py
- the message gives no box id, journal event or failed attribution

Message: box-001224-3e181a8c
