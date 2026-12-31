---
state: confirmed
source: human
priority: P1
kind: feature
agent_tier: high
agent_effort: high
---

## Depends on
none

## Context
- clutch/unified_serve.py::UnifiedServe
- clutch/pipeline.py::author_and_review
- clutch/pipeline.py::execute_fileless_ticket
- clutch/service.py::ServiceDispatcher
- clutch/service.py::StateService
- clutch/service.py::main
- clutch/workspace.py::WorkspaceConfig
- clutch/llm.py::LLMRequest
- clutch/llm.py::LLMResult
- clutch/providers.py::ProviderLLM
- tests/integration/test_unified_serve_e2e.py
- tests/unit/test_service_http_viewer.py::test_cli
- tests/integration/conftest.py

## On-demand
- clutch/__main__.py
- clutch/mcp.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md

## Goal / Why
Wire `UnifiedServe` (`clutch/unified_serve.py`) and `clutch/pipeline.py` into the production `clutch service`, `clutch engine serve`, and `clutch_engine_start` MCP entrypoints so registered workspace projects and DuckDB `impromptu` / `roadmap` queues are dispatched and executed end-to-end by the global daemon, without breaking legacy file-backed `clutch engine serve` checkouts or existing service/HTTP-viewer tests.

Currently `UnifiedServe` appears only at its own definition (`clutch/unified_serve.py`), and `pipeline.author_and_review` / `pipeline.execute_fileless_ticket` are called only from inside `clutch/pipeline.py` and `clutch/unified_serve.py`. Every production entrypoint still constructs `serve.Serve` (`clutch/__main__.py`), and `clutch_engine_start` (`clutch/mcp.py`) launches that same file-backed path. As a result, work queued through `clutch_impromptu_add`, `clutch_roadmap_row_upsert`, or `clutch_roadmap_fold` reaches `StateDB` and the dashboard but never runs.

## Boundary contract

### UnifiedServe production factory
- disposition: extend
- owner: clutch/unified_serve.py
- consumers: clutch/service.py, tests/unit/test_unified_serve_entrypoint_unit.py, tests/integration/test_unified_serve_entrypoint.py
- observable change: add `build_unified_serve(db, ...)` in `clutch/unified_serve.py` to construct a production `UnifiedServe` from `StateDB`, optional `workspace_dir` (`workspace.yaml` `max_runs`, `author_ahead`, `provider_routes`), `state_dir` (`worktrees/` and `EvidenceStore`), clean `Git` / `ProcessExec` (stripping `ENGINE_ENV_VARS`), and default LLM-backed stage callables (`author_fn`, `req_review_fn`, `implement_fn`, `code_review_fn`, `diagnose_fn`, `rework_fn`, `refresh_rework_fn`) with injectable `llm_factory` and per-stage callable overrides.
- compatibility: `UnifiedServe.__init__`, `step`, `run_until_idle`, and `run` signatures and behavior remain unchanged for all existing callers and tests.
- acceptance: `build_unified_serve` constructs `UnifiedServe` cleanly with no `config.yaml` at startup (deferring provider lookup until a stage runs and raising `ProviderSetupError` only when an LLM stage executes with no configured provider) and drives `author_and_review` -> `execute_fileless_ticket` end-to-end when given an `llm_factory` or stage callables.
- tests: `tests/unit/test_unified_serve_entrypoint_unit.py` and `tests/integration/test_unified_serve_entrypoint.py`.
- post-merge source of truth: clutch/unified_serve.py

### StateService unified serve lifecycle and RPC
- disposition: extend
- owner: clutch/service.py
- consumers: clutch/__main__.py, clutch/mcp.py, tests/unit/test_unified_serve_entrypoint_unit.py, tests/integration/test_unified_serve_entrypoint.py
- observable change: `StateService` accepts optional `serve_active: bool = False`, `serve_factory`, and `env`, owns a single background `UnifiedServe.run(stop_event)` task started on `start()` when `serve_active=True` or on demand via `start_serve(workspace_dir=...)`, stops and drains that task before closing `StateDB` on `stop()`, and exposes `serve.start`, `serve.stop`, and `serve.status` methods on `ServiceDispatcher`; `clutch.service:main` adds `--serve` (forwarding `serve_active=True` only when set).
- compatibility: `ping` response shape, default `serve_active=False` behavior, and `clutch.service:main(["--http", ...], run_service=...)` kwargs stay unchanged so existing service, socket, and HTTP viewer tests pass without modification.
- acceptance: `serve.start` starts the `UnifiedServe` loop idempotently and returns `{"running": True, "pid": ..., "workspace_dir": ..., "error": ...}`; `serve.stop` signals stop and drains cleanly; `StateService.stop()` awaits the serve task before closing `StateDB`.
- tests: `tests/unit/test_unified_serve_entrypoint_unit.py` and `tests/integration/test_unified_serve_entrypoint.py`.
- post-merge source of truth: clutch/service.py

