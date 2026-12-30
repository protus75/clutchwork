---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- statedb-schema-and-service

## Context
- docs/workspace-mcp-plan.md#3.2
- docs/workspace-mcp-plan.md#3.8
- docs/workspace-mcp-plan.md#4.
- clutch/service.py::ServiceClient
- clutch/service.py::ServiceDispatcher
- clutch/service.py::ServiceError
- clutch/service.py::ServiceUnavailable
- clutch/service.py::ServiceStartupTimeout
- clutch/service.py::default_socket_path
- clutch/statedb.py::_SCHEMA
- clutch/statedb.py::default_db_path
- clutch/statedb.py::StateDB.register_project
- clutch/statedb.py::StateDB.list_projects
- clutch/statedb.py::StateDB.list_tickets
- clutch/providers.py::child_env
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer
- clutch/mcp.py::_error
- clutch/__main__.py::_parser
- clutch/__main__.py::main
- tests/unit/test_mcp_tools.py::test_schemas_and_prompts
- tests/unit/test_mcp_app_dashboard.py::test_dashboard_tools
- tests/integration/conftest.py::REAL_IO_TESTS

## Goal / Why
Connect `clutch mcp serve` and the CLI's service/project observation and control verbs to the per-user Unix-domain-socket service (`clutch/service.py`) without opening DuckDB directly in client processes, and strip global Clutch environment variables (`VIRTUAL_ENV` and `PYTHONPATH`) in `clutch/providers.py::child_env` so target-project commands use their own toolchains (`docs/workspace-mcp-plan.md` Phase 1 and `docs/roadmap.md` row 236).

Today `clutch/service.py` and `clutch/statedb.py` exist as standalone modules, while `clutch mcp serve` and the CLI have no client routing over `service.sock` and `child_env` leaks the global engine's `VIRTUAL_ENV` and `PYTHONPATH` into target-project child processes. Adding thin stateless MCP and CLI service clients and environment isolation completes Phase 1 so two concurrent MCP clients and CLI calls can register separate repos, query shared live state, and ping/stop the service with zero files written inside target repositories, while preserving all existing v1 file+journal tools and commands.

## Boundary contract
### Target command environment isolation (`clutch/providers.py::child_env`)
- disposition: extend
- owner: clutch/providers.py
- consumers: `clutch/providers.py`, `clutch/stages.py`, `clutch/author.py`, `clutch/merge.py`, `clutch/release.py`, `clutch/mcp.py`, `clutch/__main__.py`, `clutch/tickets.py`
- observable change: Add `ENGINE_ENV_VARS = frozenset({"VIRTUAL_ENV", "PYTHONPATH"})` and strip those keys from the dict returned by `child_env(env, config, serving=None)` alongside `secret_names(config)`.
- compatibility: All non-secret environment variables other than `VIRTUAL_ENV` and `PYTHONPATH`, plus the serving provider's auth key when `serving` is supplied, remain unchanged; existing secret-scoping tests continue to pass.
- acceptance: `child_env` omits `VIRTUAL_ENV` and `PYTHONPATH` for both non-LLM (`serving=None`) and LLM (`serving=...`) calls while retaining non-secret vars and the serving provider's key.
- tests: `tests/unit/test_mcp_cli_service_client.py`
- post-merge source of truth: `clutch/providers.py`

### Service-backed MCP tools (`clutch/mcp.py::ClutchMCPServer`)
- disposition: extend
- owner: clutch/mcp.py
- consumers: `clutch mcp serve` stdio clients (Antigravity, Claude Code, MCP App dashboard)
- observable change: Add optional `service_client=None` parameter to `ClutchMCPServer.__init__` (lazily constructing `ServiceClient(default_socket_path(self.env), db_path=default_db_path(self.env), spawn=self.spawn)` without opening DuckDB or touching `service.sock` until a service tool is invoked). Register four model+app tools in `TOOLS`: `clutch_service_control` (`action: "ping" | "shutdown"`, `ensure_started: bool = False`), `clutch_service_status` (`project: str | None = None`, `active_only: bool = False`), `clutch_project_register` (`slug: str`, `root_path: str`, `default_branch: str = "main"`, `active: bool = True`), and `clutch_project_list` (`active_only: bool = False`). Map `ServiceError` in `_error()` and catch it in `dispatch("tools/call", ...)` so service errors return structured `isError: True` tool results.
- compatibility: All existing v1 MCP tools, prompts, resources, visibility rules, and repo resolution remain unchanged.
- acceptance: All four new tools proxy through `ServiceClient` (`service.sock`) without calling `self.checkout()`, writing target repo files, or opening DuckDB directly; `ServiceError` maps to structured `isError: True` responses; the app tool catalog grows from 28 to 32; `clutch/mcp.py` stays at or above the 90% unit coverage floor.
- tests: `tests/unit/test_mcp_cli_service_client.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_mcp_surface_contract.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/integration/test_mcp_and_cli_service.py`
- post-merge source of truth: `clutch/mcp.py`

