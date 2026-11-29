---
state: confirmed
source: human
priority: P0
kind: bug
---

## Depends on
- none

## Runs before
- mcp-app-dedup-payload
- bound-snapshot-status-history

## Context
- clutch/lockfile.py::Lockfile
- clutch/observe.py::lock_holder
- clutch/observe.py::lock_display
- clutch/serve.py::start_detached
- tests/unit/test_view_events.py
- tests/integration/test_watch_surface_tier.py
- tests/integration/test_watch.py

## Goal / Why
Fix `observe.lock_holder` and `Lockfile.release` so a released lockfile from a still-running process (such as the long-lived `clutch mcp serve` process after `clutch_app_ticket_confirm`) is never reported as held.

Today `Lockfile.release()` closes its file descriptor without truncating `clutch.lock`, and `observe.lock_holder()` checks `os.kill(pid, 0)` instead of probing `fcntl.flock`. When a short-lived write runs inside `clutch mcp serve` (which stays alive indefinitely), `os.kill(pid, 0)` continues to succeed after `release()`, causing `observe.lock_holder` and `observe.ping_engine` to report the lock as held (`verb: "confirm"`) and causing `serve.start_detached` (and the dashboard Drain/Serve button) to refuse with `lock_held: writer lock held` even though no writer holds `flock`.

## Boundary contract
### Lockfile release (`clutch/lockfile.py`)
- disposition: extend
- owner: clutch/lockfile.py
- consumers: all engine and MCP write verbs (`runner._locked`, `serve`, `drain`, `confirm`, `reject`, `review`)
- observable change: `Lockfile.release()` truncates the lockfile (`os.ftruncate(fd, 0)`) before closing `fd`, clearing stale holder metadata on clean release while `flock` remains the kernel-enforced exclusivity mechanism on crash/SIGKILL.
- compatibility: `Lockfile.acquire()` and `LockHeld` are unchanged; on a crash where `release()` does not run, `flock` is still freed by the kernel.
- acceptance: After `Lockfile.acquire()` followed by `Lockfile.release()`, `clutch.lock` is empty and `observe.lock_holder(state_dir)` returns `None`.
- tests: `tests/unit/test_lock_holder_flock.py`, `tests/regression/lock_holder_uses_flock.py`
- post-merge source of truth: clutch/lockfile.py

### Lock holder probe (`clutch/observe.py`)
- disposition: replace
- owner: clutch/observe.py
- consumers: `serve.start_detached`, `observe.lock_display`, `observe.running_stems`, `observe.ping_engine`, `observe.snapshot`, `clutch/events.py`, `clutch/tickets.py`, `clutch/__main__.py`
- observable change: `observe.lock_holder(state, name="clutch.lock")` probes whether an advisory `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` is actually held on `state / name` (opening without creating the file; returning `None` on `FileNotFoundError`, `OSError`, or when `flock` succeeds — closing the fd immediately). Only when `flock` raises `BlockingIOError` does it read the JSON identity from the lockfile and return `datetime.fromisoformat(lock["started_at"])` (or `None` if unreadable/malformed).
- compatibility: Existing callers expecting `datetime | None` keep the same signature and return type. Existing tests that wrote `clutch.lock` via `write_text` without holding `flock` (`tests/unit/test_view_events.py`, `tests/integration/test_watch_surface_tier.py`, `tests/integration/test_watch.py`) are updated in this change to hold a real `flock` while simulating a live lock holder.
- acceptance: `observe.lock_holder` returns `None` when a lockfile exists with a live PID (including `os.getpid()`) but no `flock` is held, and returns the holder's `started_at` `datetime` when an open file description holds `LOCK_EX` (even from the same process, since `flock` is per-open-file-description on Linux).
- tests: `tests/unit/test_lock_holder_flock.py`, `tests/unit/test_view_events.py`, `tests/integration/test_watch_surface_tier.py`, `tests/integration/test_watch.py`, `tests/regression/lock_holder_uses_flock.py`
- post-merge source of truth: clutch/observe.py

