---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- dashboard-workspace-impromptu-views

## Context
- docs/remote-view-plan.md#Status
- docs/remote-view-plan.md#Architecture
- docs/remote-view-plan.md#Phase 1: read-only service
- docs/workspace-mcp-plan.md#7.2
- clutch/service.py::ServiceDispatcher
- clutch/service.py::StateService
- clutch/service.py::main
- clutch/statedb.py::StateDB.list_projects
- clutch/statedb.py::StateDB.get_project
- clutch/statedb.py::StateDB.list_impromptu_rows
- clutch/statedb.py::StateDB.list_roadmap_rows
- clutch/statedb.py::StateDB.list_tickets
- clutch/statedb.py::StateDB.get_ticket
- clutch/statedb.py::StateDB.get_ticket_revision
- clutch/statedb.py::StateDB.list_attempts
- clutch/statedb.py::StateDB.list_stage_handoffs
- clutch/observe.py::workspace_snapshot
- clutch/observe.py::workspace_only_snapshot
- clutch/__main__.py::_service_command
- clutch/__main__.py::_parser
- clutch/__main__.py::main
- clutch/ui/app.js
- clutch/ui/dashboard.css
- dev.py::build_ui_bundle
- clutch/docs/host-running.md
- docs/how-clutch-works.md#2.
- test-gate.toml
- tests/integration/conftest.py::REAL_IO_TESTS
- tests/unit/test_service.py
- tests/unit/test_main_help.py
- tests/integration/test_dashboard_workspace_views.py
- tests/mcp_app_dashboard_workspace.js

## Goal / Why
Deliver `docs/roadmap.md` row 251 (`service-tailscale-http-viewer`, carrying forward `docs/remote-view-plan.md` under `docs/workspace-mcp-plan.md` §7.2–7.3): add an opt-in loopback HTTP viewer to the per-user `StateService` (`clutch service serve --http 127.0.0.1:<port>` and `python -m clutch.service --http 127.0.0.1:<port>`) serving `clutch/ui/dashboard.html`, a PWA web manifest, and a read-only multi-project JSON API suitable for desktop and Android tablet browsers behind Tailscale Serve.

Today `clutch/ui/dashboard.html` can only be opened inside an Antigravity MCP App host over stdio, and `StateService` listens only on a Unix domain socket. Attaching a read-only loopback HTTP listener directly to `StateService` lets the owner inspect all registered projects, Impromptu and Roadmap queues, tickets, and DB-backed run/check/review artifacts from a desktop or Android browser over Tailscale Serve without running VS Code, without a second state store, and without exposing local filesystem paths or write controls.

## Boundary contract
### Remote workspace snapshot projection (`clutch/observe.py`)
- disposition: extend
- owner: clutch/observe.py
- consumers: `clutch/httpviewer.py`, `tests/unit/test_service_http_viewer.py`
- observable change: Add pure function `remote_workspace_snapshot(workspace: dict, *, now: datetime | None = None, help_data: tuple[dict, list] | None = None) -> dict` wrapping `workspace_only_snapshot` into an allowlisted browser-safe remote projection. It sets `readOnly: True`, strips machine-local filesystem paths (`root_path` and `check_profile` from `workspace["projects"]`, `rootPath` from `workspace["projectChoices"]`, and local `path` keys from `help[*]["link"]` while preserving web `url`/`label` links), keeps `root` and `configPath` as `None`, and never emits `stateDir`, `db_path`, `socket_path`, `commands`, `providerInstalls`, or `worktree_path`.
- compatibility: Existing `observe.snapshot`, `workspace_snapshot`, `fetch_workspace_snapshot`, and `workspace_only_snapshot` signatures and outputs are unchanged.
- acceptance: `remote_workspace_snapshot` returns `readOnly is True`, preserves project choices, `queueOrder == ["impromptu", "roadmap"]`, queue rows, and ticket artifacts, and contains zero machine-local `root_path`, `rootPath`, `configPath`, `stateDir`, or local `help[*].link.path` values.
- tests: `tests/unit/test_service_http_viewer.py`
- post-merge source of truth: `clutch/observe.py`

