---
state: draft
source: human
priority: P0
kind: feature
---

## Depends on
- none

## Context
- docs/workspace-mcp-plan.md#3.2
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#3.8
- docs/workspace-mcp-plan.md#4.
- clutch/seams.py::Clock
- clutch/seams.py::Sleep
- clutch/seams.py::spawn_detached
- clutch/lockfile.py::Lockfile
- clutch/journalcache.py::_open
- clutch/journal.py::render_ts
- clutch/testguard.py
- tests/integration/conftest.py::REAL_IO_TESTS

## Goal / Why
Add the per-user DuckDB live-state database (`clutch/statedb.py`) and single-writer local Unix domain socket RPC service (`clutch/service.py`) required by `docs/workspace-mcp-plan.md` Phase 1 and `docs/roadmap.md` row 235.

Today Clutch stores mutable state in per-checkout files protected by `clutch.lock`, `commit.lock`, `journal.lock`, and `DaemonAdmission.exclusive`, causing multi-minute contention stalls and leaving bookkeeping files inside target repositories. Introducing a single per-user DuckDB store owned by one local Unix-socket service provides transactional multi-project state, idempotent RPC mutations, `ping` liveness checks, on-demand background startup, and startup crash recovery without touching or breaking the existing `main` engine paths.

## Boundary contract
### Per-user DuckDB state store (`clutch/statedb.py`)
- disposition: create
- owner: clutch/statedb.py
- consumers: `clutch/service.py` (and planned Phase 1–5 callers `clutch/mcp.py`, `clutch/workspace.py`, `clutch/serve.py`, `clutch/observe.py`, `clutch/stats.py` per `docs/workspace-mcp-plan.md` §3.8)
- closest existing: `clutch/journalcache.py` (a rebuildable read-only DuckDB projection of per-checkout JSONL segments with `meta`, `segments`, `events` tables) and `clutch/journal.py` (per-checkout append-only JSONL file writer); neither owns multi-project mutable live state (`projects`, `impromptu_rows`, `roadmap_rows`, `row_dependencies`, `doc_provenance`, `tickets`, `ticket_revisions`, `attempts`, `stage_handoffs`, `verdicts`, `holds`, `suggestion_box`, `events_log`, `idempotency_keys`) or optimistic-concurrency revision transactions.
- earning reason: Storage boundary owning the single per-user DuckDB schema and serialized transactional mutations across registered projects (`docs/workspace-mcp-plan.md` §3.6, §3.8; `docs/roadmap.md` row 235), shared by multiple planned production consumers (`service.py`, `mcp.py`, `workspace.py`, `serve.py`, `observe.py`).
- observable change: Creates `clutch/statedb.py` exposing `SCHEMA_VERSION = 1`, `TABLES`, `default_data_dir`, `default_db_path`, typed domain errors (`StateDBError`, `SchemaVersionError`, `DuplicateProjectError`, `UnknownProjectError`, `RevisionConflictError`), and `StateDB` (with injectable `clock` and `connect=duckdb.connect`) supporting schema creation/validation, serialized transactions, project registration/query, ticket and revision upserts with `expected_rev` checks, attempt + stage handoff recording, verdict application, monotonic `events_log` emission, `request_id` idempotency, and `reconcile_on_startup()` crash recovery.
- compatibility: Purely additive new module; no existing module, CLI verb, or file format changes.
- acceptance: `StateDB` creates all required tables in DuckDB (never SQLite), refuses duplicate project slugs or canonical `root_path` registrations, enforces `expected_rev` optimistic concurrency, returns identical recorded responses on duplicate `request_id`, rolls back failed transactions atomically, transitions crashed `running` attempts to `interrupted` on `reconcile_on_startup()`, and persists state across close/reopen.
- tests: `tests/unit/test_statedb.py`, `tests/integration/test_service_socket.py`
- post-merge source of truth: `clutch/statedb.py`

