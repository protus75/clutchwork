---
id: tombstone-box-001179-91fe2f27
kind: tombstone
link: declined-box-000598-4be912da
reopen_after_days: 30
---
Check for mcp-dashboard-vscode-parity ended base_red. The full parallel integration suite run also failed on merge base 4631c9b5, so the report asks for main to be fixed rather than the ticket. It names no failing test and includes no assertion, traceback or output. mcp-dashboard-vscode-parity has since merged.

This repeats a report the registry has already decided. Record declined-box-000598-4be912da covers the same thing: the whole parallel integration suite also failed on the merge base, and the report names no test and gives no output. Records 001033, 001065, 001072, 001074 and 001172-001175 were tombstoned to that record for the same reason. The ticket has merged, so nothing is still blocked. Reopen if a later base_red report names a failing integration test with output that reproduces on current main.

- Message class failure_report, stage check, outcome base_red, origin mcp-dashboard-vscode-parity, merge base 4631c9b5
- Summary names only the whole-suite command and gives no failing test, assertion or output
- mcp-dashboard-vscode-parity is in the merged stems list
- Registry declined-box-000598-4be912da covers the same base_red whole-suite report that has no named test
- Tombstones 001172-001175 send the same kind of report to declined-box-000598-4be912da
- Neighbor index unavailable (index_unreadable)

Message: box-001179-91fe2f27
