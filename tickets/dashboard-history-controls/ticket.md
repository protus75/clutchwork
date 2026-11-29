---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
- bound-snapshot-status-history

## Context
- clutch/mcp.py::ClutchMCPServer.call_tool
- clutch/ui/app.js
- clutch/ui/dashboard.css
- dev.py::build_ui_bundle
- tests/unit/test_mcp_ui_state_and_config.py
- tests/unit/test_mcp_app_dedup_payload.py
- tests/integration/test_mcp_app_dashboard.py
- tests/integration/test_mcp_dashboard_wheel.py
- tests/mcp_app_dashboard.js

## Goal / Why
Add per-list history controls to the Antigravity dashboard so operators can adjust how much history (`merged` tickets, `resolved` Suggestion Box items, and `recent steps`) `clutch_app_snapshot` loads, both from Settings and via inline "Show more" / "Show all" controls when a list is truncated.

With `bound-snapshot-status-history` defaulting each list to `20` items and reporting `snap.history` (`shown`, `total`, `limit`), operators need an interactive way inside the dashboard to expand or shrink history on demand without editing `config.yaml` or dropping to the CLI.

## Boundary contract
### Dashboard UI state (`clutch_app_ui_state`)
- disposition: extend
- owner: clutch/mcp.py
- consumers: `clutch/ui/app.js`
- observable change: `clutch_app_ui_state` includes `historyLimits: {"merged": 20, "resolvedBox": 20, "steps": 20}` by default and persists updates for those three keys. Each value accepts a non-negative integer (`>= 0`, excluding booleans) or `"all"`; invalid keys or values are ignored and fall back to the default `20`.
- compatibility: Existing state files without `historyLimits` load with defaults `{"merged": 20, "resolvedBox": 20, "steps": 20}`; existing keys (`order`, `open`, `heights`, `refreshSeconds`, `statsWindow`, `playAction`, `recentRepos`, `saved`) are unchanged.
- acceptance: `clutch_app_ui_state` defaults `historyLimits` to `20` each, persists valid integer and `"all"` updates, and ignores invalid values (`-1`, `true`, `"bad"`, unknown keys).
- tests: `tests/unit/test_mcp_ui_state_history_limits.py`, `tests/unit/test_mcp_ui_state_and_config.py`, `tests/unit/test_mcp_app_dedup_payload.py`
- post-merge source of truth: clutch/mcp.py

### Dashboard history UI (`clutch/ui/app.js`)
- disposition: extend
- owner: clutch/ui/app.js
- consumers: Antigravity MCP App dashboard (the single-file bundle built by `dev.build_ui_bundle`)
- observable change: The dashboard passes `{merged_limit: historyLimits.merged, resolved_box_limit: historyLimits.resolvedBox, steps_limit: historyLimits.steps}` on every `clutch_app_snapshot` call, matching the `int | Literal["all"] | None` parameter contract delivered by `bound-snapshot-status-history` (each value is sent as a non-negative integer or the literal string `"all"`). Settings adds three persisted selectors (`Merged tickets history`, `Resolved box history`, `Recent steps history`) with options `0`, `20`, `50`, `100`, `all` (plus any current custom integer value). Beneath Tickets, Suggestion Box, and Recent Steps, the dashboard reads `snap.history.merged`, `snap.history.resolvedBox`, and `snap.history.steps` respectively (each `{shown: number, total: number, limit: number | null}` as delivered by `bound-snapshot-status-history`); when `shown < total`, a footer renders `"Showing <shown> of <total>"` with `Show more` (adds `50` to `shown`, capped at `total`, persists, and refreshes) and `Show all` (sets that key to `"all"`, persists, and refreshes); when `snap.history?.[key]` is absent or `shown >= total`, the footer is hidden.
- compatibility: Snapshots without a `history` field still render cleanly with no footer. All display counts come directly from `snap.history` (no client-side filtering or counting of history totals).
- acceptance: Changing any Settings selector or clicking `Show more` / `Show all` updates `clutch_app_ui_state` and calls `clutch_app_snapshot` with the updated limit; the footer disappears when `shown >= total`.
- tests: `tests/integration/test_mcp_app_dashboard_history.py`, `tests/mcp_app_dashboard_history.js`, `tests/integration/test_mcp_app_dashboard.py`
- post-merge source of truth: clutch/ui/app.js

