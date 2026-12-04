---
state: draft
source: human
priority: P1
kind: bug
---

## Depends on
- none

## Context
- clutch/serve.py::start_detached
- clutch/mcp.py::_submit_only
- clutch/mcp.py::ClutchMCPServer.call_tool
- clutch/ui/app.js
- tests/unit/test_mcp_surface_contract.py::test_submit_only
- tests/unit/test_mcp_control_and_tickets.py::test_box_triage_idle_and_busy
- tests/unit/test_mcp_control_and_tickets.py::test_retro_idle_and_busy
- tests/mcp_app_dashboard.js

## Goal / Why
Clicking **Bulk Triage** (or **Triage** on selected Suggestion Box items) in the Antigravity MCP App dashboard while the engine is stopped fails with `engine_not_running`, and both **Bulk Triage** and **Run Retro** are hidden from `.top-bar` whenever the engine is stopped. In the VS Code extension and CLI, triage and retro work whether an engine is running or stopped.

Make `clutch_box_triage` and `clutch_engine_retro` spawn a detached CLI process via `serve.start_detached` when no engine holds the writer lock (keeping inbox submission when `serve` or `drain` is running and `lock_held` refusal when another writer holds the lock), and render **Bulk Triage** (when pending box items exist) and **Run Retro** in `.top-bar` even when the engine is stopped.

## Boundary contract
### Detached CLI spawner
- disposition: extend
- owner: clutch/serve.py::start_detached
- consumers: `clutch/mcp.py` (`clutch_engine_start`, `clutch_box_triage`, `clutch_engine_retro`) and detached engine callers
- observable change: accept optional keyword-only `group: str = "engine"` and `args: Iterable[str] = ()` so callers can spawn `[sys.executable, "-m", "clutch", *(["--config", str(config_path)] if config_path else []), group, verb, *args]` with output `state_dir / f"{verb}.out"`.
- compatibility: existing callers passing `(repo, state_dir, verb, config_path=..., env=..., spawn=...)` keep identical argv, output path, and `serve` startup-wait behavior.
- acceptance: `start_detached` with `group="box", verb="triage", args=["box-a"]` spawns `["...", "-m", "clutch", "box", "triage", "box-a"]` and returns `(pid, state_dir / "triage.out")`; with `verb="retro"` spawns `["...", "-m", "clutch", "engine", "retro"]` and returns `(pid, state_dir / "retro.out")`.
- tests: `tests/unit/test_mcp_triage_retro_detached.py` and `tests/unit/test_lock_holder_flock.py`
- post-merge source of truth: `clutch/serve.py`

### MCP triage and retro tools
- disposition: replace
- owner: clutch/mcp.py
- consumers: Antigravity MCP App dashboard (`clutch/ui/app.js`) and MCP model clients calling `clutch_box_triage` or `clutch_engine_retro`
- observable change: when no writer lock is held, `clutch_box_triage` spawns detached `clutch box triage [*ids]` and `clutch_engine_retro` spawns detached `clutch engine retro` via `serve.start_detached` (using `self.spawn`, `self.env`, and `self.config_path` when `checkout.repo == self.cwd`) and returns `{"started": True, "pid": pid, "output": output}` instead of raising `engine_not_running`. When `serve` or `drain` holds the lock, inbox submission still returns `{"submitted": True, "request_id": request_id}`. When a non-engine writer holds the lock, both still return `isError: True` with `code: "lock_held"`.
- compatibility: replaces the `engine_not_running` error path in place (no dual-path code); inbox submission receipts for running engines are unchanged.
- acceptance: idle calls return `started: True` with `pid` and `output` without running triage/retro inline; `serve`/`drain` lock holders still receive inbox requests; non-engine lock holders still get `lock_held`.
- tests: `tests/unit/test_mcp_triage_retro_detached.py`, `tests/unit/test_mcp_surface_contract.py`, `tests/unit/test_mcp_control_and_tickets.py`, and `tests/regress_mcp_triage_retro_when_stopped.py`
- post-merge source of truth: `clutch/mcp.py`