### Loopback HTTP viewer server and read-only JSON API (`clutch/httpviewer.py`)
- disposition: create
- owner: clutch/httpviewer.py
- consumers: `clutch/service.py::StateService`, desktop and Android browsers (directly on loopback or via Tailscale Serve), `tests/unit/test_service_http_viewer.py`, `tests/integration/test_service_http_viewer.py`
- closest existing: `clutch/service.py` (newline-delimited JSON-RPC over a Unix domain socket for local CLI/MCP clients) and `clutch/mcp.py` (stdio JSON-RPC MCP server); neither parses HTTP/1.1 requests, validates loopback bind addresses, enforces `Host`/`Origin`/method/CSP/no-store headers, coalesces HTTP snapshot refreshes, or serves `dashboard.html` and `/manifest.webmanifest` to browsers.
- earning reason: Independently accessed network boundary for desktop and Android browser clients (`docs/remote-view-plan.md` Architecture table and `docs/roadmap.md` row 251), keeping HTTP protocol validation, response framing, and security headers isolated from DuckDB storage and Unix-socket RPC dispatch.
- observable change: Create `clutch/httpviewer.py` exposing `parse_loopback_http(addr: str) -> tuple[str, int]` (accepting only `127.0.0.1`, `localhost`, or `[::1]` with port `0..65535`; raising `ValueError` for non-loopback hosts, schemes, paths, or invalid ports), `is_allowed_host(host: str | None) -> bool` (accepting only loopback hosts and valid `*.ts.net` Tailscale MagicDNS hostnames), `is_same_origin(origin: str | None, host: str | None) -> bool`, `build_workspace_from_db(db, *, project=None) -> dict`, `build_ticket_artifacts_from_db(db, ticket_id: str) -> dict | None`, and `HttpViewerServer(db, *, host, port, clock=..., server_factory=asyncio.start_server, ui_html_path=None, read_html=None, help_data=None, max_header_bytes=16384, max_response_bytes=4*1024*1024)`. Implements read-only (`GET`/`HEAD`) routes `/`, `/index.html`, `/manifest.webmanifest`, `/api/health`, `/api/snapshot[?project=<slug>]`, and `/api/tickets/<ticket_id>/artifacts`; coalesces concurrent `/api/snapshot` builds per project key in memory; injects `<meta name="viewport" ...>` and `<link rel="manifest" href="/manifest.webmanifest">` into served HTML; sets `Cache-Control: no-store` on `/api/*`, `X-Content-Type-Options: nosniff`, and restrictive `Content-Security-Policy` on HTML; rejects non-`GET`/`HEAD` with `405` (`Allow: GET, HEAD`), invalid `Host` or cross-origin `/api/*` `Origin` with `403`, unknown `project` with `400`, unknown ticket with `404`, oversized responses with `413`, missing HTML bundle with `503`, and all unknown or traversal paths with `404`.
- compatibility: Purely additive new module; disabled unless `--http` / `http_addr` is supplied.
- acceptance: All address, Host, Origin, method, route, coalescing, header, error-code, and artifact-confinement invariants pass in `tests/unit/test_service_http_viewer.py` (exercising every branch under `clutch.testguard` via injected seams) and over a real loopback socket in `tests/integration/test_service_http_viewer.py`.
- tests: `tests/unit/test_service_http_viewer.py`, `tests/integration/test_service_http_viewer.py`
- post-merge source of truth: `clutch/httpviewer.py`