## Scope in / Scope out
Scope in:
- `clutch/mcp.py`: extend `clutch_app_ui_state` defaults and merge validation to store `historyLimits` (`merged`, `resolvedBox`, `steps`, each `int >= 0` or `"all"`, default `20`).
- `clutch/ui/app.js`: hydrate `historyLimits` from `clutch_app_ui_state`, pass `merged_limit`, `resolved_box_limit`, and `steps_limit` to `clutch_app_snapshot`, add the three Settings selectors, and render/hide the per-section truncation footer (`Showing <shown> of <total>`, `Show more`, `Show all`) for Tickets (`merged`), Suggestion Box (`resolvedBox`), and Recent Steps (`steps`) based strictly on `snap.history`.
- `clutch/ui/dashboard.css`: style the compact history footer row (`.history-footer`).
- Tests: add `tests/unit/test_mcp_ui_state_history_limits.py`, `tests/mcp_app_dashboard_history.js`, and `tests/integration/test_mcp_app_dashboard_history.py`. The new integration test builds the bundle into `tmp_path` with `dev.build_ui_bundle`, the same way `tests/integration/test_mcp_app_dashboard.py` does.
- `tests/unit/test_mcp_app_dedup_payload.py`: add only `"historyLimits": {"merged": 20, "resolvedBox": 20, "steps": 20}` to the expected default `clutch_app_ui_state` dict in `test_app_success[clutch_app_ui_state]`, which pins the exact default UI-state dict.
- `tests/integration/conftest.py`: add only the name `test_mcp_app_dashboard_history.py` to `REAL_IO_TESTS`, alongside `test_mcp_app_dashboard.py` and `test_mcp_dashboard_wheel.py`, so its Node harness can run under the integration I/O guard.

Scope out:
- `clutch/ui/dashboard.html`: it is a generated build output ignored by `.gitignore` (line 10); it is never committed or force-added. Tests build the bundle into a temporary directory.
- Backend snapshot/status limit logic (`bound-snapshot-status-history`).
- MCP app-only response deduplication (`mcp-app-dedup-payload`); `tests/unit/test_mcp_app_dedup_payload.py` changes only its expected default UI-state dict.
- Any changes to `vscode-clutchwork/`.
- Any other change to the I/O guard or `REAL_IO_TESTS` in `tests/integration/conftest.py`.

## Scope fence
- clutch/mcp.py
- clutch/ui/app.js
- clutch/ui/dashboard.css
- tests/integration/conftest.py
- tests/unit/test_mcp_app_dedup_payload.py
- tests/unit/test_mcp_ui_state_history_limits.py
- tests/mcp_app_dashboard_history.js
- tests/integration/test_mcp_app_dashboard_history.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_mcp_ui_state_history_limits.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_app_dedup_payload.py` passes and proves that `clutch_app_ui_state` returns `historyLimits == {"merged": 20, "resolvedBox": 20, "steps": 20}` by default, persists `0`, positive integers, and `"all"`, and ignores `-1`, `True`, `"bad"`, and unknown keys (rather than storing invalid limits or dropping defaults), and that the pinned default UI-state dict in `test_mcp_app_dedup_payload.py` includes the `historyLimits` defaults.
2. `./dev.py test tests/integration/test_mcp_app_dashboard_history.py` passes under the integration I/O guard (with the file registered in `REAL_IO_TESTS`) and proves against a bundle built by `dev.build_ui_bundle` that `clutch_app_snapshot` is called with `{merged_limit, resolved_box_limit, steps_limit}` from hydrated `historyLimits`, changing a Settings selector persists the new value and refreshes with it, clicking `Show more` increases only that list's limit by 50 (capped at `total`), clicking `Show all` sets only that list's limit to `"all"`, and the footer is hidden when `shown >= total` (rather than staying visible or mutating other lists' limits).
3. `./dev.py test tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_dashboard_wheel.py` exits 0, proving existing dashboard behavior and the bundle built from the changed sources stay valid.

## Verification
```
./dev.py test tests/unit/test_mcp_ui_state_history_limits.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_app_dedup_payload.py tests/integration/test_mcp_app_dashboard_history.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_dashboard_wheel.py
```

## Definition of rejected
- `clutch/ui/app.js` derives history totals client-side instead of reading `snap.history`.
- Clicking `Show more` or `Show all` on one section alters another section's limit or fails to persist via `clutch_app_ui_state`.
- `clutch/ui/dashboard.html` is committed (including via `git add -f`) instead of left as an ignored build output.
- The integration I/O guard is bypassed or loosened other than by adding `test_mcp_app_dashboard_history.py` to `REAL_IO_TESTS`.
- `tests/unit/test_mcp_app_dedup_payload.py` changes anything beyond adding `historyLimits` to the expected default `clutch_app_ui_state` dict.

## Time budget
- expected: 15m
- stuck: 30m