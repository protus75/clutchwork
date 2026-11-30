---
id: declined-box-001178-0b9c4410
kind: declined
link: box-001178-0b9c4410
reopen_after_days: 14
---
Check for mcp-dashboard-vscode-parity ended base_red. The ticket's Verification command (`./dev.py test` over tests/integration/test_mcp_app_dashboard.py, tests/unit/test_dev_ui_bundle.py and tests/unit/test_mcp_app_dashboard.py) also failed on merge base 4631c9b5, so the report asks for main to be fixed instead of the ticket. It names no failing test case, assertion, traceback or output, and mcp-dashboard-vscode-parity has since merged.

The report shows no current, reproducible failure. The ticket it came from is in the merged set, so its Check passed on a later attempt and the branch's versions of these dashboard and UI-bundle tests now run on main. The report gives no failing test id, assertion, traceback or output. Nothing shows main is still red on these three files, as opposed to the base commit missing behavior the ticket added. It matches the earlier base_red reports declined for having no evidence (declined-box-001078-9c08d8a3, declined-box-000598-4be912da). Reopen if any of these three test files fails on current main, with the failing test id and its assertion or traceback attached.

- Message class failure_report, stage check, outcome base_red, origin mcp-dashboard-vscode-parity, merge base 4631c9b5; no output or test ids.
- mcp-dashboard-vscode-parity is in the merged stems list.
- All three named files exist on main: tests/integration/test_mcp_app_dashboard.py, tests/unit/test_dev_ui_bundle.py, tests/unit/test_mcp_app_dashboard.py.
- Earlier base_red reports with no named failure were declined: declined-box-001078-9c08d8a3, declined-box-000598-4be912da.
- Neighbor index unavailable (index_unreadable); not used as grounds.

Message: box-001178-0b9c4410