### Service and project CLI command groups (`clutch/__main__.py`)
- disposition: extend
- owner: clutch/__main__.py
- consumers: Operators, chat sessions, and scripts invoking `clutch service ...` and `clutch project ...`
- observable change: Add optional `service_client=None` parameter to `main()` and add two top-level command groups via `_parser()` and `_command()`: `service` (`ping [--start]`, `status [--project SLUG] [--active-only]`, `stop`) and `project` (`add <root_path> [--slug SLUG] [--branch BRANCH]`, `list [--active-only]`). Both groups dispatch before `load_config()`, proxy exclusively through `ServiceClient` (`service.sock`) without opening DuckDB directly or writing target repo files, print JSON output, and map `ServiceError` to exit 2 (`service stop` on `ServiceUnavailable` prints a not-running message and exits 0). Update command tables in `clutch/docs/host-running.md`, `docs/how-clutch-works.md`, and `README.md`.
- compatibility: All existing CLI groups, subcommands, exit codes, and `clutch help` behavior remain unchanged.
- acceptance: Every new group and subcommand passes `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, and `tests/integration/test_help.py`, and proxies through `ServiceClient` without requiring `config.yaml` or `tickets/`.
- tests: `tests/unit/test_mcp_cli_service_client.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_mcp_and_cli_service.py`, `tests/integration/test_help.py`
- post-merge source of truth: `clutch/__main__.py`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_mcp_and_cli_service.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries and I/O guard enforcement on other integration tests remain unchanged.
- acceptance: `tests/integration/test_mcp_and_cli_service.py` runs real Unix socket IPC and subprocess service startup without `IntegrationIOBlocked`, and `tests/integration/test_disk_io_skip_list.py` passes.
- tests: `tests/integration/test_mcp_and_cli_service.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `tests/integration/conftest.py`

## Scope in / Scope out
In:
- `clutch/providers.py`:
  - Define `ENGINE_ENV_VARS = frozenset({"VIRTUAL_ENV", "PYTHONPATH"})` and exclude keys in `ENGINE_ENV_VARS` inside `child_env(env, config, serving=None)` alongside `secret_names(config)`.
- `clutch/mcp.py`:
  - Import `ServiceClient`, `ServiceError`, `default_socket_path` from `clutch.service` and `default_db_path` from `clutch.statedb` (never import `StateDB` or open `state.duckdb`).
  - Add `service_client=None` keyword parameter to `ClutchMCPServer.__init__` and a helper method `_service_client()` returning the injected client or lazily creating `ServiceClient(default_socket_path(self.env), db_path=default_db_path(self.env), spawn=self.spawn)`.
  - Add four Pydantic models (`ConfigDict(extra="forbid")`) and register them in `TOOLS` with visibility `("model", "app")`:
    - `clutch_service_control` (`action: Literal["ping", "shutdown"]`, `ensure_started: bool = False`): calls `client.ping(ensure_started=args.ensure_started)` for `"ping"` and `client.call("shutdown", ensure_started=False)` for `"shutdown"`.
    - `clutch_service_status` (`project: str | None = None`, `active_only: bool = False`): calls `client.call("ping", ensure_started=True)`, `client.call("project.list", {"active_only": args.active_only})`, and `client.call("ticket.list", ...)` (when `args.project` is provided, finds the matching project in the returned `projects` list where `p["slug"] == args.project or p["id"] == args.project`, raising `ServiceError(f"Unknown project: {args.project}", code="UNKNOWN_PROJECT")` if absent, then passes `{"project_id": matched["id"]}` to `ticket.list`), returning `{"service": ..., "projects": [...], "tickets": [...]}`.
    - `clutch_project_register` (`slug: str`, `root_path: str`, `default_branch: str = "main"`, `active: bool = True`): calls `client.call("project.register", {"slug": args.slug, "root_path": args.root_path, "default_branch": args.default_branch, "active": args.active})`.
    - `clutch_project_list` (`active_only: bool = False`): calls `client.call("project.list", {"active_only": args.active_only})`, returning `{"projects": [...]}`.
  - Handle all four service tools in `call_tool()` BEFORE `self.checkout(args.repo)` so they require no `tickets/` directory or `config.yaml` and never touch target repositories.
  - Extend `_error(exc)` to format `ServiceError` (including its subclasses `ServiceUnavailable` and `ServiceStartupTimeout`) as `{"code": exc.code or type(exc).__name__, "message": str(exc) or type(exc).__name__, "paved_road": "check the per-user service status with clutch service ping and retry"}`, and catch `ServiceError` in `ClutchMCPServer.dispatch("tools/call", ...)`.
