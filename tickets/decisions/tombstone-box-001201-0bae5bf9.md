---
id: tombstone-box-001201-0bae5bf9
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The Check stage for remove-roadmap-phase-gates ended base_red. The full parallel integration suite run (pytest tests/integration with clutch.testreport, -n auto) also failed on merge base a523bc46, so the report asks for main to be fixed instead of the ticket. The report names no failing test and gives no assertion, traceback or output. remove-roadmap-phase-gates has since merged.

Registry record 000598 already covers this report: a whole-suite integration base_red on a merge base, with no failing test or output named. Records 001172-001175, 001179, 001180 and 001192-001198 tombstoned the same report from other tickets to that record. remove-roadmap-phase-gates is in the merged set, so nothing is still blocked. Reopen if a report names a specific integration test that fails on current main, with assertion or traceback output.

- message: failure_report, stage check, outcome base_red, origin remove-roadmap-phase-gates, merge base a523bc46, no failing test named
- decision declined-box-000598-4be912da: same whole-suite integration base_red with no named test or output
- decision tombstone-box-001198-6eb84996 and earlier tombstones link identical reports to declined-box-000598-4be912da
- merged stems include remove-roadmap-phase-gates

Message: box-001201-0bae5bf9