## Scope in / Scope out
Scope in:
- `clutch/lockfile.py`: in `Lockfile.release()`, call `os.ftruncate(fd, 0)` (best-effort, ignoring `OSError` before closing) prior to `os.close(fd)`.
- `clutch/observe.py`: replace the `os.kill(lock["pid"], 0)` check in `lock_holder` with a non-blocking `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` probe on `state / name` (opened read-only or `O_RDWR` without `O_CREAT`; if `flock` succeeds, close `fd` and return `None`; if `BlockingIOError`, parse JSON and return `datetime.fromisoformat(lock["started_at"])`).
- Update forced tests that simulate a held lock without `flock`: `tests/unit/test_view_events.py`, `tests/integration/test_watch_surface_tier.py`, and `tests/integration/test_watch.py` (`test_running_needs_a_live_lock_holder_that_journaled_it`, `test_recent_steps_merges_engine_and_stage_events`, `test_snapshot_lock_holder`, and `test_snapshot_commit_lock_display`) to hold a real `flock` on the lockfile (`clutch.lock` or `commit.lock`) while the lock is active and release it when simulating a dead/lost holder.
- Add `tests/unit/test_lock_holder_flock.py` proving: (1) `Lockfile.acquire()` -> `observe.lock_holder()` returns `started_at` even from the same process; (2) `Lockfile.release()` clears the file and `observe.lock_holder()` returns `None`; (3) an untruncated stale `clutch.lock` containing `os.getpid()` without an active `flock` (simulating a crash + PID reuse or uncleaned file) returns `None` from `observe.lock_holder()` and allows `serve.start_detached` to proceed rather than raising `lock_held`.
- Add `tests/regression/lock_holder_uses_flock.py` implementing the `regression_result` JSON protocol.

Scope out:
- `CommitLock` locking semantics (already uses `flock`).
- Snapshot/status history limits (`bound-snapshot-status-history`) and MCP payload dedup (`mcp-app-dedup-payload`).

## Scope fence
- clutch/lockfile.py
- clutch/observe.py
- tests/unit/test_lock_holder_flock.py
- tests/unit/test_view_events.py
- tests/integration/test_watch_surface_tier.py
- tests/integration/test_watch.py
- tests/regression/lock_holder_uses_flock.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_lock_holder_flock.py` passes and proves that while `Lockfile.acquire()` is held in the same process, `observe.lock_holder(state)` returns the holder's `started_at` `datetime` (not `None`), and immediately after `Lockfile.release()`, `clutch.lock` is empty and `observe.lock_holder(state)` returns `None` (rather than returning `started_at` for the still-alive process).
2. `./dev.py test tests/unit/test_lock_holder_flock.py` proves that when `clutch.lock` contains valid JSON with `os.getpid()` (a live process) but no `flock` is held, `observe.lock_holder(state)` returns `None` (not `started_at`) and `serve.start_detached` spawns instead of raising `LockHeld` / `lock_held`.
3. `./dev.py test tests/unit/test_view_events.py tests/integration/test_watch_surface_tier.py tests/integration/test_watch.py tests/integration/test_lockfile.py` exits 0.
4. `uv run python tests/regression/lock_holder_uses_flock.py` prints `{"regression_result": "pass"}` and exits 0 on the fixed branch (and prints `{"regression_result": "defect"}` with non-zero exit on merge base).

## Verification
```
./dev.py test tests/unit/test_lock_holder_flock.py tests/unit/test_view_events.py tests/integration/test_watch_surface_tier.py tests/integration/test_watch.py tests/integration/test_lockfile.py
```

## Definition of rejected
- `observe.lock_holder` still uses `os.kill(pid, 0)` instead of probing `fcntl.flock`.
- `observe.lock_holder` creates `clutch.lock` when it does not exist.
- `Lockfile.release()` leaves stale JSON in `clutch.lock`.
- The regression script fails to report `defect` on merge base or `pass` on the branch head.

## Time budget
- expected: 12m
- stuck: 24m

## Regression
```
uv run python tests/regression/lock_holder_uses_flock.py
```
- carries: tests/regression/lock_holder_uses_flock.py
