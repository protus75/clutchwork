---
id: tombstone-box-001193-2e1e8e1a
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The Check stage for invoice-tolerant-reader ended base_red. The full parallel integration suite run (pytest tests/integration with clutch.testreport, -n auto) also failed on merge base c6bd150b, so the report asks for main to be fixed instead of the ticket. It names no failing test and gives no assertion, traceback or output. invoice-tolerant-reader has since merged.

This is the same base_red report on the whole parallel integration suite that declined record 000598 covers. Records 001033, 001065, 001072, 001074 and 001172-001192 already tombstoned identical reports to it. The report names no failing test and has no output. invoice-tolerant-reader is in the merged set. Reopen if a later base_red report names a specific failing integration test with its assertion or traceback, and that test still fails on current main.

- message class failure_report, stage check, outcome base_red, merge base c6bd150b, no failing test or output named
- declined-box-000598-4be912da covers the same unnamed whole-integration-suite base_red report
- tombstones 001033, 001065, 001072, 001074, 001172-001175, 001179, 001180, 001192 link identical reports to 000598
- invoice-tolerant-reader appears in the merged stems list

Message: box-001193-2e1e8e1a