### Per-user service HTTP viewer lifecycle (`clutch/service.py`)
- disposition: extend
- owner: clutch/service.py
- consumers: `clutch/__main__.py`, `python -m clutch.service`, `ServiceClient` callers of `ping`/`service status`
- observable change: Extend `StateService.__init__` with optional `http_addr: str | None = None`, `http_server_factory=asyncio.start_server`, `ui_html_path=None`, and `help_data=None`. Validate `http_addr` via `parse_loopback_http` eagerly; start `HttpViewerServer` during `StateService.start()` (unwinding lock, DB, and Unix socket if HTTP bind fails), stop it cleanly during `StateService.stop()`, and expose `http_url` (`"http://<host>:<port>"` or `None`) in `ServiceDispatcher.info` (returned by `ping`). Extend `clutch/service.py::main` with optional `--http HOST:PORT` while preserving `run_service(args.db, args.socket)` when `--http` is omitted.
- compatibility: Default `http_addr=None` preserves existing Unix-socket-only behavior; `tests/unit/test_service.py` and `tests/integration/test_service_socket.py` pass unchanged.
- acceptance: `StateService` starts and stops `HttpViewerServer` alongside the Unix socket, releases `ServiceLock` and removes the socket when HTTP bind fails, exposes `http_url` in `ping`, and refuses non-loopback `--http` addresses.
- tests: `tests/unit/test_service_http_viewer.py`, `tests/unit/test_service.py`, `tests/integration/test_service_http_viewer.py`
- post-merge source of truth: `clutch/service.py`

### CLI `service serve` command (`clutch/__main__.py`)
- disposition: extend
- owner: clutch/__main__.py
- consumers: Operators running `clutch service serve [--http HOST:PORT] [--workspace DIR]`, `tests/unit/test_main_help.py`
- observable change: Add `serve` subcommand to the `service` command group via `_command` with `--http HOST:PORT` and `--workspace DIR`, plus injectable `service_runner` hook on `main(...)` (defaulting to running `StateService(...).run()`). Update the `service` group description to list `ping, serve, status, stop`. Return exit code `2` with a clear stderr message on invalid `--http` address, `ServiceError`, or bind `OSError`, and exit `0` on clean shutdown or `KeyboardInterrupt`.
- compatibility: Existing `service ping`, `service status`, `service stop`, and all other command groups remain unchanged (`tests/unit/test_main_help.py`, `tests/unit/test_service.py`, and `tests/unit/test_mcp_cli_service_client.py` run unchanged as regression checks). Disjoint from `training-gdrive-backup` (`backup` group) and `index-parquet-vss-sidecar` (`index` group) in `clutch/__main__.py`, so either merge order is clean.
- acceptance: `clutch help service serve`, `clutch service serve --help`, and `tests/unit/test_main_help.py` pass; non-loopback `--http 0.0.0.0:8787` exits `2` with stderr diagnostics without binding a socket.
- tests: `tests/unit/test_service_http_viewer.py`
- post-merge source of truth: `clutch/__main__.py`

