---
id: tombstone-box-001175-888fc13b
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The antigravity-subagent-model-sync Check stage ended base_red. The full parallel integration suite also failed on merge base d28a0941, so the report asks for main to be fixed instead of the ticket. It names no failing test and gives no assertion, traceback or output. antigravity-subagent-model-sync has since merged.

This repeats the base-red integration-suite report already decided in declined record 000598 and tombstoned in records 001033, 001065, 001072, 001074 and 001172-001174. It names no failing test and gives no output, so nothing specific can be repaired, and the ticket it came from is now merged. Reopen only if a base-red report names a specific failing test with output that reproduces on current main.

- message: class failure_report, stage check, outcome base_red, merge base d28a0941, no test named or output given
- antigravity-subagent-model-sync is in the merged stem list
- declined-box-000598-4be912da covers the same base-red parallel integration suite report with no named test
- tombstone-box-001172/001173/001174 sent identical reports to declined-box-000598-4be912da

Message: box-001175-888fc13b
