---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- none

## Context
- clutch/ui/app.js
- tests/mcp_app_dashboard.js
- tests/integration/test_mcp_app_dashboard.py

## Goal / Why
Place the Suggestion Box action bar (`boxActions`, which holds **Bulk Triage** as well as selection-based **Triage** and **Dismiss** buttons) near the top of the **Suggestion Box** section in the Antigravity MCP App dashboard (`clutch/ui/app.js`) — immediately below `boxHeader` and above `boxList` — instead of at the bottom below `boxList`. Because `.section-body` is a fixed-height scrollable container (`200px`), appending `boxActions` after `boxList` hides **Bulk Triage** off-screen below the message rows whenever the box has more than a few items, making it hard to discover (especially when the engine is stopped and the `.top-bar` **Bulk Triage** button is hidden).

## Boundary contract

### Suggestion Box section layout
- disposition: extend
- owner: clutch/ui/app.js
- consumers: Antigravity MCP App dashboard users and `tests/mcp_app_dashboard.js`
- observable change: Inside `bodies.box` (`[data-section="box"] > .section-body`), child order becomes `boxHeader` (`.view-header`), `boxActions` (`.toolbar` containing **Bulk Triage** and selected-item **Triage** / **Dismiss** buttons), `boxList`, and `historyFooters.resolvedBox` (`.history-footer`), rather than placing `boxActions` after `boxList`.
- compatibility: All existing `boxActions` button labels, visibility conditions, MCP tool invocations (`clutch_box_triage`, `clutch_box_dismiss`), `.top-bar` **Bulk Triage** behavior, `boxHeader`, `boxList`, and `historyFooters.resolvedBox` remain unchanged.
- acceptance: `boxActions` (containing **Bulk Triage** when `snap.boxCounts.pending > 0`) appears after `boxHeader` and before `boxList` inside the Suggestion Box `.section-body`, and clicking **Bulk Triage** inside `boxActions` still invokes `clutch_box_triage` with `{ ids: [] }`.
- tests: `tests/mcp_app_dashboard.js` exercised via `./dev.py test tests/integration/test_mcp_app_dashboard.py`
- post-merge source of truth: clutch/ui/app.js

## Scope in / Scope out
Scope in:
- In `clutch/ui/app.js`:
  - Change `bodies.box.append(boxHeader, boxList, boxActions, historyFooters.resolvedBox)` to `bodies.box.append(boxHeader, boxActions, boxList, historyFooters.resolvedBox)`.
- In `tests/mcp_app_dashboard.js`:
  - Assert that inside `section('box').children[1]` (`.section-body`), `boxActions` (the `.toolbar` containing `Bulk Triage` when `snap.boxCounts.pending > 0`) appears immediately after `boxHeader` (`.view-header`) and before `boxList` (the container holding the box rows), and before `historyFooters.resolvedBox` (`.history-footer`).
  - Assert that clicking the `Bulk Triage` button inside `section('box')` invokes `clutch_box_triage` with `{ ids: [] }` and triggers a snapshot refresh.

Scope out:
- No changes to `.top-bar` **Bulk Triage** behavior or visibility rules.
- No changes to `clutch/ui/dashboard.css`, `clutch/mcp.py`, `clutch/triage.py`, `clutch/observe.py`, `clutch/help.py`, or `vscode-clutchwork/`.
- Do not commit `clutch/ui/dashboard.html` (it is a gitignored build artifact built by `dev.build_ui_bundle`).

## Scope fence
- clutch/ui/app.js
- tests/mcp_app_dashboard.js

## Acceptance criteria
1. Inside the `Suggestion Box` section body (`section('box').children[1]`), the `.toolbar` element (`boxActions`, containing `Bulk Triage` when `snap.boxCounts.pending > 0`) is positioned after `.view-header` (`boxHeader`) and before `boxList` (the element containing box rows such as `id='one'`), not after `boxList` at the bottom of the section, verified by `./dev.py test tests/integration/test_mcp_app_dashboard.py`.
2. `historyFooters.resolvedBox` (`.history-footer`) remains after `boxList` at the bottom of `section('box').children[1]`, rather than moving above `boxList`, verified by `./dev.py test tests/integration/test_mcp_app_dashboard.py`.
3. Clicking `Bulk Triage` inside `section('box')` invokes `clutch_box_triage` with `{ ids: [] }` and refreshes `clutch_app_snapshot`, rather than becoming a no-op or sending non-empty `ids`, verified by `./dev.py test tests/integration/test_mcp_app_dashboard.py`.
4. `clutch/ui/dashboard.html` bundles cleanly from `clutch/ui/app.js` via `dev.build_ui_bundle` and passes all existing dashboard checks (including `.top-bar` `Bulk Triage`, box selection `Triage`/`Dismiss`, and history footer tests) without regressions, verified by `./dev.py test tests/integration/test_mcp_app_dashboard.py` and `./dev.py test tests/integration/test_mcp_app_dashboard_history.py`.

## Verification
```
./dev.py test tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py
```

## Definition of rejected
- `boxActions` remains after `boxList` inside `bodies.box` or moves outside `section('box')`.
- Moving `boxActions` breaks `.top-bar` `Bulk Triage`, selection-based `Triage`/`Dismiss`, or `historyFooters.resolvedBox` placement.
- Changes leak outside `clutch/ui/app.js` and `tests/mcp_app_dashboard.js`.

## Time budget
- expected: 6m
- stuck: 12m