### CLI service serve and engine serve routing
- disposition: extend
- owner: clutch/__main__.py
- consumers: CLI operators, clutch/docs/host-running.md, docs/how-clutch-works.md, tests/unit/test_unified_serve_entrypoint_unit.py, tests/integration/test_unified_serve_entrypoint.py
- observable change: `clutch service serve` gains `--serve` to start `StateService` with `serve_active=True`; `clutch engine serve` gains `--workspace DIR` and routes to `StateService` (`UnifiedServe`) when `--workspace DIR` is passed or when no `--config` and no repo `config.yaml` exist while `CLUTCH_WORKSPACE` is set (foreground runs `StateService(..., serve_active=True)` via `service_runner`; `--detach` calls `serve.start` over `ServiceClient` with `ensure_started=True`).
- compatibility: `clutch engine serve` (and `--detach`) in a file-backed repo checkout with `config.yaml` and no `--workspace` keeps the existing `serve.Serve` path unchanged.
- acceptance: CLI help descriptions and examples parse under `tests/unit/test_main_help.py`; workspace-routed `clutch engine serve` and `clutch service serve --serve` run without requiring a repo `config.yaml` or `tickets/` directory.
- tests: `tests/unit/test_unified_serve_entrypoint_unit.py`, `tests/integration/test_unified_serve_entrypoint.py`, and `tests/unit/test_main_help.py`.
- post-merge source of truth: clutch/__main__.py

### MCP clutch_engine_start workspace routing
- disposition: extend
- owner: clutch/mcp.py
- consumers: Antigravity / MCP clients, tests/unit/test_unified_serve_entrypoint_unit.py, tests/integration/test_unified_serve_entrypoint.py
- observable change: `EngineStart` accepts optional `workspace: str | None = None`; when `mode == "serve"` and either `workspace` is provided or both `repo` and `default_repo()` are `None`, `clutch_engine_start` calls `serve.start` via `self._service_client()` with `ensure_started=True` instead of requiring a file-backed checkout and calling `serve.start_detached`.
- compatibility: `clutch_engine_start(repo=..., mode="drain"|"serve")` without `workspace` on a file-backed checkout continues to call `serve.start_detached` unchanged.
- acceptance: calling `clutch_engine_start(mode="serve", workspace=...)` or `clutch_engine_start(mode="serve")` with no repo checkout routes to `serve.start` on `StateService` and returns the running unified serve payload including `pid` and `running: True`.
- tests: `tests/unit/test_unified_serve_entrypoint_unit.py` and `tests/integration/test_unified_serve_entrypoint.py`.
- post-merge source of truth: clutch/mcp.py

## Scope in / Scope out
### Scope in
- `clutch/unified_serve.py`:
  - Add `build_unified_serve(...)` that loads `WorkspaceConfig` from `workspace_dir / "workspace.yaml"` when present (defaulting to `WorkspaceConfig()`), creates clean `Git` / `ProcessExec` (stripping `ENGINE_ENV_VARS`), `EvidenceStore`, and `worktrees_root = state_dir / "worktrees"`, and wires default LLM-backed stage callables (`author_fn`, `req_review_fn`, `implement_fn`, `code_review_fn`, `diagnose_fn`, `rework_fn`, `refresh_rework_fn`) using `clutch.specs` (`load_spec` / `render`) and `LLMRequest` / `ProviderLLM` (with injectable `llm_factory` and per-stage callable overrides, plus lazy config resolution so constructing `UnifiedServe` without a `config.yaml` succeeds and raises `ProviderSetupError` only when an LLM stage actually runs without configured providers).
  - When a `workspace_dir` is configured and a ticket settles to `merged`, refresh `<workspace>/impromptu.md` and `<workspace>/roadmap.md` views via `clutch.workspace.write_view` so rendered queue views stay synchronized with `StateDB`.
