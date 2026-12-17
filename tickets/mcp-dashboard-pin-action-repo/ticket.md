---
state: confirmed
source: human
priority: P1
kind: bug
---

## Depends on
- none

## Context
- clutch/ui/app.js
- tests/mcp_app_dashboard.js
- tests/mcp_app_dashboard_switch_errors.js
- tests/integration/test_mcp_app_dashboard.py
- tests/regress_mcp_dashboard_switch_errors.py
- dev.py::build_ui_bundle

## Goal / Why
When the Antigravity ClutchWork MCP App dashboard (`clutch/ui/app.js`) is in `Auto` repository mode (`explicitRepo === ""`), pin every user-triggered repository action and rendered-repo follow-up call to the currently rendered snapshot's repository (`snap.root`) instead of omitting `repo`.

Why: today `callTool()` uses only `explicitRepo` and omits `repo` whenever `Auto` is active. When an operator interacts with another workspace in Antigravity (updating `~/.config/clutch/last-repo` via `mcp hook-repo`) while the dashboard is still displaying an earlier project's tickets, clicking Confirm, Reject, Priority, Runs Before, Lint, Box Triage/Dismiss, Engine Start/Stop/Retro, Save `config.yaml`, or Agent Actions sends those ticket stems and commands with no `repo`, so the MCP server routes them to the *other* repository's engine inbox—producing cross-repo `confirm <stem>: stale -- name a journaled stem or an existing ticket.md` errors. Meanwhile, `clutch_app_snapshot` and the `ping` inside `refresh()` (plus global `clutch_app_ui_state`) must continue omitting `repo` when on `Auto` so the dashboard still follows active-project switches.

## Boundary contract
### MCP dashboard client action repository targeting
- disposition: extend
- owner: clutch/ui/app.js
- consumers: Antigravity MCP App dashboard (`ui://clutch/dashboard.html`) built by `dev.py::build_ui_bundle`
- observable change: when `explicitRepo` is empty (`Auto`) and `snap?.root` is present, user actions and rendered-repo fetches (`clutch_app_ticket_confirm`, `clutch_app_ticket_reject`, `clutch_ticket_order`, `clutch_ticket_lint`, `clutch_box_triage`, `clutch_box_dismiss`, `clutch_engine_start`, `clutch_engine_control` `stop`, `clutch_engine_retro`, `clutch_app_config`, `clutch_app_stats`, and `clutch_prompt`) include `repo: snap.root` in their MCP tool arguments; `clutch_app_snapshot`, `clutch_engine_control` (`ping`) inside `refresh()`, and `clutch_app_ui_state` continue to omit `repo` in `Auto` mode
- compatibility: when an explicit repository is selected (`explicitRepo` non-empty), every repo-scoped tool still sends `repo: explicitRepo`; `Auto` snapshots still track active-project changes on poll and focus
- acceptance: Node harness tests against the built bundle prove that in `Auto` mode with `snap.root` set, ticket/box/engine/config/stats/prompt actions pass `repo: snap.root` while `clutch_app_snapshot`, `ping`, and `clutch_app_ui_state` omit `repo`, and explicit-repo mode continues sending `explicitRepo`
- tests: `tests/mcp_app_dashboard_pin_action_repo.js`, `tests/integration/test_mcp_app_dashboard.py`, updated `tests/mcp_app_dashboard.js`, existing `tests/mcp_app_dashboard_switch_errors.js` and `tests/mcp_app_dashboard_proxy_recovery.js`, and carried reproducer `tests/regress_mcp_dashboard_pin_action_repo.py`
- post-merge source of truth: clutch/ui/app.js

## Scope in / Scope out
In scope:
- In `clutch/ui/app.js`:
  - Update `callTool(name, args = {}, { auto = false } = {})` so `const repo = explicitRepo || (auto ? "" : snap?.root || "");` and pass `...(repo ? { repo } : {})` in `arguments`.
  - Pass `{ auto: true }` ONLY for calls that must follow the active project or are global rather than bound to the currently rendered `snap.root`:
    - `clutch_app_ui_state` (`action: "get"` and `action: "set"`),
    - `clutch_app_snapshot` inside `refresh()`, and
    - `clutch_engine_control` (`action: "ping"`) inside `refresh()`.
  - Leave all other `callTool(...)` calls using the default `{ auto: false }` so they pass `explicitRepo || snap?.root` (specifically `clutch_app_ticket_confirm`, `clutch_app_ticket_reject`, `clutch_ticket_order`, `clutch_ticket_lint`, `clutch_box_triage`, `clutch_box_dismiss`, `clutch_engine_start`, `clutch_engine_control` `stop`, `clutch_engine_retro`, `clutch_app_config` `get`/`set`, `clutch_app_stats`, and `clutch_prompt`).
- In `tests/mcp_app_dashboard.js`:
  - Update the single Bulk Triage assertion on line 72 (`assert(boxTriage && JSON.stringify(boxTriage.arguments)==='{"ids":[]}');`) so it expects `repo: '/repo #space'` alongside `ids: []` (i.e. `JSON.stringify(boxTriage.arguments)==='{"ids":[],"repo":"/repo #space"}'`), keeping every other assertion unchanged.
