---
id: tombstone-box-001192-936bfb58
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
Check for mergequeue-reset-branch-on-incomplete-admit ended base_red. The full parallel integration suite run also failed on merge base ee0edce1, so the report asks for main to be fixed instead of the ticket. The report names no failing test and gives no assertion, traceback or output. mergequeue-reset-branch-on-incomplete-admit has since merged.

This is the same kind of report that registry record declined-box-000598-4be912da already settled: a base_red result for the whole parallel integration suite with no failing test, assertion or output. Records 001033, 001065, 001072, 001074 and 001172-001180 already tombstoned the same pattern to that record. The origin ticket is in the merged set. Reopen if a later base_red report names a failing integration test on main with its output.

- message class failure_report, stage check, outcome base_red, origin mergequeue-reset-branch-on-incomplete-admit
- mergequeue-reset-branch-on-incomplete-admit is in the merged stems list
- declined-box-000598-4be912da covers a whole-suite integration base_red report with no named test or output
- tombstones 001033, 001072, 001074, 001172-001180 link identical reports to declined-box-000598-4be912da

Message: box-001192-936bfb58