- `clutch/service.py`:
  - Extend `StateService` with optional `serve_active: bool = False`, `serve_factory=None`, and `env=None`, managing a single background `UnifiedServe.run(stop_event)` task (`start_serve`, `stop_serve`, `serve_status`).
  - Start the unified serve loop in `StateService.start()` when `serve_active=True`, and stop/await it in `StateService.stop()` before closing `self.db`.
  - Add `serve.start`, `serve.stop`, and `serve.status` RPC methods to `ServiceDispatcher` while keeping the `ping` response payload unchanged.
  - Add `--serve` to `clutch.service:main` (passing `serve_active=True` into `run_service` only when `--serve` is set so `tests/unit/test_service_http_viewer.py::test_cli` remains exact).
- `clutch/__main__.py`:
  - Add `--serve` to `clutch service serve`, passing `serve_active=args.serve` (and `env=env`) to `StateService`, and update `service serve` help text and examples.
  - Add `--workspace DIR` to `clutch engine serve`, updating `engine serve` help text and examples. When `--workspace` is set, or when `args.config is None`, `(repo / "config.yaml")` does not exist, and `default_workspace_dir(env)` is set, route `engine serve` to `UnifiedServe` via `StateService` (`serve.start` over `ServiceClient` with `ensure_started=True` when `--detach` is set; foreground `StateService(..., serve_active=True)` via `service_runner` otherwise). Keep legacy `serve.Serve` unchanged for file-backed repo checkouts.
- `clutch/mcp.py`:
  - Add `workspace: str | None = None` to `EngineStart`.
  - Route `clutch_engine_start` with `mode == "serve"` to `self._service_client().call("serve.start", ..., ensure_started=True)` when `args.workspace is not None` or (`args.repo is None` and `self.default_repo() is None`). Keep `serve.start_detached` for file-backed repo checkouts.
- `docs/how-clutch-works.md` and `clutch/docs/host-running.md`:
  - Update the `service serve` and `engine serve` verb table rows to document `--serve` and `--workspace DIR` workspace-routed `UnifiedServe` behavior.
- `tests/integration/conftest.py`:
  - Add `"test_unified_serve_entrypoint.py"` to `REAL_IO_TESTS`.
- `tests/unit/test_unified_serve_entrypoint_unit.py`:
  - Unit tests (no repo file reads, no subprocesses, no network) covering all new lines in `clutch/__main__.py`, `clutch/service.py`, `clutch/mcp.py`, and `clutch/unified_serve.py`.
- `tests/integration/test_unified_serve_entrypoint.py`:
  - Real-I/O integration tests exercising `StateService` + `UnifiedServe` + `ClutchMCPServer` (`clutch_project_register`, `clutch_impromptu_add`, `clutch_roadmap_row_upsert`, `clutch_engine_start`) and CLI (`clutch service serve --serve`, `clutch engine serve --workspace`) against real git repos and DuckDB in `tmp_path`.

### Scope out
- Retiring legacy `clutch/serve.py` (`serve.Serve`) or removing `tickets/` from this repo.
- Changing `clutch/pipeline.py` stage semantics, `StateDB` schema, or dashboard UI (`clutch/ui/`).
- Editing any hot test file (`tests/integration/test_cli.py`, `tests/integration/test_stages.py`, `tests/integration/test_drain.py`, `tests/integration/test_watch.py`, `tests/integration/test_daemon_composition.py`, `tests/integration/test_mergequeue.py`, `tests/integration/serve_rig.py`).

## Scope fence
- clutch/unified_serve.py
- clutch/service.py
- clutch/__main__.py
- clutch/mcp.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/integration/conftest.py
- tests/unit/test_unified_serve_entrypoint_unit.py
- tests/integration/test_unified_serve_entrypoint.py