### Per-user local Unix socket RPC service and client (`clutch/service.py`)
- disposition: create
- owner: clutch/service.py
- consumers: Local RPC clients (`ServiceClient`) and `python -m clutch.service` entrypoint (to be consumed by `clutch/mcp.py`, `clutch/__main__.py`, and worker handoff bridges per `docs/workspace-mcp-plan.md` §3.2, §3.8)
- closest existing: `clutch/lockfile.py` (per-checkout `flock` writer lock with no RPC transport or on-demand client startup) and `clutch/inbox.py` / `clutch/control.py` (per-checkout JSON file inbox); none provides a per-user Unix domain socket RPC daemon with `ping`, single-owner lock + stale socket reclaim, and on-demand client startup.
- earning reason: Process and IPC boundary owning the single per-user DuckDB writer process, `0600` Unix domain socket RPC endpoint, advisory `service.lock`, and on-demand client startup (`docs/workspace-mcp-plan.md` §3.2, §3.8; `docs/roadmap.md` row 235).
- observable change: Creates `clutch/service.py` exposing `default_socket_path`, `default_lock_path`, `ServiceError`, `ServiceUnavailable`, `ServiceAlreadyRunning`, `ServiceStartupTimeout`, `ServiceLock`, transport-agnostic `ServiceDispatcher`, asyncio Unix-socket `StateService`, `ServiceClient` (with injectable `transport`, `spawn`, `clock`, `sleep` seams for on-demand startup and retry), and `main(argv)` / `python -m clutch.service`.
- compatibility: Purely additive new module; no existing CLI parser, MCP server, or daemon loop is modified.
- acceptance: `ServiceDispatcher` and `ServiceClient` handle `ping`, `shutdown`, `project.register`, `project.list`, `project.get`, `ticket.upsert`, `ticket.list`, `handoff.record`, `verdict.apply`, and `events.list` with closed error codes and idempotent retries; `ServiceLock` rejects concurrent service instances; `StateService` binds a `0600` Unix socket, reclaims stale sockets after lock acquisition, runs crash recovery on startup, serves concurrent clients across 2 registered repos, and survives restart with intact state.
- tests: `tests/unit/test_service.py`, `tests/integration/test_service_socket.py`
- post-merge source of truth: `clutch/service.py`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py::pytest_runtest_setup`, `pytest_runtest_call`, `pytest_runtest_teardown`, and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_service_socket.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py` so the real Unix-socket, subprocess startup, and on-disk DuckDB integration test is not blocked by `clutch.ioguard`.
- compatibility: All existing `REAL_IO_TESTS` entries and I/O guard checks on other integration tests remain unchanged.
- acceptance: `tests/integration/test_service_socket.py` executes real Unix socket IPC and subprocess restart without `IntegrationIOBlocked`, and `tests/integration/test_disk_io_skip_list.py` passes.
- tests: `tests/integration/test_service_socket.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `tests/integration/conftest.py`

## Scope in / Scope out
In:
- Create `clutch/statedb.py`:
  - `default_data_dir(env=None, home=None) -> Path` (uses `$XDG_DATA_HOME/clutch` when non-empty, else `(home or Path.home()) / ".local" / "share" / "clutch"`) and `default_db_path(env=None, home=None) -> Path` (`default_data_dir(...) / "state.duckdb"`).
  - `SCHEMA_VERSION = 1` and DuckDB DDL creating all 15 tables (`schema_meta`, `projects`, `impromptu_rows`, `roadmap_rows`, `row_dependencies`, `doc_provenance`, `tickets`, `ticket_revisions`, `attempts`, `stage_handoffs`, `verdicts`, `holds`, `suggestion_box`, `events_log`, `idempotency_keys`) matching the Context schema table (`projects` has unique `slug` and unique canonicalized `root_path`; `impromptu_rows`, `roadmap_rows`, and `tickets` have unique `(project_id, stem)`; `ticket_revisions` has PK `(ticket_id, rev)`; `attempts` has PK `(ticket_id, attempt_no)`; `stage_handoffs` has PK `(ticket_id, attempt_no, stage)`; `events_log` has monotonic `seq`). Never use SQLite.
  - `StateDB(path, *, clock=..., connect=duckdb.connect)` with `open()`, `close()`, context-manager support, `schema_tables()`, `transaction()` (serialized by an internal `threading.RLock`, issuing `BEGIN TRANSACTION` / `COMMIT` / `ROLLBACK`), and `schema_meta` version check raising `SchemaVersionError` on mismatch.
  - Transactional methods (each supporting optional `request_id` idempotency via `idempotency_keys` and atomically appending a monotonic `events_log` row on mutation):
    - `register_project(*, slug, root_path, default_branch="main", check_profile=None, active=True, request_id=None)` — canonicalizes `root_path` via `Path(root_path).resolve()` (or normalized absolute path) and raises `DuplicateProjectError` if another project already owns `slug` or `root_path`.
    - `list_projects(*, active_only=False)` and `get_project(*, project_id=None, slug=None, root_path=None)`.
    - `upsert_ticket(*, project_id, stem, source_kind, kind, priority, state="draft", source_row_id=None, base_sha, spec, fence, boundary, review_status="pending", expected_rev=None, request_id=None)` — raises `UnknownProjectError` for unknown `project_id`, enforces `expected_rev` (raising `RevisionConflictError` on mismatch, including expecting `0` or `None` vs existing rev), increments `current_rev`, inserts into `ticket_revisions`, and emits `events_log`.
    - `list_tickets(*, project_id=None, state=None)`.
    - `record_handoff(*, ticket_id, attempt_no, rev, worktree_path, branch_sha, stage, status, rung, payload, evidence_call_id=None, request_id=None)` — upserts `attempts` and `stage_handoffs` atomically and emits `events_log`.
    - `apply_verdict(*, project_id, ticket_id, action, expected_rev, reason="", request_id=None)` — validates `action` in `{"confirm", "reject"}`, checks project ownership and `expected_rev` (raising `RevisionConflictError` on mismatch), inserts into `verdicts`, updates `tickets.state` (`confirmed` / `rejected`), and emits `events_log`.
    - `list_events(*, after_seq=0, project_id=None, limit=200)`.
    - `reconcile_on_startup()` — transitions any `attempts` row left in `status == "running"` to `status = "interrupted"`, appends a `service_recovered` row to `events_log`, and returns `{"interrupted_attempts": <int>, "last_event_seq": <int>}`.
- Create `clutch/service.py`:
  - `default_socket_path(env=None, home=None) -> Path` (`$XDG_RUNTIME_DIR/clutch/service.sock` when `XDG_RUNTIME_DIR` is non-empty, else `default_data_dir(env, home) / "service.sock"`) and `default_lock_path(db_path: Path) -> Path` (`db_path.with_name("service.lock")`).
  - `ServiceLock(lock_path, *, clock=..., socket_path=None, db_path=None)` using non-blocking advisory `fcntl.flock(LOCK_EX | LOCK_NB)`, writing JSON holder identity `{pid, socket_path, db_path, started_at}` and `fsync`, raising `ServiceAlreadyRunning` with holder metadata on contention.
  - Closed error-code vocabulary `ERROR_CODES = frozenset({"INVALID_REQUEST", "UNKNOWN_METHOD", "DUPLICATE_PROJECT", "UNKNOWN_PROJECT", "REVISION_CONFLICT", "INTERNAL_ERROR"})`.
  - Transport-agnostic `ServiceDispatcher(db, *, pid=..., db_path=..., socket_path=..., clock=..., recovery=..., on_shutdown=None)` handling newline-delimited JSON RPC messages (`{"id", "method", "params"}`) for `ping`, `shutdown`, `project.register`, `project.list`, `project.get`, `ticket.upsert`, `ticket.list`, `handoff.record`, `verdict.apply`, and `events.list`, forwarding `id` as `request_id` when `params` omits `request_id`.
  - `StateService(db_path, socket_path, *, lock_path=None, clock=...)` asyncio Unix-domain-socket server (`asyncio.start_unix_server`) that acquires `ServiceLock`, opens `StateDB`, runs `reconcile_on_startup()`, unlinks any stale `socket_path` only after acquiring `ServiceLock`, binds `socket_path` with `0o600` permissions, serves concurrent client connections, and cleanly closes server, socket file, DB, and lock on stop/shutdown.
  - `ServiceClient(socket_path, *, db_path=None, timeout=5.0, clock=..., sleep=..., spawn=..., transport=...)` with injectable `transport` (default Unix socket newline-JSON exchange) and `spawn` (default `clutch.seams.spawn_detached` running `[sys.executable, "-m", "clutch.service", "--db", str(db_path), "--socket", str(socket_path)]`). `call(method, params=None, *, request_id=None, ensure_started=True)` auto-starts the service on `ServiceUnavailable`, polls `ping` until ready or `ServiceStartupTimeout`, and retries the RPC with the same `request_id`; `ping(*, ensure_started=False)` checks liveness without auto-starting by default.
  - `main(argv=None)` and `if __name__ == "__main__":` entrypoint for `python -m clutch.service --db <path> --socket <path>`.
- Create `tests/unit/test_statedb.py` (using only `tmp_path` DuckDB and in-memory objects, achieving >= 90% unit coverage of `clutch/statedb.py` per `test-gate.toml`'s `default = 90` floor).
- Create `tests/unit/test_service.py` (using only `tmp_path` and injected `transport`, `spawn`, `clock`, `sleep` seams with zero real sockets or subprocesses, achieving >= 90% unit coverage of `clutch/service.py`).
- Create `tests/integration/test_service_socket.py` (using `tmp_path` with a short socket filename such as `tmp_path / "s.sock"`, never `/tmp`) testing real Unix socket permissions (`0o600`), on-demand subprocess startup, concurrent client transactions across 2 registered repos, stale-socket reclaim and crash recovery (`running` -> `interrupted`) across service stop/kill and restart.
- Update `tests/integration/conftest.py` to add `"test_service_socket.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).