### Remote read-only browser adapter and responsive dashboard UI (`clutch/ui/app.js`, `clutch/ui/dashboard.css`)
- disposition: extend
- owner: clutch/ui/app.js, clutch/ui/dashboard.css (gitignored bundle `clutch/ui/dashboard.html` is generated on demand via `dev.build_ui_bundle` / `./dev.py ui-bundle` and never committed)
- consumers: Standalone desktop/Android browsers over HTTP/Tailscale Serve, Antigravity MCP App host (`ui://clutch/dashboard.html`), `tests/http_viewer_dashboard.js`, `tests/mcp_app_dashboard*.js`
- observable change: Export `createHttpAppAdapter(fetchFn = globalThis.fetch)` in `clutch/ui/app.js` and auto-select it in `createDashboardApp` when `options.app` is omitted and running standalone over `http:`/`https:` (`Boolean(options.http) || (typeof window !== "undefined" && typeof window.location !== "undefined" && (window.location.protocol === "http:" || window.location.protocol === "https:") && window.self === window.top)`). In read-only mode (`app.readOnly || snap?.readOnly`), render a read-only toolbar (`Remote viewer (read-only)`, last-updated timestamp, manual Refresh), hide write/control/config/repo-switcher actions, retain the last successful snapshot and `focus` selection with a `Stale` notice on fetch failure, and recover automatically on reconnection while preserving `focus` if still present. Add responsive tablet/mobile CSS rules (`@media (max-width: 768px)`) in `clutch/ui/dashboard.css`.
- compatibility: When an MCP App `options.app` is supplied (as in all existing `tests/mcp_app_dashboard*.js` harnesses, even when fake `window` omits `location` and `self`) or inside an MCP iframe with snapshots lacking `readOnly: true`, existing MCP App behavior remains unchanged. Zero sorting, filtering, or domain policy in JavaScript.
- acceptance: The bundle built via `dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")` runs standalone with `createHttpAppAdapter`, fetches `/api/snapshot` (and `?project=<slug>` on project switch), hides all mutation controls, displays `Stale` while retaining last snapshot and selection on network error, clears `Stale` on recovery, and passes both `tests/http_viewer_dashboard.js` and existing MCP App dashboard tests; `clutch/ui/dashboard.html` remains untracked/gitignored and is never staged or committed.
- tests: `tests/http_viewer_dashboard.js`, `tests/integration/test_service_http_viewer.py`, `tests/integration/test_dashboard_workspace_views.py`, `tests/integration/test_mcp_app_dashboard.py`
- post-merge source of truth: `clutch/ui/app.js`, `clutch/ui/dashboard.css`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_service_http_viewer.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries remain unchanged.
- acceptance: `tests/integration/test_service_http_viewer.py` binds a real loopback `127.0.0.1:0` listener, runs `StateService`, and drives `node tests/http_viewer_dashboard.js` without `IntegrationIOBlocked`; `tests/integration/test_disk_io_skip_list.py` passes.
- tests: `tests/integration/test_service_http_viewer.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `tests/integration/conftest.py`

## Scope in / Scope out
In:
- `clutch/observe.py`:
  - Add pure `remote_workspace_snapshot(workspace: dict, *, now: datetime | None = None, help_data: tuple[dict, list] | None = None) -> dict` returning a sanitized copy of `workspace_only_snapshot(workspace, now=now, help_data=help_data)` with `readOnly: True`, `projects` allowlisted to `("id", "slug", "default_branch", "active")`, `projectChoices` allowlisted to `("value", "label", "active")` (omitting `active` if absent on the "All projects" entry), `help` links stripped of any local `path` key (retaining only web `url` and `label`, or omitting `link` if no `url` exists), and zero machine-local paths (`root_path`, `rootPath`, `configPath`, `stateDir`, `worktree_path`). Never name `dev.py` in `clutch/observe.py`.
- Create `clutch/httpviewer.py`:
  - Pure-Python `asyncio` HTTP/1.1 read-only server (no third-party web framework, no `shell=True`, no `dev.py` mentions).
  - `parse_loopback_http(addr: str) -> tuple[str, int]`: parses `HOST:PORT` (including `[::1]:PORT`); allows only `127.0.0.1`, `localhost`, and `::1` with integer port `0..65535`; rejects all other hosts, missing/out-of-range ports, schemes, or paths with `ValueError`.
  - `is_allowed_host(host: str | None) -> bool`: allows `127.0.0.1`, `localhost`, `[::1]` (with optional `:port`) and valid `*.ts.net` Tailscale MagicDNS hostnames (with optional `:port`); rejects missing, malformed, or arbitrary external `Host` headers.
  - `is_same_origin(origin: str | None, host: str | None) -> bool`: permits omitted `Origin`, or `http`/`https` `Origin` whose `netloc` matches `Host` case-insensitively; rejects cross-origin `Origin`.
  - `build_workspace_from_db(db, *, project: str | None = None) -> dict` and `build_ticket_artifacts_from_db(db, ticket_id: str) -> dict | None`: read-only queries against `StateDB` using `db.list_projects()`, `db.list_impromptu_rows()`, `db.list_roadmap_rows()`, `db.list_tickets()`, `db.get_ticket(ticket_id=ticket_id)`, `db.get_project(project_id=ticket["project_id"])`, `db.get_ticket_revision(ticket_id=tid, rev=t["current_rev"])`, `db.list_attempts(ticket_id=tid)`, and `db.list_stage_handoffs(ticket_id=tid)`, reusing `observe.workspace_snapshot`; validates `ticket_id` (rejecting empty, `/`, `..`, `\x00`, or whitespace) and never accepts or opens arbitrary filesystem paths.
  - `HttpViewerServer`: injectable `server_factory=asyncio.start_server`, `read_html` (default reading `ui_html_path or DEFAULT_DASHBOARD_HTML`), `help_data`, `clock`, `max_header_bytes=16384`, `max_response_bytes=4*1024*1024`.
  - Routes: `GET`/`HEAD` for `/`, `/index.html`, `/manifest.webmanifest`, `/api/health`, `/api/snapshot[?project=<slug>]`, `/api/tickets/<ticket_id>/artifacts`.
  - In-memory per-project `asyncio.Task` coalescing for `/api/snapshot` so concurrent requests share one build.
  - Security headers: `X-Content-Type-Options: nosniff` on all responses; `Cache-Control: no-store` on all `/api/*` and error responses; `Content-Security-Policy` on HTML; `Allow: GET, HEAD` on `405`; no `Access-Control-Allow-Origin` header.
  - HTML serving injects `<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="manifest" href="/manifest.webmanifest">` right after `<head>` when not already present, and returns `503` when the bundle is missing or empty.
- `clutch/service.py`:
  - Extend `StateService` with optional `http_addr=None`, `http_server_factory=asyncio.start_server`, `ui_html_path=None`, `help_data=None`. Validate `http_addr` in `__init__`; start `HttpViewerServer` in `start()` and stop it in `stop()`; pass `http_url=self.http_viewer.url if self.http_viewer else None` into `ServiceDispatcher.info`.
  - Extend `ServiceDispatcher.__init__` with optional `http_url=None`, storing `"http_url": http_url` in `self.info`.
  - Extend `clutch/service.py::main` with `--http HOST:PORT`, preserving `run_service(args.db, args.socket)` when `args.http is None` so `tests/unit/test_service.py` stays green unchanged. Never name `dev.py` in `clutch/service.py`.
- `clutch/__main__.py`:
  - Add `serve` subcommand to the `service` group via `_command` with `--http HOST:PORT` and `--workspace DIR`, and update `service` group description to list `ping, serve, status, stop`.
  - Dispatch `service serve` via optional `service_runner` parameter on `main(...)` (defaulting to `StateService(default_db_path(env), default_socket_path(env), workspace_dir=args.workspace or default_workspace_dir(env), http_addr=args.http).run()`), catching `(ValueError, ServiceError, OSError)` -> `_fail("service serve", str(exc))` (exit 2) and `KeyboardInterrupt` -> exit 0.
  - Merge-order note: only touch the `service` group and its dispatch branch; leave `backup` (`training-gdrive-backup`) and `index` (`index-parquet-vss-sidecar`) untouched so either merge order is clean.
- `clutch/ui/app.js`, `clutch/ui/dashboard.css`:
  - Export `createHttpAppAdapter(fetchFn = globalThis.fetch)` in `clutch/ui/app.js` and auto-select it for standalone HTTP/HTTPS browser loads (`Boolean(options.http) || (typeof window !== "undefined" && typeof window.location !== "undefined" && (window.location.protocol === "http:" || window.location.protocol === "https:") && window.self === window.top)` when `options.app` is omitted, so fake DOMs lacking `window.location`/`window.self` never throw).
  - Add read-only UI mode (`app.readOnly || snap?.readOnly`): hide all mutation controls, config controls, repo switcher, and agent prompt bar; show read-only header + last refresh time + manual Refresh; keep last successful `snap` and `focus` on fetch error with a `Stale` notice and recover cleanly on reconnection.
  - Add responsive tablet/mobile CSS rules in `clutch/ui/dashboard.css` (`@media (max-width: 768px)`).
  - Do NOT stage or commit `clutch/ui/dashboard.html` (it is a gitignored generated build artifact listed in `.gitignore`). If a retry branch already staged `clutch/ui/dashboard.html`, run `git rm --cached clutch/ui/dashboard.html` so it is absent from the commit diff.
- Documentation updates (disjoint edits so either merge order with `training-gdrive-backup`, `index-parquet-vss-sidecar`, `box-decline-reason-codes`, and `isolated-readonly-call` is clean; zero `dev.py` mentions in `clutch/docs/host-running.md`):
  - `clutch/docs/host-running.md`: add `service serve` row to the verb table next to `service ping`/`status`/`stop` and add a concise Tailscale Serve remote-viewer note naming `clutch service serve --http 127.0.0.1:8787`, `tailscale serve https / http://127.0.0.1:8787` (explicitly noting not to enable Funnel), and noting that `engine stop` does not stop the viewer and viewer shutdown does not stop the engine.
  - `docs/how-clutch-works.md`: add `service serve` row to the Section 2 verb table next to `service ping`/`status`/`stop`.
  - `README.md`: add `uv run clutch service serve --http 127.0.0.1:8787` line next to the existing `service ping`/`status`/`stop` lines.
- Tests:
  - Create `tests/unit/test_service_http_viewer.py` (pure unit tests under `clutch.testguard`, using only `tmp_path` and injected fakes/seams, exercising every new branch in `clutch/httpviewer.py`, `clutch/service.py`, `clutch/observe.py`, and `clutch/__main__.py`).
  - Create `tests/integration/test_service_http_viewer.py` (building the dashboard bundle into `tmp_path / "dashboard.html"` via `dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")` and passing `ui_html_path=bundle` to `StateService`, matching `tests/integration/test_dashboard_workspace_views.py` and `tests/integration/test_mcp_app_dashboard.py`) and add `"test_service_http_viewer.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
  - Create `tests/http_viewer_dashboard.js` driven by `tests/integration/test_service_http_viewer.py` against the temporary bundle built in `tmp_path` (including a check that passing `options.app` with a fake `window` lacking `location`/`self` keeps MCP mode without throwing).

Out:
- Staging or committing the gitignored generated bundle `clutch/ui/dashboard.html`.
- Remote write controls (confirm/reject/engine start/stop/kill over HTTP), per-user application login/accounts, Tailscale Funnel or public internet exposure, service worker caching of API responses, native Android app, and streaming/SSE updates.
- `clutch/help.py`: CLI command help lives solely with the parser in `clutch/__main__.py` (`clutch/help.py` owns only VS Code extension surfaces and snapshot vocabularies; `service ping`, `service status`, and `service stop` have no entries in `clutch/help.py`, so `service serve` needs no `clutch/help.py` entry).
- Any edits to `clutch/box.py`, `clutch/triage.py`, `clutch/index.py`, `clutch/backup.py`, `clutch/driver.py`, `clutch/docs_agent/`, `dev.py`, `clutch/help.py`, `clutch/mcp.py`, or any hot test file (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/httpviewer.py
- clutch/service.py
- clutch/observe.py
- clutch/__main__.py
- clutch/ui/app.js
- clutch/ui/dashboard.css
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- README.md
- tests/integration/conftest.py
- tests/unit/test_service_http_viewer.py
- tests/integration/test_service_http_viewer.py
- tests/http_viewer_dashboard.js

## Acceptance criteria
1. `parse_loopback_http` accepts `127.0.0.1:8787`, `localhost:0`, and `[::1]:8787`, and refuses non-loopback hosts (`0.0.0.0:8787`, `192.168.1.5:8787`, `example.com:8787`), schemes (`http://127.0.0.1:8787`), missing ports, and out-of-range ports (`127.0.0.1:70000`) with `ValueError` (never silently binding a non-loopback address), checked by `./dev.py test tests/unit/test_service_http_viewer.py`.
2. `remote_workspace_snapshot` returns `readOnly is True`, preserves `projectChoices`, `queueOrder == ["impromptu", "roadmap"]`, queue rows, and ticket artifacts, and strips every machine-local path (`root_path`, `rootPath`, `check_profile`, `stateDir`, `configPath`, and local `help[*].link.path` while keeping web `url` links) so no local filesystem path appears in the serialized JSON, checked by `./dev.py test tests/unit/test_service_http_viewer.py`.
3. `HttpViewerServer` enforces read-only HTTP semantics and security headers: `GET`/`HEAD` on `/`, `/manifest.webmanifest`, `/api/health`, `/api/snapshot`, and `/api/tickets/<ticket_id>/artifacts` succeed with `X-Content-Type-Options: nosniff` and `Cache-Control: no-store` on `/api/*` (and no `Access-Control-Allow-Origin` header); `POST`/`PUT`/`DELETE` return `405` with `Allow: GET, HEAD`; disallowed `Host` (`evil.example.com`) and cross-origin `/api/*` `Origin` return `403` while loopback and `machine.tailnet.ts.net` `Host` headers are accepted; unknown `project` returns `400`, unknown ticket and traversal paths (`/../config.yaml`, `/api/tickets/..%2Fsecret/artifacts`) return `404`, missing HTML bundle returns `503`, oversized payload returns `413`, and concurrent `/api/snapshot` requests for the same project coalesce into a single DB snapshot build rather than duplicate builds, checked by `./dev.py test tests/unit/test_service_http_viewer.py`.
4. `StateService` with `http_addr` starts `HttpViewerServer` alongside the Unix socket, exposes `http_url` in `ServiceDispatcher.info` (`ping`), stops the HTTP server cleanly on `stop()`, and releases `ServiceLock` and removes the socket when HTTP bind raises `OSError` (never leaving a stale lock or socket); `clutch service serve --http 0.0.0.0:8787` exits `2` with stderr diagnostics without binding a socket, and `clutch help service serve` / `tests/unit/test_main_help.py` / `tests/unit/test_service.py` / `tests/unit/test_mcp_cli_service_client.py` pass, checked by `./dev.py test tests/unit/test_service_http_viewer.py tests/unit/test_service.py tests/unit/test_main_help.py tests/unit/test_mcp_cli_service_client.py`.
5. Over a real `127.0.0.1:0` loopback socket, `StateService(http_addr="127.0.0.1:0", ui_html_path=bundle)` (where `bundle` is built into `tmp_path / "dashboard.html"` via `dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")`) serves the bundled dashboard HTML (with viewport meta and manifest link), `/manifest.webmanifest`, `/api/health`, `/api/snapshot` (all projects and `?project=proj-b`), and `/api/tickets/<id>/artifacts` with zero `root_path` leakage, rejects `POST /api/snapshot` (`405`) and `Host: evil.example` (`403`), and passes `node tests/http_viewer_dashboard.js` proving standalone `createHttpAppAdapter` loads multi-project Impromptu-before-Roadmap queues, switches projects via `/api/snapshot?project=...`, renders DB-backed artifacts in Details, hides all write controls, retains last snapshot + selection with a `Stale` notice when `/api/snapshot` fails, and clears `Stale` on recovery while preserving selection, checked by `./dev.py test tests/integration/test_service_http_viewer.py`.
6. Existing MCP App dashboard, help, real-I/O allowlist, and engine-text verb checks remain green (`clutch/` contains zero `dev.py` mentions and `clutch/docs/host-running.md`, `docs/how-clutch-works.md`, and `README.md` document `service serve`), checked by `./dev.py test tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py tests/integration/test_disk_io_skip_list.py tests/integration/test_dashboard_workspace_views.py tests/integration/test_mcp_app_dashboard.py`.

## Verification
```
./dev.py test tests/unit/test_service_http_viewer.py tests/unit/test_service.py tests/unit/test_main_help.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_help.py
./dev.py test tests/integration/test_service_http_viewer.py tests/integration/test_dashboard_workspace_views.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py tests/integration/test_disk_io_skip_list.py
```

## Definition of rejected
- Binding any non-loopback address (`0.0.0.0`, `::`, or LAN IP) or accepting mutating HTTP methods (`POST`/`PUT`/`PATCH`/`DELETE`).
- Leaking local filesystem paths (`root_path`, `rootPath`, `configPath`, `stateDir`, `worktree_path`, or local `help[*].link.path`) in HTTP JSON responses, or allowing arbitrary filesystem path reads.
- Setting permissive `Access-Control-Allow-Origin` or omitting `Cache-Control: no-store` on `/api/*` responses.
- Naming `dev.py` anywhere under `clutch/`, staging or committing the gitignored `clutch/ui/dashboard.html`, breaking existing MCP App dashboard behavior, adding tests to any hot test file, or modifying any file outside `## Scope fence`.

## Time budget
- expected: 15m
- stuck: 30m
