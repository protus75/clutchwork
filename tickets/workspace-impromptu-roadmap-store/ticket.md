---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- mcp-and-cli-service-client

## Context
- docs/workspace-mcp-plan.md#3.2
- docs/workspace-mcp-plan.md#3.3
- docs/workspace-mcp-plan.md#3.8
- docs/workspace-mcp-plan.md#4.
- clutch/statedb.py::_SCHEMA
- clutch/statedb.py::StateDB
- clutch/service.py::ERROR_CODES
- clutch/service.py::ServiceDispatcher
- clutch/service.py::StateService
- clutch/service.py::ServiceClient
- clutch/service.py::main
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer
- clutch/__main__.py::_service_command
- clutch/__main__.py::_parser
- clutch/__main__.py::main
- tests/unit/test_mcp_tools.py::test_schemas_and_prompts
- tests/unit/test_mcp_app_dashboard.py::test_dashboard_tools
- tests/integration/conftest.py::REAL_IO_TESTS

## Goal / Why
Deliver Phase 2 of `docs/workspace-mcp-plan.md` (`docs/roadmap.md` row 237): add `clutch/workspace.py` to own `<workspace>/workspace.yaml` (including per-project test/check profile auto-detection on `clutch project add` with zero files written into target repositories), add transactional `impromptu_rows`, `roadmap_rows`, `row_dependencies`, and import reconciliation methods to `clutch/statedb.py` and `clutch/service.py`, expose `clutch_impromptu_add`, `clutch_roadmap_row_upsert`, `clutch_row_order`, and `clutch_workspace_import` via `clutch/mcp.py`, and render `<workspace>/impromptu.md` and `<workspace>/roadmap.md` atomically with digest tamper detection.

Today `clutch/statedb.py` defines the `impromptu_rows`, `roadmap_rows`, and `row_dependencies` tables, but nothing populates them, orders rows, auto-detects per-project check profiles into `<workspace>/workspace.yaml`, renders the one-way Markdown queue views, or detects and reconciles manual edits to those views. Completing Phase 2 gives chat sessions and the upcoming unified `serve` scheduler an authoritative, contention-free DuckDB queue store paired with readable Markdown views and a safe manual-edit import path.

## Boundary contract
### Workspace config, check-profile auto-detection, and Markdown views (`clutch/workspace.py`)
- disposition: create
- owner: clutch/workspace.py
- consumers: `clutch/service.py`, `clutch/__main__.py`, and future Phase 4–5 `serve`/`fold` modules
- closest existing: `clutch/roadmap.py` (single-repo `docs/roadmap.md` 8-column parser and in-place file editor coupled to `tickets/<stem>/` and `clutch.box`) and `clutch/config.py` (per-repo `config.yaml` loader)
- earning reason: Storage and configuration boundary for the multi-project `<workspace>/` directory (`workspace.yaml`, 8-column `impromptu.md`, 9-column `roadmap.md` with digest tamper detection) consumed by both `clutch/service.py` and `clutch/__main__.py` without coupling to legacy single-repo `tickets/` or `config.yaml`.
- observable change: Create `clutch/workspace.py` with `WorkspaceError`, Pydantic models (`CheckProfile`, `ProjectEntry`, `WorkspaceConfig`), `default_workspace_dir(env=None)`, `load_workspace(workspace_dir)`, `upsert_workspace_project(workspace_dir, entry)`, `detect_check_profile(root_path)`, `render_impromptu(rows)`, `render_roadmap(rows)`, `parse_impromptu(text)`, `parse_roadmap(text)`, `check_digest(path, queue)`, `atomic_write(path, text)`, and `write_view(workspace_dir, queue, rows, *, force=False)`.
- compatibility: Purely additive module; `clutch/roadmap.py` and legacy single-repo `docs/roadmap.md` remain untouched.
- acceptance: `detect_check_profile` detects Python (`uv run pytest`), Node (`pnpm test` or `npm test`), Rust (`cargo test`), and Go (`go test ./...`) projects without writing to `root_path` (and never hardcodes repo-local scripts under `clutch/`); `write_view` atomically writes digest-stamped Markdown and refuses to overwrite when a file's body digest disagrees (`status="needs_import"`, `needs_import=True`); `parse_impromptu` and `parse_roadmap` round-trip rendered views and manual edits.
- tests: `tests/unit/test_workspace_store.py`, `tests/integration/test_workspace_store_service.py`
- post-merge source of truth: `clutch/workspace.py`