## Acceptance criteria
1. `build_unified_serve` constructs a `UnifiedServe` from `StateDB` + optional `workspace_dir` without requiring a repo `config.yaml` at startup, applies `workspace.yaml` `max_runs` and `author_ahead` (not hardcoded defaults when overridden in `workspace.yaml`), and drives `author_and_review` -> `execute_fileless_ticket` with scripted fake `LLM` responses through its default stage callables (failing with `ProviderSetupError`, not `KeyError` or silent no-op, if an LLM stage runs with no configured provider), checked by `./dev.py test tests/unit/test_unified_serve_entrypoint_unit.py`.
2. `StateService` starts `UnifiedServe` when `serve_active=True` or on `serve.start` RPC (idempotently returning `running: True` rather than spawning a second concurrent loop), stops it cleanly on `serve.stop` and drains/awaits the serve task before closing `StateDB` on `StateService.stop()` (not leaving a dangling task or closing DuckDB underneath it), while preserving the `ping` payload and `clutch.service:main(["--http", ...], run_service=...)` kwargs, checked by `./dev.py test tests/unit/test_unified_serve_entrypoint_unit.py tests/unit/test_service.py tests/unit/test_service_http_viewer.py`.
3. `clutch service serve --serve --workspace DIR` passes `serve_active=True` to `StateService`, and `clutch engine serve --workspace DIR` (both foreground and `--detach`, as well as `clutch engine serve` with `CLUTCH_WORKSPACE` and no repo `config.yaml`) routes to `StateService` / `UnifiedServe` rather than failing with `ConfigError` or launching legacy `serve.Serve`, while `clutch engine serve` inside a checkout with `config.yaml` and no `--workspace` still uses `serve.Serve`, checked by `./dev.py test tests/unit/test_unified_serve_entrypoint_unit.py tests/unit/test_main_help.py`.
4. `clutch_engine_start(mode="serve", workspace=...)` and `clutch_engine_start(mode="serve")` with no repo checkout call `serve.start` on `StateService` (returning `running: True` and `pid`, not refusing with missing repo/config), while `clutch_engine_start(repo=..., mode="serve")` without `workspace` on a file-backed checkout continues to call `serve.start_detached`, checked by `./dev.py test tests/unit/test_unified_serve_entrypoint_unit.py tests/unit/test_mcp_tools.py`.
5. End-to-end over a real Unix socket, `StateDB`, and git repo in `tmp_path`, registering a project and queueing an `impromptu` row and a `roadmap` row via `ClutchMCPServer` (`clutch_project_register`, `clutch_impromptu_add`, `clutch_roadmap_row_upsert`) and starting the daemon via `clutch_engine_start(mode="serve", workspace=...)` causes `UnifiedServe` to author, execute, and squash-merge both tickets onto `main` (`impromptu` ahead of `roadmap`), mark both rows `merged` in `StateDB`, update `<workspace>/impromptu.md` and `<workspace>/roadmap.md`, leave zero `tickets/` files in the target repo, and stop cleanly on `serve.stop` / `service stop`, checked by `./dev.py test tests/integration/test_unified_serve_entrypoint.py`.
6. Existing service, MCP, and unified serve integration tests remain green (`./dev.py test tests/integration/test_unified_serve_e2e.py tests/integration/test_mcp_and_cli_service.py tests/integration/test_service_http_viewer.py`), and `docs/how-clutch-works.md` and `clutch/docs/host-running.md` document the updated `service serve` and `engine serve` flags.

## Verification
```
./dev.py test tests/unit/test_unified_serve_entrypoint_unit.py tests/unit/test_service.py tests/unit/test_service_http_viewer.py tests/unit/test_main_help.py tests/unit/test_mcp_tools.py tests/integration/test_unified_serve_entrypoint.py tests/integration/test_unified_serve_e2e.py tests/integration/test_mcp_and_cli_service.py tests/integration/test_service_http_viewer.py
```

## Definition of rejected
- Any existing `serve.Serve`, `StateService`, HTTP viewer, or MCP tool test regresses.
- `StateService.stop()` closes `StateDB` before awaiting/draining the `UnifiedServe` task or leaks duplicate `UnifiedServe` tasks on repeated `serve.start`.
- `clutch engine serve` in a file-backed checkout with `config.yaml` and no `--workspace` stops using `serve.Serve`.
- `tests/unit/test_unified_serve_entrypoint_unit.py` touches repo files, spawns processes, or opens network sockets, or fails to execute the new lines in `clutch/__main__.py`.

## Time budget
- expected: 30m
- stuck: 60m
