---
state: confirmed
source: human
priority: P1
kind: bug
---

## Depends on
- none

## Context
- clutch/mcp.py::record_active_repo_from_hook
- clutch/mcp.py::ClutchMCPServer
- clutch/seams.py::LocalFileSystem.write
- tests/unit/test_mcp_repo_resolution.py
- tests/unit/test_mcp_recent_repos.py
- tests/unit/test_mcp_ui_state_and_config.py
- tests/config_helpers.py

## Goal / Why
Fix intermittent `invalid_repo` errors in the Antigravity ClutchWork dashboard (`tickets/mcp-atomic-state-writes/evidence/media_1796592759565_8d6cfc38.png`) and prevent silent loss of saved dashboard UI state when MCP tools run concurrently.

Every 15-second dashboard refresh fires `clutch_app_snapshot` and `clutch_engine_control` (`ping`) in parallel (`Promise.all`), and `serve_stdio` executes `tools/call` requests on concurrent worker threads. Currently `ClutchMCPServer.checkout` unconditionally rewrites `last_repo_path` and `ui_state_path` via non-atomic `Path.write_text`, which truncates each file to 0 bytes before writing. A concurrent thread calling `default_repo()` during that truncation window reads an empty `last-repo` file and raises `invalid_repo` even while `Auto: <repo>` is actively displaying a valid checkout. The same non-atomic read-modify-write on `ui_state_path` (in both `checkout` and `clutch_app_ui_state`) can read a truncated file as `{}` and overwrite saved preferences.

In addition, prevent this whole class of non-atomic writes across the `clutch/` package by adding a static integration test that rejects direct `.write_text()` and `.write_bytes()` calls in `clutch/`.

## Boundary contract
### MCP server state persistence
- disposition: reuse
- owner: clutch/mcp.py
- consumers: ClutchMCPServer (`checkout`, `default_repo`, `clutch_app_ui_state`) and Antigravity MCP dashboard
- observable change: restores atomic, race-free persistence of `last_repo_path` and `ui_state_path` using `LocalFileSystem.write` under an internal lock while skipping no-op rewrites; file locations, formats, and tool response schemas are unchanged
- compatibility: existing `last-repo` and `dashboard-state.json` files, `ClutchMCPServer` constructor parameters, and all MCP tool inputs/outputs remain compatible
- acceptance: concurrent `checkout` and `clutch_app_ui_state` calls never observe `invalid_repo` or drop saved UI state keys, and no module under `clutch/` calls `.write_text()` or `.write_bytes()`
- tests: `tests/unit/test_mcp_atomic_state_writes.py`, `tests/integration/test_no_raw_file_writes.py`, and `tests/repro_mcp_atomic_state_writes.py`
- post-merge source of truth: clutch/mcp.py

## Scope in / Scope out
Scope in:
- In `clutch/mcp.py`:
  - Add a `self._state_lock = threading.Lock()` to `ClutchMCPServer.__init__`.
  - In `ClutchMCPServer.checkout`: under `self._state_lock`, only write `self.last_repo_path` when its current trimmed content differs from `str(root)`, using `LocalFileSystem().write(self.last_repo_path, str(root).encode("utf-8"))` (preserving no trailing newline, matching `tests/unit/test_mcp_repo_resolution.py`) inside `try ... except OSError: pass`.
  - In `ClutchMCPServer.checkout`: under `self._state_lock`, read `self.ui_state_path`, compute the updated `recentRepos`, and only write `self.ui_state_path` when `recentRepos` actually changed, using `LocalFileSystem().write(self.ui_state_path, json.dumps(state).encode("utf-8"))` inside `try ... except OSError: pass`.
  - In `ClutchMCPServer.call_tool` for `clutch_app_ui_state`: serialize the read-merge-write under `self._state_lock` and write `self.ui_state_path` via `LocalFileSystem().write(self.ui_state_path, json.dumps(state).encode("utf-8"))` inside `try ... except OSError: pass`.