- `clutch/__main__.py`:
  - Import `ServiceClient`, `ServiceError`, `ServiceUnavailable`, `default_socket_path` from `clutch.service` and `default_db_path` from `clutch.statedb` (never import `StateDB` or open `state.duckdb`).
  - Add `service_client=None` keyword parameter to `main()`.
  - Add top-level `service` group (`ping [--start]`, `status [--project SLUG] [--active-only]`, `stop`) and `project` group (`add <root_path> [--slug SLUG] [--branch BRANCH]`, `list [--active-only]`) in `_parser()` using `_command()` with complete descriptions, lock/exit docs, and parseable examples.
  - Handle `args.verb in {"service", "project"}` before `load_config()` using the injected `service_client` or `ServiceClient(default_socket_path(env), db_path=default_db_path(env), spawn=spawn)`; construct the `ServiceClient` only inside that branch so other verbs (which tests call with `env={}` and `load_config` patched) never touch it:
    - `service ping [--start]`: calls `client.ping(ensure_started=args.start)` and prints JSON.
    - `service status [--project SLUG] [--active-only]`: calls `ping` (`ensure_started=True`), `project.list` (`{"active_only": args.active_only}`), and `ticket.list` (when `--project` is given, matches `p["slug"] == args.project or p["id"] == args.project` in the returned `projects` list, raising `ServiceError(f"Unknown project: {args.project}", code="UNKNOWN_PROJECT")` if absent, and passes `{"project_id": matched["id"]}` to `ticket.list`), and prints JSON `{"service": ..., "projects": [...], "tickets": [...]}`.
    - `service stop`: calls `client.call("shutdown", ensure_started=False)` and prints JSON; catches `ServiceUnavailable` (a `ServiceError` subclass) before the general `ServiceError` handler, printing `"service not running"` and returning `0`.
    - `project add <root_path> [--slug SLUG] [--branch BRANCH]`: resolves `Path(args.root_path).resolve()` (defaulting `slug` to that path's `.name` and `default_branch` to `"main"`), calls `client.call("project.register", ...)` and prints JSON.
    - `project list [--active-only]`: calls `client.call("project.list", {"active_only": args.active_only})` and prints JSON.
    - On `ServiceError`, calls `_fail(f"{args.verb} {subverb}", ...)` and returns exit `2`.
- Documentation updates:
  - `clutch/docs/host-running.md`: add rows for `service ping`, `service status`, `service stop`, `project add`, and `project list` to the verb table (keep all existing rows unchanged).
  - `docs/how-clutch-works.md`: add rows for `service ping`, `service status`, `service stop`, `project add`, and `project list` to section 2.1.
  - `README.md`: list the `service` (`ping`, `status`, `stop`) and `project` (`add`, `list`) commands in the observing/commands block.
- `tests/unit/test_mcp_tools.py`:
  - Add `"clutch_service_control"`, `"clutch_service_status"`, `"clutch_project_register"`, and `"clutch_project_list"` to the exact tool-name set in `test_schemas_and_prompts` (nothing else changes in `tests/unit/test_mcp_tools.py`).
- `tests/unit/test_mcp_app_dashboard.py`:
  - Change only line 65's `assert len(catalog) == 28` to `assert len(catalog) == 32`, keeping every dashboard visibility assertion unchanged.
- Create `tests/unit/test_mcp_cli_service_client.py` (using only `tmp_path` and an injected fake `ServiceClient`, with zero real sockets, subprocesses, or DuckDB connections):
  - `child_env` strips `VIRTUAL_ENV` and `PYTHONPATH` (for both `serving=None` and an explicit serving provider) while preserving non-secret vars and the serving provider's auth key.
  - `ClutchMCPServer` routes `clutch_service_control` (`ping`, `shutdown`), `clutch_service_status` (all projects, filtered by `--project` slug, unknown project error), `clutch_project_register`, and `clutch_project_list` through the injected `ServiceClient` without invoking `checkout()`, and maps `ServiceError` to `isError: True` structured responses with `code`, `message`, and `paved_road`.
  - `clutch.__main__.main` routes `service ping` (default and `--start`), `service status` (default, `--project`, unknown `--project`), `service stop` (running and `ServiceUnavailable`), `project add` (default slug/branch and explicit `--slug`/`--branch`), and `project list` (`--active-only`) through the injected `ServiceClient` without loading `config.yaml`, and returns exit 2 with stderr message on `ServiceError`.
- Create `tests/integration/test_mcp_and_cli_service.py` (using `tmp_path` with a short socket path such as `tmp_path / "s.sock"`, never `/tmp`):
  - Creates two empty project directories `repo_a` and `repo_b` under `tmp_path` and captures before/after `sorted(p.relative_to(repo) for p in repo.rglob("*"))` snapshots.
  - Monkeypatches `duckdb.connect` in the client process to raise `AssertionError("direct DuckDB access forbidden in MCP/CLI client")` so only the spawned `python -m clutch.service` subprocess can touch DuckDB.
  - Runs two concurrent `ClutchMCPServer` instances against the same `service.sock` (registering `repo_a` and `repo_b`, querying `clutch_service_status`, and pinging via `clutch_service_control`), then runs CLI `main(["project", "list"], ...)`, `main(["service", "status"], ...)`, `main(["service", "ping"], ...)`, and `main(["service", "stop"], ...)` against the same `env` (`XDG_RUNTIME_DIR` / `XDG_DATA_HOME` under `tmp_path`), asserting both MCP clients and CLI observe both registered projects in shared live state, `repo_a` and `repo_b` snapshots remain `[]`, and `service stop` shuts the service down cleanly.
- `tests/integration/conftest.py`:
  - Add `"test_mcp_and_cli_service.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).

Out:
- Modifying `clutch/statedb.py` or `clutch/service.py` (already delivered by `statedb-schema-and-service`).
- Modifying existing v1 MCP tools (`clutch_snapshot`, `clutch_status`, `clutch_ticket_*`, `clutch_engine_*`) or existing v1 CLI verbs (`view`, `engine`, `ticket`, `box`).
- Workspace YAML loading, project check-profile auto-detection, or `impromptu.md`/`roadmap.md` rendering (covered by `docs/roadmap.md` row 237 `workspace-impromptu-roadmap-store`).
- Fileless ticket pipeline, `hostfiles.py` retirement, or `serve` loop migration (covered by `docs/roadmap.md` rows 238–244).
- Editing `test-gate.toml`.

## Scope fence
- clutch/providers.py
- clutch/mcp.py
- clutch/__main__.py
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- README.md
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_cli_service_client.py
- tests/integration/test_mcp_and_cli_service.py
- tests/integration/conftest.py

## Acceptance criteria
1. `clutch.providers.child_env` strips `VIRTUAL_ENV` and `PYTHONPATH` (alongside configured secrets) for both `serving=None` and LLM calls with a serving provider, rather than leaking the engine's virtual environment or module path into child processes, while preserving non-secret env vars and the serving provider's auth key, checked by `./dev.py test tests/unit/test_mcp_cli_service_client.py`.
2. `clutch.mcp.ClutchMCPServer` exposes `clutch_service_control`, `clutch_service_status`, `clutch_project_register`, and `clutch_project_list` with visibility `("model", "app")` (bringing the app tool catalog to 32), proxies them through `ServiceClient` (`service.sock`) without calling `checkout()` or opening DuckDB, and returns structured `isError: True` responses (not JSON-RPC `-32603`) on `ServiceError`, checked by `./dev.py test tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_app_dashboard.py`.
3. `clutch.__main__.main` exposes `clutch service ping|status|stop` and `clutch project add|list` before `load_config()`, proxies them through `ServiceClient` (`service.sock`), prints JSON on success, returns exit 0 on `service stop` when unavailable and exit 2 on other `ServiceError` refusals, and keeps CLI help and command docs aligned with the parser, checked by `./dev.py test tests/unit/test_mcp_cli_service_client.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/integration/test_help.py`.
4. Two concurrent `ClutchMCPServer` clients and CLI `project`/`service` calls share live state over a real Unix socket under `tmp_path` by auto-starting `python -m clutch.service`, never call `duckdb.connect` in the client process (asserted by monkeypatching `duckdb.connect` to fail), write zero files inside either target project directory (`repo_a` and `repo_b` before/after snapshots are `[]`), and cleanly stop the service via `clutch service stop`, checked by `./dev.py test tests/integration/test_mcp_and_cli_service.py tests/integration/test_disk_io_skip_list.py`.

## Verification
```
./dev.py test tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py
./dev.py test tests/integration/test_mcp_and_cli_service.py tests/integration/test_help.py tests/integration/test_disk_io_skip_list.py
```

## Definition of rejected
- `clutch/mcp.py` or `clutch/__main__.py` imports `StateDB` or opens `state.duckdb` directly instead of proxying through `ServiceClient` (`service.sock`).
- `clutch/providers.py::child_env` leaves `VIRTUAL_ENV` or `PYTHONPATH` in the returned child environment.
- Any existing v1 MCP tool or CLI verb breaks, or `clutch/mcp.py` drops below the 90% unit coverage floor in `test-gate.toml`.
- `tests/unit/test_mcp_app_dashboard.py` changes anything beyond the catalog count on line 65.
- Any test in `tests/unit/test_mcp_cli_service_client.py` opens a real socket, spawns a subprocess, or reads/writes outside `tmp_path`.
- Any integration test writes temporary files or sockets under `/tmp` instead of `tmp_path`, or writes files into either registered project directory.
- Any file outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m