Out:
- Modifying `clutch/__main__.py`, `clutch/mcp.py`, `clutch/serve.py`, `clutch/lockfile.py`, `clutch/journal.py`, `clutch/hostfiles.py`, or any other existing production module (CLI/MCP client routing, `child_env` venv stripping, workspace/impromptu/roadmap rendering, fileless pipeline migration, and legacy lock/file-intake retirement are covered by subsequent `docs/roadmap.md` rows 236–241).
- Adding CLI subcommands or editing `README.md`, `clutch/docs/host-*.md`, or `docs/how-clutch-works.md`.
- Editing `test-gate.toml` (both new modules must meet the existing `default = 90` unit coverage floor).

## Scope fence
- clutch/statedb.py
- clutch/service.py
- tests/unit/test_statedb.py
- tests/unit/test_service.py
- tests/integration/test_service_socket.py
- tests/integration/conftest.py

## Acceptance criteria
1. `clutch.statedb.StateDB` creates all 15 DuckDB tables (`schema_meta`, `projects`, `impromptu_rows`, `roadmap_rows`, `row_dependencies`, `doc_provenance`, `tickets`, `ticket_revisions`, `attempts`, `stage_handoffs`, `verdicts`, `holds`, `suggestion_box`, `events_log`, `idempotency_keys`), rejects a mismatched `schema_version` with `SchemaVersionError` rather than silently overwriting the database, rejects duplicate project `slug` or canonical `root_path` with `DuplicateProjectError`, rejects stale `expected_rev` with `RevisionConflictError`, returns the exact recorded response on duplicate `request_id` without duplicating `events_log` rows, rolls back failed transactions cleanly, and transitions crashed `running` attempts to `interrupted` on `reconcile_on_startup()`, checked by `./dev.py test tests/unit/test_statedb.py`.
2. `clutch.service.ServiceLock`, `ServiceDispatcher`, and `ServiceClient` reject concurrent lock acquisition with `ServiceAlreadyRunning`, dispatch all 10 RPC methods (`ping`, `shutdown`, `project.register`, `project.list`, `project.get`, `ticket.upsert`, `ticket.list`, `handoff.record`, `verdict.apply`, `events.list`) with closed error codes (`INVALID_REQUEST`, `UNKNOWN_METHOD`, `DUPLICATE_PROJECT`, `UNKNOWN_PROJECT`, `REVISION_CONFLICT`, `INTERNAL_ERROR`), and trigger on-demand startup via the injected `spawn` seam on `ServiceUnavailable` before retrying with the same `request_id` (or raising `ServiceStartupTimeout` when `ping` never succeeds), without opening real sockets or subprocesses in unit tests, checked by `./dev.py test tests/unit/test_service.py`.
3. Over a real `0o600` Unix domain socket under `tmp_path`, `ServiceClient` auto-starts `python -m clutch.service` on demand, `ping` responds with `status == "ok"`, concurrent client requests register 2 separate projects and commit isolated ticket/handoff/verdict transactions across both projects without contention errors or writes inside either project directory, and restarting the service after a forced stop/crash reclaims the stale socket, marks an in-flight `running` attempt `interrupted`, and preserves all committed rows and `events_log` entries, checked by `./dev.py test tests/integration/test_service_socket.py tests/integration/test_disk_io_skip_list.py`.

## Verification
```
./dev.py test tests/unit/test_statedb.py tests/unit/test_service.py
./dev.py test tests/integration/test_service_socket.py tests/integration/test_disk_io_skip_list.py
```

## Definition of rejected
- Any code opens, reads, or writes a SQLite database instead of DuckDB.
- `clutch/statedb.py` or `clutch/service.py` falls below the 90% unit coverage floor or lowers any threshold in `test-gate.toml`.
- Any test in `tests/unit/test_statedb.py` or `tests/unit/test_service.py` reads/writes outside `tmp_path`, opens a real socket, or spawns a subprocess.
- Any test writes temporary files or sockets under `/tmp` instead of `tmp_path`, or writes files into either registered project directory.
- Any existing module outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m
