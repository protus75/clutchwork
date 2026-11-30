---
id: tombstone-box-001173-29a1603a
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The Check stage for antigravity-plan-status-070 ended base_red. The whole parallel integration suite run also failed on merge base c9ea7d12, so the report asks for main to be fixed instead of the ticket. It names no failing test and gives no assertion, traceback or output. antigravity-plan-status-070 has since merged.

This repeats the generic whole-integration-suite base_red report that record 000598 already declined, and records 001033, 001065, 001072, 001074 and 001172 already tombstoned to it. It names no failing test, error or cause. The originating ticket has merged, so no blocked run is left to repair. Reopen if a base_red report names a specific failing integration test with an assertion or traceback that reproduces on current main.

- message class failure_report, stage check, outcome base_red, origin antigravity-plan-status-070
- antigravity-plan-status-070 is in the merged stems list
- the report names no failing test and includes no assertion, traceback or output
- declined-box-000598-4be912da covers the same unnamed whole-suite base_red report; tombstone-box-001172-96b8d4e7 and others link to it

Message: box-001173-29a1603a
