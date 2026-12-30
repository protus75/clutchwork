---
id: tombstone-box-001227-7e37d9c8
kind: tombstone
link: declined-box-001226-942c1f1d
reopen_after_days: 30
---
The retire-host-core-and-file-intake-journal-evidence Implement run, which ended ok, reports again that `roadmap_gate` is still listed in SIGNAL_NAMES even though no engine code emits it any more. The engine signal scan therefore leaves it out, and the vocabulary test comparing the two sets cannot pass. The report reproduces this on base 6f9a91709 and says it was already filed as box-001226-942c1f1d.

This is the same defect that registry record declined-box-001226-942c1f1d already covers, and the message names that record itself. Current main still matches that report. `clutch/journal.py:71` lists `roadmap_gate` in SIGNAL_NAMES and `clutch/events.py` lines 25 and 48 still read it, while no file under clutch/ emits it. The report adds only the base commit it reproduced on, with no new runtime harm and no other affected path. Reopen if an engine stage or a ticket's Check fails because of this mismatch, with the failing output attached.

- Message summary names box-001226-942c1f1d as the earlier tracking of the same defect
- declined-box-001226-942c1f1d: same SIGNAL_NAMES vs emitted-signal mismatch for roadmap_gate after remove-roadmap-phase-gates
- grep on current main: clutch/journal.py:71 lists roadmap_gate; clutch/events.py:25,48 read it; no emitter under clutch/
- Outcome ok; no new harmed run or failing gate output supplied

Message: box-001227-7e37d9c8