- Add `tests/mcp_app_dashboard_pin_action_repo.js` accepting `process.argv[2]` as the built `dashboard.html` bundle path and using only the existing `ClutchDashboardApp.createDashboardApp({ app, root })` API (no new app hooks, so it runs cleanly against the merge-base bundle and fails there on assertions rather than missing symbols), testing:
  1. In `Auto` mode (`explicitRepo === ""`) after loading `snap.root = "/repo/fungo"`, `clutch_app_snapshot`, `clutch_engine_control` (`ping`), and `clutch_app_ui_state` omit `repo`.
  2. In `Auto` mode while displaying `snap.root = "/repo/fungo"`, clicking **Confirm**, **Reject**, **Set priority**, **Bulk Triage**, **Stop** (and **Drain** when stopped), **Run Retro**, **Save config.yaml**, opening **Stats** (`clutch_app_stats`), and triggering **Review Drafts** (`clutch_prompt`) each pass `repo: "/repo/fungo"` in their MCP tool arguments (ruling out omitting `repo` when `Auto` is active).
  3. Switching to an explicit repo (`/repo/other`) passes `repo: "/repo/other"` on both `clutch_app_snapshot` and subsequent actions, and switching back to `Auto` omits `repo` on `clutch_app_snapshot` again while pinning subsequent actions to the newly returned `snap.root`.
- Update `tests/integration/test_mcp_app_dashboard.py` to run `subprocess.run(["node", str(ROOT / "tests/mcp_app_dashboard_pin_action_repo.js"), str(out)], check=True, timeout=20)` alongside the existing node harness scripts.
- Add `tests/regress_mcp_dashboard_pin_action_repo.py` following `tests/regress_mcp_dashboard_switch_errors.py`: it builds the UI bundle via `dev.build_ui_bundle`, runs `node tests/mcp_app_dashboard_pin_action_repo.js <bundle>`, sends diagnostics to stderr, and prints exactly one JSON object to stdout (`{"regression_result": "pass"}` with exit 0 on node exit 0, `{"regression_result": "defect"}` with exit 1 on node non-zero exit, or `{"regression_result": "error"}` with exit 2 on `OSError`, `RuntimeError`, or `subprocess.TimeoutExpired`).

Out of scope:
- Modifying `clutch/mcp.py`, `clutch/status.py`, `clutch/control.py`, or `vscode-clutchwork/`.
- Changing `tests/mcp_app_dashboard_switch_errors.js` or `tests/mcp_app_dashboard_proxy_recovery.js`.
- Committing the gitignored build output `clutch/ui/dashboard.html`.

## Scope fence
- clutch/ui/app.js
- tests/mcp_app_dashboard.js
- tests/mcp_app_dashboard_pin_action_repo.js
- tests/integration/test_mcp_app_dashboard.py
- tests/regress_mcp_dashboard_pin_action_repo.py

## Acceptance criteria
1. `./dev.py test tests/integration/test_mcp_app_dashboard.py` passes `tests/mcp_app_dashboard_pin_action_repo.js`, proving that in `Auto` mode (`explicitRepo === ""`) with `snap.root === "/repo/fungo"`, clicking **Confirm**, **Reject**, **Set priority**, **Bulk Triage**, **Stop**/**Drain**, **Run Retro**, **Save config.yaml**, expanding **Stats**, and clicking **Review Drafts** each send `arguments.repo === "/repo/fungo"` (not omitted), while `clutch_app_snapshot`, `clutch_engine_control` (`ping`), and `clutch_app_ui_state` still omit `repo` in `Auto` mode.
2. `./dev.py test tests/integration/test_mcp_app_dashboard.py` passes `tests/mcp_app_dashboard.js` (with line 72 asserting `repo: "/repo #space"` on Bulk Triage), `tests/mcp_app_dashboard_switch_errors.js`, and `tests/mcp_app_dashboard_proxy_recovery.js`.
3. `uv run python tests/regress_mcp_dashboard_pin_action_repo.py` prints `{"regression_result": "pass"}` and exits 0 on the branch, and prints `{"regression_result": "defect"}` with non-zero exit on merge base.

## Verification
```
./dev.py test tests/integration/test_mcp_app_dashboard.py
```

## Definition of rejected
- Any change that passes `snap.root` on `clutch_app_snapshot`, `ping`, or `clutch_app_ui_state` in `Auto` mode, preventing `Auto` from following active-project switches.
- Any ticket, box, engine, config, stats, or prompt action in `clutch/ui/app.js` that still omits `repo` when `snap.root` is populated in `Auto` mode.
- Any edit to files outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m

## Regression
```
uv run python tests/regress_mcp_dashboard_pin_action_repo.py
```
- carries: tests/regress_mcp_dashboard_pin_action_repo.py
- carries: tests/mcp_app_dashboard_pin_action_repo.js
