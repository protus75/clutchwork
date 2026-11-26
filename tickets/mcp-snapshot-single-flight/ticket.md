---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
none

## Context
- clutch/mcp.py::Snapshot
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer
- clutch/mcp.py::serve_stdio
- clutch/mcp.py::_json
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_tools.py::test_invalid_wait_and_snapshot_limit

## Goal / Why
Prevent concurrent duplicate `observe.snapshot` calls from piling up in `ClutchMCPServer` (`serve_stdio`'s `ThreadPoolExecutor`) when a slow snapshot triggers client timeouts or overlapping dashboard polls. Today, each concurrent `clutch_snapshot` or `clutch_app_snapshot` call for the same repository spawns another full `observe.snapshot` execution in parallel inside the same Python process, thrashing the GIL and disk I/O into a timeout spiral (observed 2026-11-26 when confirming two tickets produced `Request timed out` in the Antigravity dashboard). Single-flight coalescing per `(repo, all_merged)` ensures at most one in-flight `observe.snapshot` runs per key while preserving fresh reads on every sequential call and full concurrency across distinct repositories.

## Boundary contract
### MCP snapshot single-flight execution
- disposition: extend
- owner: clutch/mcp.py::ClutchMCPServer
- consumers: `clutch_snapshot` and `clutch_app_snapshot` tool callers via `ClutchMCPServer.call_tool` and `serve_stdio`
- observable change: concurrent `clutch_snapshot` / `clutch_app_snapshot` calls sharing the same resolved `(repo, all_merged)` key coalesce onto the single in-flight `observe.snapshot` call and share its result or exception; once completed, the slot is cleared immediately so subsequent calls run a fresh `observe.snapshot`
- compatibility: unchanged tool names, schemas, return payloads, error mapping, and fresh-read semantics for sequential calls; no cross-request caching is introduced
- acceptance: unit tests prove two concurrent callers for the same `(repo, all_merged)` invoke `observe.snapshot` once and both receive the snapshot; concurrent callers for different repos or different `all_merged` values do not share a slot; an exception from `observe.snapshot` propagates to all coalesced waiters and clears the slot so the next call retries fresh; sequential calls after completion each invoke `observe.snapshot`
- tests: `tests/unit/test_mcp_snapshot_single_flight.py`, existing `tests/unit/test_mcp_app_dashboard.py`, and existing `tests/unit/test_mcp_tools.py`
- post-merge source of truth: clutch/mcp.py

## Scope in / Scope out
In scope:
- In `clutch/mcp.py::ClutchMCPServer`:
  - Add a per-server `threading.Lock` and in-flight registry keyed by `(str(checkout.repo), bool(args.all_merged))` (both `clutch_snapshot` and `clutch_app_snapshot` use `Snapshot` in `TOOLS`, which exposes `all_merged: bool = False`).
  - Wrap only the `observe.snapshot(ctx, merged_limit=None if args.all_merged else cfg.snapshot_merged_limit)` call inside the `if name in {"clutch_snapshot", "clutch_app_snapshot"}:` branch of `call_tool`, after `self.checkout(args.repo)` returns `(checkout, ctx)`: the leader thread inserts an in-flight entry (`threading.Event`, result/exception holder), runs `observe.snapshot` outside the lock, removes the entry in a `finally` block under the lock, and sets the `Event` so all waiters wake up and receive the leader's returned snapshot object (which `_json(value)` serializes into fresh dicts/lists without mutating) or re-raise the same exception.
  - Ensure `observe.snapshot` runs outside the lock so different `(repo, all_merged)` keys execute concurrently without blocking each other.
  - Read `checkout.repo` directly; do not add a `getattr(checkout, "repo", ...)` fallback (no dual-path code).
- Add `tests/unit/test_mcp_snapshot_single_flight.py` (new unit test file using `tmp_path` and monkeypatched `server.checkout` + `observe.snapshot` + `threading.Event` barriers) covering all four behaviors:
  1. Concurrent callers for the same `(repo, all_merged)` (including `clutch_app_snapshot` + `clutch_snapshot`) call `observe.snapshot` once and both return the snapshot.
  2. Concurrent callers for different `repo` paths or different `all_merged` flags run independently without waiting on each other and each invoke `observe.snapshot`.
  3. A sequential call after an in-flight call finishes invokes `observe.snapshot` fresh (no result caching).
  4. When the leader's `observe.snapshot` raises an exception (e.g., `ConfigError` or `ValueError`), both leader and coalesced waiter receive the error (returned as `isError: True` through `dispatch`) and the in-flight slot is cleared so a subsequent call succeeds fresh.
- In `tests/unit/test_mcp_tools.py::test_invalid_wait_and_snapshot_limit`, give the fake checkout a repo: `SimpleNamespace(config=cfg, fs=SimpleNamespace(read_bytes=None, size=None), repo=tmp_path)`, keeping the `limits == [9]` assertion unchanged. This fake has no `repo` today, so the required `str(checkout.repo)` key raises `AttributeError` there.

Out of scope:
- Caching snapshot results after completion (TTL or mtime caches).
- Coalescing non-snapshot tools (`clutch_app_stats`, `clutch_open_dashboard`, or mutations).
- Modifying `clutch/observe.py` or `clutch/ui/app.js`.
- Any other change to `tests/unit/test_mcp_tools.py` beyond the fake checkout's `repo` field.

## Scope fence
- clutch/mcp.py
- tests/unit/test_mcp_snapshot_single_flight.py
- tests/unit/test_mcp_tools.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_mcp_snapshot_single_flight.py` proves that two threads calling `clutch_app_snapshot` (or `clutch_snapshot` and `clutch_app_snapshot`) concurrently for the same `(repo, all_merged)` invoke `observe.snapshot` exactly once (not twice) and both return the snapshot payload.
2. `./dev.py test tests/unit/test_mcp_snapshot_single_flight.py` proves that two concurrent callers with different `repo` paths, and two concurrent callers for the same repo with `all_merged=False` vs `all_merged=True`, do not block on each other (each runs concurrently via a barrier) and invoke `observe.snapshot` once per distinct key (ruling out a global lock around `observe.snapshot`).
3. `./dev.py test tests/unit/test_mcp_snapshot_single_flight.py` proves that calling `clutch_app_snapshot` again after the first call completes invokes `observe.snapshot` a second time and returns the updated payload (ruling out stale post-completion caching).
4. `./dev.py test tests/unit/test_mcp_snapshot_single_flight.py` proves that when `observe.snapshot` raises `ValueError` during a coalesced call, both the leader and the waiting caller receive an error result (`isError: True`) rather than hanging, and a subsequent call invokes `observe.snapshot` fresh and succeeds (ruling out leaked in-flight slots).
5. `./dev.py test tests/unit/test_mcp_app_dashboard.py` passes unchanged.
6. `./dev.py test tests/unit/test_mcp_tools.py` passes, including `test_invalid_wait_and_snapshot_limit` with its fake checkout carrying `repo=tmp_path` and still asserting `limits == [9]`.

## Verification
```
./dev.py test tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py
```

## Definition of rejected
- Any implementation that caches snapshot results after the in-flight call completes.
- Any implementation that holds a global lock across `observe.snapshot`, serializing unrelated repositories or different `all_merged` flags.
- Any error path that leaves waiters hung or leaks an entry in the in-flight registry.
- Any `getattr` or other fallback for a missing `checkout.repo` in `clutch/mcp.py`.
- Any edit to files outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m