### Queue row and import transactions (`clutch/statedb.py::StateDB`)
- disposition: extend
- owner: clutch/statedb.py
- consumers: `clutch/service.py` and unit tests
- observable change: Add `DuplicateRowError` and `UnknownRowError` subclasses of `StateDBError`, and add transactional `StateDB` methods over the existing `impromptu_rows`, `roadmap_rows`, and `row_dependencies` tables (`SCHEMA_VERSION` stays `1`, `TABLES` unchanged): `add_impromptu_row`, `list_impromptu_rows`, `upsert_roadmap_row`, `list_roadmap_rows`, `order_row`, and `import_queue_rows`. Support `<project>:<stem>`, bare `<stem>` (defaulting to the row's own project), and `#<row_id>` references for `depends_on` and `runs_before`.
- compatibility: Existing 15-table schema, `SCHEMA_VERSION == 1`, and all Phase 1 `StateDB` methods remain unchanged.
- acceptance: Monotonic `row_id` assignment, duplicate `(project_id, stem)` refusal via `DuplicateRowError`, unknown row refusal via `UnknownRowError`, cross-project dependency resolution, idempotent `request_id` replay, and `import_queue_rows` reconciliation preserving already-merged rows all pass with `clutch/statedb.py` at or above the 90% unit coverage floor.
- tests: `tests/unit/test_workspace_store.py`, `tests/unit/test_statedb.py`
- post-merge source of truth: `clutch/statedb.py`

### Workspace queue RPCs and atomic rendering (`clutch/service.py`)
- disposition: extend
- owner: clutch/service.py
- consumers: `clutch/mcp.py`, `clutch/__main__.py`, and service clients
- observable change: Add `"DUPLICATE_ROW"`, `"UNKNOWN_ROW"`, and `"WORKSPACE_ERROR"` to `ERROR_CODES` and map `DuplicateRowError`, `UnknownRowError`, and `WorkspaceError` in `ServiceDispatcher.dispatch`. Accept optional `workspace_dir=None` in `ServiceDispatcher.__init__`, `StateService.__init__`, and `--workspace` in `clutch/service.py::main` (defaulting from `CLUTCH_WORKSPACE`). Register RPC methods `impromptu.add`, `impromptu.list`, `roadmap.upsert`, `roadmap.list`, `row.order`, `workspace.import`, and `workspace.status`. After each row mutation (`impromptu.add`, `roadmap.upsert`, `row.order`), when a workspace directory is supplied or configured, call `write_view` and include `"render"` in the response; `workspace.import` parses edited views, reconciles them via `StateDB.import_queue_rows`, and force-renders fresh digests.
- compatibility: All Phase 1 RPC methods, lock semantics, socket protocol, and startup recovery remain unchanged.
- acceptance: Row mutations atomically render views when clean, return `render.needs_import == True` without overwriting hand-edited files, and `workspace.import` reconciles manual edits and clears `needs_import`; `clutch/service.py` stays at or above the 90% unit coverage floor.
- tests: `tests/unit/test_workspace_store.py`, `tests/unit/test_service.py`, `tests/integration/test_workspace_store_service.py`
- post-merge source of truth: `clutch/service.py`

### Workspace queue MCP tools (`clutch/mcp.py::ClutchMCPServer`)
- disposition: extend
- owner: clutch/mcp.py
- consumers: `clutch mcp serve` stdio clients (Antigravity, Claude Code, MCP App dashboard)
- observable change: Register four model+app tools in `TOOLS` (growing the app tool catalog from 32 to 36): `clutch_impromptu_add`, `clutch_roadmap_row_upsert`, `clutch_row_order`, and `clutch_workspace_import`. Allow optional `check_profile: dict | None = None` on `clutch_project_register` (omitted from RPC params when `None`). Route all four new tools through `self._service_client()` before `self.checkout()` without opening DuckDB directly.
- compatibility: All 32 existing MCP tools, `clutch_service_status` response shape, prompts, resources, and repo resolution remain unchanged.
- acceptance: All four tools have visibility `("model", "app")`, proxy through `ServiceClient`, map `ServiceError` to structured `isError: True` responses, and keep `clutch/mcp.py` at or above the 90% unit coverage floor.
- tests: `tests/unit/test_workspace_store.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_mcp_surface_contract.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/integration/test_workspace_store_service.py`
- post-merge source of truth: `clutch/mcp.py`

### CLI `project add` check-profile auto-detection and `--workspace` (`clutch/__main__.py`)
- disposition: extend
- owner: clutch/__main__.py
- consumers: Operators and scripts running `clutch project add`
- observable change: Add optional `--workspace DIR` to `clutch project add`. Detect `check_profile` via `clutch.workspace.detect_check_profile(root)` (including `"check_profile"` in the `project.register` RPC payload when non-empty), and when `--workspace` or `CLUTCH_WORKSPACE` is supplied, persist the project entry and detected profile to `<workspace>/workspace.yaml` via `upsert_workspace_project` without writing any file inside `root_path`. Update `project add` help text and its doc rows in `clutch/docs/host-running.md`, `docs/how-clutch-works.md`, and `README.md`.
- compatibility: Invoking `clutch project add <empty_dir>` without `--workspace` emits the exact same `project.register` payload as Phase 1 (`tests/unit/test_mcp_cli_service_client.py` remains unchanged and passing).
- acceptance: `clutch project add` auto-detects project check profiles, writes `<workspace>/workspace.yaml` when `--workspace` is provided, writes zero files inside the target repository, and passes `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, and `tests/integration/test_help.py`.
- tests: `tests/unit/test_workspace_store.py`, `tests/unit/test_mcp_cli_service_client.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_workspace_store_service.py`, `tests/integration/test_help.py`
- post-merge source of truth: `clutch/__main__.py`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_workspace_store_service.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries and I/O guard enforcement remain unchanged.
- acceptance: `tests/integration/test_workspace_store_service.py` executes real Unix socket IPC and atomic file rendering under `tmp_path`, and `tests/integration/test_disk_io_skip_list.py` passes.
- tests: `tests/integration/test_workspace_store_service.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `clutch/workspace.py`, `tests/integration/conftest.py`

## Scope in / Scope out
In:
- Create `clutch/workspace.py`:
  - Define `WorkspaceError(Exception)`, `IMPROMPTU_COLUMNS = ("#", "Project", "Stem", "Kind", "P", "Depends on", "Runs before", "Content")`, and `ROADMAP_COLUMNS = ("#", "Project", "Stem", "Owner", "Kind", "P", "Depends on", "Runs before", "Content")`.
  - Define Pydantic v2 models with `ConfigDict(extra="forbid")`: `CheckProfile(test_argv: list[str] = [], gate_argv: list[str] = [], env: dict[str, str] = {})`, `ProjectEntry(slug: str, root_path: str, default_branch: str = "main", active: bool = True, check_profile: CheckProfile = Field(default_factory=CheckProfile))`, and `WorkspaceConfig(projects: list[ProjectEntry] = [], max_runs: int = 2, author_ahead: int = 3, provider_routes: dict[str, str] = {})`.
  - Implement `default_workspace_dir(env=None) -> Path | None` reading `CLUTCH_WORKSPACE` when non-empty.
  - Implement `detect_check_profile(root_path: Path) -> dict` using read-only filesystem checks (never writing inside `root_path` and never naming repo-local scripts under `clutch/`, so `tests/integration/test_engine_text_verbs.py` stays green):
    - `pyproject.toml` -> `{"test_argv": ["uv", "run", "pytest"], "gate_argv": [], "env": {}}`
    - `package.json` + `pnpm-lock.yaml` -> `{"test_argv": ["pnpm", "test"], "gate_argv": [], "env": {}}`
    - `package.json` -> `{"test_argv": ["npm", "test"], "gate_argv": [], "env": {}}`
    - `Cargo.toml` -> `{"test_argv": ["cargo", "test"], "gate_argv": [], "env": {}}`
    - `go.mod` -> `{"test_argv": ["go", "test", "./..."], "gate_argv": [], "env": {}}`
    - Otherwise `{}`.
  - Implement `load_workspace(workspace_dir: Path) -> WorkspaceConfig` (reading `<workspace_dir>/workspace.yaml`, raising `WorkspaceError` if missing, invalid YAML, or schema-invalid) and `upsert_workspace_project(workspace_dir: Path, entry: ProjectEntry) -> WorkspaceConfig` (loading existing `workspace.yaml` if present or starting empty, upserting by `slug` or resolved `root_path`, and atomically writing `workspace.yaml`).
  - Implement `compute_digest(body: str) -> str`, `atomic_write(path: Path, text: str) -> None` (temp file in `path.parent` -> `flush` -> `os.fsync` -> `os.replace`), `check_digest(path: Path, queue: Literal["impromptu", "roadmap"]) -> dict`, and `write_view(workspace_dir: Path, queue: Literal["impromptu", "roadmap"], rows: list[dict], *, force: bool = False) -> dict`:
    - Stamp line 1 as `<!-- clutch:view queue=<queue> sha256=<64-hex> -->\n` where `<64-hex>` is `sha256` of the remainder of the file.
    - When `target` exists and `not force` and `check_digest(target, queue)["needs_import"]` is `True`, leave `target` untouched and return `{"queue": queue, "path": str(target), "status": "needs_import", "needs_import": True}`.
    - Otherwise atomically write the rendered text and return `{"queue": queue, "path": str(target), "status": "rendered", "needs_import": False, "digest": digest}`.
  - Implement `render_impromptu(rows: list[dict]) -> str` (8-column flat append-ordered table under `# Impromptu`, struck `~~` stem with `merged <short_sha>` prefix when `state == "merged"`), `render_roadmap(rows: list[dict]) -> str` (9-column tables grouped under `### <milestone>` headings with no phase-gate blocks), `parse_impromptu(text: str) -> list[dict]`, and `parse_roadmap(text: str) -> list[dict]` (raising `WorkspaceError` on missing/malformed table headers or duplicate row numbers or `(project, stem)` pairs).
- `clutch/statedb.py`:
  - Add `DuplicateRowError(StateDBError)` and `UnknownRowError(StateDBError)`.
  - Add transactional methods using `_mutation` and the existing `impromptu_rows`, `roadmap_rows`, and `row_dependencies` tables (do not alter `_SCHEMA`, `TABLES`, or `SCHEMA_VERSION`):
    - `add_impromptu_row(*, project, stem, kind="feature", priority="P1", content, depends_on=(), runs_before=(), state="confirmed", merged_sha=None, request_id=None)`: validates project, kind, priority, non-empty stem/content; enforces unique `(project_id, stem)` via `DuplicateRowError`; assigns monotonic `row_id`; writes `impromptu_rows` and `row_dependencies`; returns row dict with `project_slug`, `depends_on`, and `runs_before`.
    - `list_impromptu_rows(*, project=None, include_merged=True)`: returns rows ordered by `row_id ASC` with `project_slug`, `depends_on`, and `runs_before` (`stem` for same project, `<slug>:<stem>` for cross-project).
    - `upsert_roadmap_row(*, milestone, project, stem, owner="roadmap", kind="feature", priority="P1", content, depends_on=(), runs_before=(), state="confirmed", merged_sha=None, row_id=None, request_id=None)`: inserts with monotonic `row_id` or updates existing `(project_id, stem)` / `row_id` in place (preserving `row_id`, `created_at`, and merged state if already merged); replaces `row_dependencies`; returns enriched row dict.
    - `list_roadmap_rows(*, project=None, milestone=None, include_merged=True)`: returns rows ordered by `row_id ASC` with `project_slug`, `depends_on`, and `runs_before`.
    - `order_row(*, queue, project=None, stem=None, row_id=None, priority=None, depends_on=None, runs_before=None, request_id=None)`: updates priority and/or dependency edges for an existing row (raising `UnknownRowError` if missing, `ValueError` on invalid queue/priority/reference).
    - `import_queue_rows(*, queue, parsed_rows, request_id=None)`: reconciles parsed rows into `impromptu_rows` or `roadmap_rows` + `row_dependencies` in one transaction, updating unsettled changed rows, preserving already-merged rows, and inserting new rows with monotonic `row_id`, returning `{"queue": queue, "inserted": int, "updated": int, "unchanged": int, "rows": [...]}`.
  - Resolve dependency tokens `<project>:<stem>`, bare `<stem>` (same project), and `#<row_id>` (same queue) into `(target_project_id, target_stem)` and reject unknown projects/row numbers with `UnknownProjectError` / `UnknownRowError` / `ValueError`.
- `clutch/service.py`:
  - Extend `ERROR_CODES` with `"DUPLICATE_ROW"`, `"UNKNOWN_ROW"`, `"WORKSPACE_ERROR"`, and map `DuplicateRowError`, `UnknownRowError`, and `WorkspaceError` in `ServiceDispatcher.dispatch`.
  - Add optional `workspace_dir=None` to `ServiceDispatcher.__init__`, `StateService.__init__`, and `--workspace` to `clutch/service.py::main` (defaulting to `default_workspace_dir()`).
  - Add RPC methods `impromptu.add`, `impromptu.list`, `roadmap.upsert`, `roadmap.list`, `row.order`, `workspace.import`, and `workspace.status` to `ServiceDispatcher`, passing `request_id` for the four mutating methods.
  - When a workspace directory is passed via `workspace` param or configured on the dispatcher, run `write_view` after `impromptu.add`, `roadmap.upsert`, and `row.order` and attach `"render"` to the returned dict; implement `workspace.import` to parse `<workspace>/<queue>.md`, call `db.import_queue_rows`, and call `write_view(..., force=True)`; implement `workspace.status` to return `check_digest` status for both `impromptu` and `roadmap`.
- `clutch/mcp.py`:
  - Add Pydantic models (`ConfigDict(extra="forbid")`) and register four tools in `TOOLS` with visibility `("model", "app")`:
    - `clutch_impromptu_add` -> `impromptu.add`
    - `clutch_roadmap_row_upsert` -> `roadmap.upsert`
    - `clutch_row_order` -> `row.order`
    - `clutch_workspace_import` -> `workspace.import`
  - Add optional `check_profile: dict[str, Any] | None = None` to `ProjectRegister` (sending `"check_profile"` in `project.register` only when not `None`).
  - Route all four new tools in `ClutchMCPServer.call_tool()` before `self.checkout()` through `self._service_client()` without opening DuckDB directly.
- `clutch/__main__.py`:
  - Add `--workspace` (`type=Path`) argument to `project add` and update its help strings (`summary`, `does`, `writes`, `examples`) to document check-profile auto-detection and `--workspace`.
  - In `_service_command` for `project add`: call `detect_check_profile(root)`, include `"check_profile": profile` in `project.register` params only when `profile` is non-empty, and when `args.workspace` (or `default_workspace_dir(env)`) is set, persist the project entry via `upsert_workspace_project`.
- Documentation updates:
  - `clutch/docs/host-running.md`: update the `project add` row to mention `--workspace` and check-profile auto-detection (keep all other rows unchanged).
  - `docs/how-clutch-works.md`: update the `project add` row in section 2.1 to match.
  - `README.md`: update the `project add` comment in the Observing block to mention `--workspace`.
- `tests/unit/test_mcp_tools.py`:
  - Add `"clutch_impromptu_add"`, `"clutch_roadmap_row_upsert"`, `"clutch_row_order"`, and `"clutch_workspace_import"` to the exact tool-name set in `test_schemas_and_prompts` (nothing else changes).
- `tests/unit/test_mcp_app_dashboard.py`:
  - Update only line 65 from `assert len(catalog) == 32` to `assert len(catalog) == 36`.
- Create `tests/unit/test_workspace_store.py` (using only `tmp_path` and fakes, zero real sockets or subprocesses):
  - `clutch/workspace.py`: `detect_check_profile` across Python (`pyproject.toml`), Node (`pnpm` and `npm`), Rust, Go, and empty dir; `load_workspace` valid and malformed errors; `upsert_workspace_project`; `render_impromptu` / `render_roadmap` (including struck merged rows with short-SHA and cross-project references); `parse_impromptu` / `parse_roadmap` round-trip and error cases; `check_digest` + `write_view` atomic write and `needs_import` tamper refusal without clobbering manual edits.
  - `clutch/statedb.py`: `add_impromptu_row`, `list_impromptu_rows`, `upsert_roadmap_row`, `list_roadmap_rows`, `order_row`, `import_queue_rows` (including duplicate/unknown errors, `#<row_id>` and `<project>:<stem>` dependencies, idempotency, and preserving merged rows on import).
  - `clutch/service.py`: `ServiceDispatcher` tests for `impromptu.add`, `impromptu.list`, `roadmap.upsert`, `roadmap.list`, `row.order`, `workspace.import`, `workspace.status`, and error codes (`DUPLICATE_ROW`, `UNKNOWN_ROW`, `WORKSPACE_ERROR`).
  - `clutch/mcp.py`: `ClutchMCPServer` routing for `clutch_impromptu_add`, `clutch_roadmap_row_upsert`, `clutch_row_order`, `clutch_workspace_import`, and `clutch_project_register` with/without `check_profile` via an injected fake `ServiceClient` without invoking `checkout()`.
  - `clutch/__main__.py`: `project add` auto-detecting a Python `pyproject.toml` profile (`["uv", "run", "pytest"]`) and writing `<workspace>/workspace.yaml` with `--workspace` while leaving the target project directory unmodified.
- Create `tests/integration/test_workspace_store_service.py` (using `tmp_path` with a short socket path, never `/tmp`):
  - Monkeypatches `duckdb.connect` in the client process to assert zero direct DuckDB opens by MCP/CLI clients.
  - Registers two target repos (`repo_a` with `pyproject.toml`, `repo_b` with `package.json` + `pnpm-lock.yaml`) via `clutch project add --workspace <ws>`, verifying `<ws>/workspace.yaml` records both detected check profiles and both target repos remain untouched (`before == after`).
  - Calls `clutch_impromptu_add`, `clutch_roadmap_row_upsert` (with cross-project dependency `repo-a:<stem>`), and `clutch_row_order` through `ClutchMCPServer` over the real Unix socket, verifying `<ws>/impromptu.md` and `<ws>/roadmap.md` are atomically rendered with valid digest headers.
  - Hand-edits `<ws>/impromptu.md` (modifying an existing row's content/priority and appending a new row), then calls `clutch_impromptu_add` and verifies the service refuses to overwrite the hand-edited file (`render["needs_import"] is True` and the manual edit remains on disk).
  - Calls `clutch_workspace_import`, verifies the manual edit and appended row are reconciled into DuckDB, the digest header is refreshed (`needs_import` clears), and `service stop` shuts down cleanly.
- `tests/integration/conftest.py`:
  - Add `"test_workspace_store_service.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).

Out:
- Fileless ticket authoring, `clutch_worker_handoff`, `hostfiles.py` retirement, or `serve` scheduler changes (covered by `docs/roadmap.md` rows 238–241).
- LLM-driven `clutch_roadmap_fold` from `docs/*.md` or MCP `InitializeResult.instructions` (covered by `docs/roadmap.md` rows 242–243).
- Dashboard HTML/JS UI changes (`clutch/ui/dashboard.html` covered by `docs/roadmap.md` row 244).
- Modifying `clutch/roadmap.py` or `test-gate.toml`.

## Scope fence
- clutch/workspace.py
- clutch/statedb.py
- clutch/service.py
- clutch/mcp.py
- clutch/__main__.py
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- README.md
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_workspace_store.py
- tests/integration/test_workspace_store_service.py
- tests/integration/conftest.py

## Acceptance criteria
1. `clutch/workspace.py` loads and upserts `<workspace>/workspace.yaml`, auto-detects Python (`uv run pytest`), Node (`pnpm test` and `npm test`), Rust (`cargo test`), and Go (`go test ./...`) check profiles without writing into target repositories or naming repo-local scripts under `clutch/`, renders digest-stamped 8-column `impromptu.md` and 9-column `roadmap.md` tables atomically, refuses to overwrite hand-edited files (`status == "needs_import"`, `needs_import is True`, not silently clobbering manual edits), and parses both tables back cleanly, checked by `./dev.py test tests/unit/test_workspace_store.py tests/integration/test_engine_text_verbs.py`.
2. `clutch/statedb.py` and `clutch/service.py` execute transactional `impromptu.add`, `impromptu.list`, `roadmap.upsert`, `roadmap.list`, `row.order`, `workspace.import`, and `workspace.status` RPCs over the existing 15-table schema (`SCHEMA_VERSION == 1`), resolving `<project>:<stem>`, bare `<stem>`, and `#<row_id>` dependencies, refusing duplicate/unknown rows with `DUPLICATE_ROW`/`UNKNOWN_ROW` (not `INTERNAL_ERROR`), and preserving already-merged rows on import, checked by `./dev.py test tests/unit/test_workspace_store.py tests/unit/test_statedb.py tests/unit/test_service.py`.
3. `clutch/mcp.py` exposes `clutch_impromptu_add`, `clutch_roadmap_row_upsert`, `clutch_row_order`, and `clutch_workspace_import` with visibility `("model", "app")` (bringing the app tool catalog from 32 to 36), proxies them through `ServiceClient` before `checkout()` without opening DuckDB, and `clutch/__main__.py` supports `clutch project add --workspace` with check-profile auto-detection while keeping Phase 1 CLI/MCP tests, CLI help, and command docs aligned, checked by `./dev.py test tests/unit/test_workspace_store.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/integration/test_help.py`.
4. Over a real Unix socket under `tmp_path` with `duckdb.connect` monkeypatched to fail in the client process, `clutch project add --workspace` records detected profiles in `<workspace>/workspace.yaml` with zero writes to target repos, MCP `clutch_impromptu_add`/`clutch_roadmap_row_upsert`/`clutch_row_order` atomically render `<workspace>/impromptu.md` and `<workspace>/roadmap.md`, hand-editing `impromptu.md` triggers `needs_import: True` without overwriting the edit, and `clutch_workspace_import` reconciles the edit into DuckDB and clears `needs_import`, checked by `./dev.py test tests/integration/test_workspace_store_service.py tests/integration/test_disk_io_skip_list.py`.

## Verification
```
./dev.py test tests/unit/test_workspace_store.py tests/unit/test_statedb.py tests/unit/test_service.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py
./dev.py test tests/integration/test_workspace_store_service.py tests/integration/test_help.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Any target repository has files created or modified by `clutch project add`, `detect_check_profile`, or any workspace/queue operation.
- `clutch/mcp.py` or `clutch/__main__.py` imports `StateDB` or opens `state.duckdb` directly instead of proxying through `ServiceClient`.
- `clutch/statedb.py` changes `SCHEMA_VERSION` or alters `TABLES`, breaking `tests/unit/test_statedb.py`.
- `write_view` overwrites a hand-edited `impromptu.md` or `roadmap.md` instead of preserving the edit and returning `needs_import: True`.
- `clutch/workspace.py`, `clutch/statedb.py`, `clutch/service.py`, or `clutch/mcp.py` drops below the 90% unit coverage floor in `test-gate.toml`.
- `tests/unit/test_mcp_app_dashboard.py` changes anything beyond the catalog count on line 65.
- Any test in `tests/unit/test_workspace_store.py` opens a real socket, spawns a subprocess, or reads/writes outside `tmp_path`, or any integration test writes under `/tmp`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m