- Add `tests/unit/test_mcp_atomic_state_writes.py` covering atomic writes, skipping unchanged writes, concurrent `checkout` + `default_repo` + `clutch_app_ui_state` calls without `invalid_repo` or lost UI state keys, and unwritable-path handling.
- Add `tests/integration/test_no_raw_file_writes.py` (anchoring on `Path(__file__).resolve().parents[2] / "clutch"`, read-only) that parses every `.py` file under `clutch/` with `ast` and fails if any call invokes `.write_text(...)` or `.write_bytes(...)`.
- Add `tests/repro_mcp_atomic_state_writes.py` implementing the `## Regression` JSON protocol to deterministically reproduce the `last_repo_path` truncation race on base and confirm it is absent on the branch.

Scope out:
- Do not modify `clutch/seams.py`, `clutch/ui/app.js`, or any existing test files (`tests/unit/test_mcp_repo_resolution.py`, `tests/unit/test_mcp_recent_repos.py`, `tests/unit/test_mcp_ui_state_and_config.py`, `tests/integration/test_cli.py`).
- Do not change `record_active_repo_from_hook` or the `last-repo` / `dashboard-state.json` paths or schemas.

## Scope fence
- clutch/mcp.py
- tests/unit/test_mcp_atomic_state_writes.py
- tests/integration/test_no_raw_file_writes.py
- tests/repro_mcp_atomic_state_writes.py

## Acceptance criteria
1. `ClutchMCPServer.checkout` and `clutch_app_ui_state` persist `last_repo_path` and `ui_state_path` atomically via `LocalFileSystem.write` rather than `Path.write_text`, and skip writing `last_repo_path` and `ui_state_path` in `checkout` when their contents are unchanged, ruling out zero-byte truncation and redundant disk writes; verified by `./dev.py test tests/unit/test_mcp_atomic_state_writes.py`.
2. Concurrent `checkout(None)`, `checkout(str(other_repo))`, and `clutch_app_ui_state` `set`/`get` calls across threads never raise `invalid_repo` when a valid `last_repo_path` is present and never drop previously saved UI state keys (such as `refreshSeconds`), ruling out the concurrent truncation and unlocked read-modify-write races; verified by `./dev.py test tests/unit/test_mcp_atomic_state_writes.py`.
3. Existing MCP repo resolution, recent repos, and UI state/config contracts remain green, ruling out regressions in `last-repo` formatting (no trailing newline), `recentRepos` ordering, or unwritable-path fallback; verified by `./dev.py test tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_ui_state_and_config.py`.
4. No module under `clutch/` calls `.write_text()` or `.write_bytes()`, ruling out reintroduction of non-atomic raw file writes across the engine; verified by `./dev.py test tests/integration/test_no_raw_file_writes.py`.
5. `uv run python tests/repro_mcp_atomic_state_writes.py` prints `{"regression_result": "pass"}` and exits 0 on the branch head and prints `{"regression_result": "defect"}` and exits non-zero on the merge base, ruling out an unproven fix.

## Verification
```
./dev.py test tests/unit/test_mcp_atomic_state_writes.py tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_ui_state_and_config.py tests/integration/test_no_raw_file_writes.py
```

## Definition of rejected
- Any `Path.write_text` or `Path.write_bytes` call remains in `clutch/mcp.py` or anywhere under `clutch/`.
- `ClutchMCPServer.checkout` still rewrites `last_repo_path` or `ui_state_path` on unchanged calls, or leaves `ui_state_path` read-modify-write unlocked.
- The regression reproducer fails to report `defect` on the merge base or fails to report `pass` on the branch head.

## Time budget
- expected: 10m
- stuck: 20m

## Regression
```
uv run python tests/repro_mcp_atomic_state_writes.py
```
- carries: tests/repro_mcp_atomic_state_writes.py
