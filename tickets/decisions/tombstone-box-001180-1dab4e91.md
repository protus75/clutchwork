---
id: tombstone-box-001180-1dab4e91
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
The mcp-dashboard-ux-parity Check stage ended base_red. The full parallel integration suite run also failed on merge base 64e84a24, so the report asks for main to be fixed instead of the ticket. It does not name a failing test and has no assertion, traceback or output. mcp-dashboard-ux-parity has since merged.

This repeats the report that declined record 000598 already settled: a base_red result from the full integration suite that names no test, gives no output and states no cause. Records 001172 to 001175 and 001179 tombstoned the same report from other merge bases. The origin ticket mcp-dashboard-ux-parity is now in the merged set, so nothing is still blocked. Reopen if a report names the failing integration test and includes its assertion or traceback on a current main commit.

- message class failure_report, stage check, outcome base_red, origin mcp-dashboard-ux-parity, merge base 64e84a24
- the message names no failing test and gives no output
- declined-box-000598-4be912da covers the same unspecific base_red report from the full integration suite
- tombstone-box-001179-91fe2f27 and tombstone-box-001172..001175 linked identical reports to declined-box-000598-4be912da
- mcp-dashboard-ux-parity appears in the merged stems list

Message: box-001180-1dab4e91
