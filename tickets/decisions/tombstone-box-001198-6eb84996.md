---
id: tombstone-box-001198-6eb84996
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The Check stage for automate-queue-rules-and-prompts ended base_red. The full parallel integration suite run (pytest tests/integration with clutch.testreport, -n auto) also failed on merge base d52c05e8, so the report asks for main to be fixed instead of the ticket. It names no failing test and gives no assertion, traceback or output. automate-queue-rules-and-prompts has since merged.

This is the same unspecific base-red report on the whole parallel integration suite that registry record 000598 declined, and records 001033, 001065, 001072, 001074 and 001172 to 001194 already linked to it. The report names no failing test and has no output, and the origin ticket automate-queue-rules-and-prompts is in the merged set. Reopen if a base-red report names a failing integration test with an assertion or traceback that reproduces on current main.

- message class failure_report, stage check, outcome base_red, origin automate-queue-rules-and-prompts
- the message summary names only the whole-suite command and merge base d52c05e8, with no failing test or output
- automate-queue-rules-and-prompts appears in the merged stems
- declined-box-000598-4be912da covers the same whole-suite base_red report with no named test
- tombstone-box-001192-936bfb58, tombstone-box-001193-2e1e8e1a and tombstone-box-001194-fc9a7d3d link identical reports to declined-box-000598-4be912da

Message: box-001198-6eb84996
