---
id: tombstone-box-001207-cd815425
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The Check stage for box-policy-defaults-draft ended base_red. The whole parallel integration suite run also failed on merge base 92a446f3, so the report asks for main to be fixed instead of the ticket. It names no failing test and gives no assertion, traceback or output. box-policy-defaults-draft has since merged.

This is the same kind of report as declined record 000598, and records 001033, 001065, 001072, 001074 and 001172-001201 have already tombstoned other copies of it against that record. In each one, the full integration suite failed on the merge base as well, and the report names no failing test or output. The ticket here, box-policy-defaults-draft, is already merged, so nothing is held back. Reopen if a later report names a specific integration test that fails on current main and includes its output.

- message class failure_report, stage check, outcome base_red, merge base 92a446f3, no test named and no output
- box-policy-defaults-draft is in the merged set
- declined-box-000598-4be912da covers the same base-red integration suite report with no failing test named
- tombstones 001172-001201 link the same report form to declined-box-000598-4be912da

Message: box-001207-cd815425