### Antigravity dashboard top toolbar
- disposition: extend
- owner: clutch/ui/app.js
- consumers: Antigravity MCP App dashboard users
- observable change: `.top-bar` renders **Run Retro** whether the engine is running or stopped, and renders **Bulk Triage** whenever `(snap.boxCounts?.pending ?? 0) > 0` whether the engine is running or stopped. Clicking either shows `Triage started (pid <pid>)` / `Triage started` or `Retro started (pid <pid>)` / `Retro started` when the tool returns `started`/`pid`, while preserving `Triage submitted...` / `Retro submitted...` for inbox receipts.
- compatibility: running-engine toolbar buttons, icons, and inbox confirmation notices remain unchanged.
- acceptance: stopped-engine renders include **Run Retro** and (when pending > 0) **Bulk Triage** in `.top-bar`, hide **Bulk Triage** when pending == 0, and surface detached-start confirmation in `.notice`.
- tests: `tests/mcp_app_dashboard.js` (via `tests/integration/test_mcp_app_dashboard.py`), `tests/mcp_app_dashboard_stopped.js`, and `tests/regress_mcp_triage_retro_when_stopped.py`
- post-merge source of truth: `clutch/ui/app.js`

## Scope in / Scope out
Scope in:
- `clutch/serve.py`: add optional keyword-only `group="engine"` and `args=()` parameters to `start_detached` so it can spawn `clutch box triage [*ids]` and `clutch engine retro` detached alongside `clutch engine drain` and `clutch engine serve`.
- `clutch/mcp.py`: replace `_submit_only` in place with a submit-or-detach helper called by `clutch_box_triage` and `clutch_engine_retro` that submits to the engine inbox when `serve`/`drain` holds the lock, refuses with `lock_held` when another writer holds the lock, and spawns detached via `serve.start_detached` (returning `{"started": True, "pid": pid, "output": output}`) when the lock is free. Remove the `engine_not_running` refusal path.
- `clutch/ui/app.js`: render **Run Retro** in `.top-bar` regardless of `running`, render **Bulk Triage** in `.top-bar` whenever `(snap.boxCounts?.pending ?? 0) > 0` regardless of `running`, and format detached-start notices (`result.pid` / `result.started`) in `.notice` for both buttons.
- `tests/unit/test_mcp_surface_contract.py` and `tests/unit/test_mcp_control_and_tickets.py`: update the idle-lock assertions for `clutch_box_triage` and `clutch_engine_retro` from `engine_not_running` to detached spawn via injected `server.spawn`.
- `tests/mcp_app_dashboard.js`: update the stopped-engine `.top-bar` assertion so **Run Retro** and **Bulk Triage** (when pending > 0) remain visible in `.top-bar`, and assert detached-start notice rendering (`{started: true, pid: ...}` and `{started: true}`).
- `tests/unit/test_mcp_triage_retro_detached.py`: new unit tests covering `serve.start_detached` with `group`/`args` and `clutch_box_triage` / `clutch_engine_retro` detached spawn argv, `config_path`, `env`, output path, and response shape.
- `tests/mcp_app_dashboard_stopped.js`: new standalone Node DOM harness (modeling `tests/mcp_app_dashboard_switch_errors.js`) that renders the built dashboard bundle with `engineRunning=false`, `snap.engine=false`, and `snap.boxCounts.pending=2` and asserts `.top-bar` includes **Bulk Triage** and **Run Retro** and displays detached-start confirmation in `.notice`.
- `tests/regress_mcp_triage_retro_when_stopped.py`: standalone regression script speaking the `regression_result` JSON protocol that checks `clutch_box_triage` / `clutch_engine_retro` idle behavior (with fake `spawn` and unlocked `_locked`) and builds the UI bundle with `dev.build_ui_bundle` to run `node tests/mcp_app_dashboard_stopped.js <bundle>`.

