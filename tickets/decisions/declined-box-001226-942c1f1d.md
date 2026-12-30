---
id: declined-box-001226-942c1f1d
kind: declined
link: box-001226-942c1f1d
reopen_after_days: 30
---
After remove-roadmap-phase-gates merged, no engine code writes the `roadmap_gate` signal, but `clutch/journal.py` (line 71) still lists it in SIGNAL_NAMES, and `clutch/events.py` (lines 25 and 48) still reads it. So `test_every_engine_signal_name_is_listed` in tests/integration/test_vocabularies.py, which requires SIGNAL_NAMES to equal the set of names the engine emits, cannot pass on main. The retire-host-core-and-file-intake-journal-evidence Implement run reported this as a premise failure.

The mismatch is real, but it does not break anything at runtime. That test module sets `pytestmark = pytest.mark.disk_io_skip` (line 21), so the conftest hook skips it and it does not turn the integration gate red on main. Keeping an unused name in SIGNAL_NAMES only means the journal would accept a signal nobody writes. The events.py branch that reads it never fires, because nothing writes the signal. Removing the name, the dead consumer branch and its pin in tests/integration/test_closed_sets.py (line 231) is cleanup, which the admission bar declines. Reopen if the vocabulary test is moved out of the skip and makes Check or the integration gate fail on main, or if a `roadmap_gate` signal is shown to cause wrong behavior in events or status output.

- clutch/journal.py:71 lists "roadmap_gate" in SIGNAL_NAMES
- the only uses of roadmap_gate under clutch/ are the SIGNAL_NAMES entry and two read sites in clutch/events.py (lines 25 and 48); nothing writes the signal
- tests/integration/test_vocabularies.py:116 asserts that the emitted signal names equal SIGNAL_NAMES minus hardening_round
- tests/integration/test_vocabularies.py:21 sets pytestmark = pytest.mark.disk_io_skip, so the conftest hook skips the module
- tests/integration/test_closed_sets.py:231 pins roadmap_gate in the closed set
- remove-roadmap-phase-gates is in the merged set

Message: box-001226-942c1f1d