Scope out:
- `vscode-clutchwork/`, `clutch/runner.py`, `clutch/triage.py`, `clutch/retro.py`, `clutch/antigravity.py`, and `clutch/docs/`.
- Committing gitignored `clutch/ui/dashboard.html`.

## Scope fence
- clutch/serve.py
- clutch/mcp.py
- clutch/ui/app.js
- tests/unit/test_mcp_surface_contract.py
- tests/unit/test_mcp_control_and_tickets.py
- tests/unit/test_mcp_triage_retro_detached.py
- tests/mcp_app_dashboard.js
- tests/mcp_app_dashboard_stopped.js
- tests/regress_mcp_triage_retro_when_stopped.py

## Acceptance criteria
1. Calling `clutch_box_triage` when no writer lock is held spawns `[sys.executable, "-m", "clutch", *(["--config", str(config_path)] if config_path else []), "box", "triage", *ids]` via `server.spawn` with output `<state_dir>/triage.out` and returns `{"started": True, "pid": <pid>, "output": "<state_dir>/triage.out"}`, not `isError: True` with `code == "engine_not_running"`, checked by `./dev.py test tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_control_and_tickets.py`.
2. Calling `clutch_engine_retro` when no writer lock is held spawns `[sys.executable, "-m", "clutch", *(["--config", str(config_path)] if config_path else []), "engine", "retro"]` via `server.spawn` with output `<state_dir>/retro.out` and returns `{"started": True, "pid": <pid>, "output": "<state_dir>/retro.out"}`, not `isError: True` with `code == "engine_not_running"`, checked by `./dev.py test tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_control_and_tickets.py`.
3. When `serve` or `drain` holds the writer lock, `clutch_box_triage` and `clutch_engine_retro` still submit to the engine inbox and return `{"submitted": True, "request_id": <id>}` without calling `server.spawn`; when a non-engine writer holds the lock, both still return `isError: True` with `code == "lock_held"`, not `started: True`, checked by `./dev.py test tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_control_and_tickets.py`.
4. When the engine is stopped (`engineRunning=false`, `snap.engine=false`), `.top-bar` renders **Run Retro** and (when `snap.boxCounts.pending > 0`) **Bulk Triage**, hides **Bulk Triage** when `snap.boxCounts.pending == 0`, and displays a visible `.notice` (`Triage started (pid ...)` / `Triage started` and `Retro started (pid ...)` / `Retro started`) on detached start rather than hiding the buttons or leaving `.notice` hidden/empty, checked by `./dev.py test tests/integration/test_mcp_app_dashboard.py`.
5. `uv run python tests/regress_mcp_triage_retro_when_stopped.py` prints `{"regression_result": "pass"}` with exit 0 on the branch head and prints `{"regression_result": "defect"}` with non-zero exit on the merge base, checked by `uv run python tests/regress_mcp_triage_retro_when_stopped.py`.

## Verification
```
./dev.py test tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_lock_holder_flock.py tests/integration/test_mcp_app_dashboard.py
```

## Definition of rejected
- `clutch_box_triage` or `clutch_engine_retro` runs triage or retro synchronously inside the MCP server process instead of spawning detached when stopped.
- `clutch_box_triage` or `clutch_engine_retro` keeps a dead `engine_not_running` fallback path or regresses inbox submission when `serve`/`drain` is running.
- `.top-bar` hides **Bulk Triage** (with pending items) or **Run Retro** when the engine is stopped, or shows **Bulk Triage** when `snap.boxCounts.pending == 0`.

## Time budget
- expected: 15m
- stuck: 30m

## Regression
```
uv run python tests/regress_mcp_triage_retro_when_stopped.py
```
- carries: tests/regress_mcp_triage_retro_when_stopped.py
- carries: tests/mcp_app_dashboard_stopped.js
