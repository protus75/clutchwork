---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/workspace-mcp-plan.md#3.3
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#3.8
- docs/workspace-mcp-plan.md#4.
- clutch/observe.py::help_payload
- clutch/observe.py::snapshot
- clutch/help.py::TOPICS
- clutch/help.py::_add
- clutch/help.py::help_map
- clutch/mcp.py::Dashboard
- clutch/mcp.py::Snapshot
- clutch/mcp.py::ClutchMCPServer
- clutch/mcp.py::serve_stdio
- clutch/service.py::ServiceDispatcher
- clutch/statedb.py::StateDB
- clutch/ui/app.js
- clutch/ui/dashboard.css
- dev.py::build_ui_bundle
- test-gate.toml
- tests/integration/conftest.py::REAL_IO_TESTS
- tests/integration/test_mcp_app_dashboard.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_help.py
- tests/integration/test_help.py

## Goal / Why
Deliver `docs/roadmap.md` row 244 (`docs/workspace-mcp-plan.md` Phase 5): extend `clutch/observe.py`, `clutch/mcp.py`, `clutch/help.py`, and the MCP App dashboard (`clutch/ui/app.js`, `clutch/ui/dashboard.css`, bundled into `clutch/ui/dashboard.html` via `./dev.py ui-bundle`) with a multi-project switcher/filter, an Impromptu queue rendered strictly ahead of the Roadmap queue, and DB-backed ticket/run/check/review artifact inspection.

Today the MCP App dashboard only observes a single legacy file-based checkout (`tickets/` + JSONL journal) and cannot switch across registered `StateDB` projects, display `impromptu_rows` ahead of `roadmap_rows`, or inspect DB-backed `tickets`, `ticket_revisions`, `attempts`, and `stage_handoffs` (`run_record`, `checks`, `review`, `diagnosis`, `rework`). Completing this deliverable unblocks `mcp-doc-tools` (row 245) and `service-tailscale-http-viewer` (row 251).

## Boundary contract
### Pure workspace snapshot and DB artifact projection (`clutch/observe.py`)
- disposition: extend
- owner: clutch/observe.py
- consumers: `clutch/mcp.py`, `clutch/ui/app.js`, `service-tailscale-http-viewer` (future), unit and integration tests
- observable change: Add three functions in `clutch/observe.py`: `workspace_snapshot(projects, impromptu_rows, roadmap_rows, tickets, *, revisions=None, attempts=None, handoffs=None, project=None) -> dict` (pure projection with no I/O or clock: validates optional `project` against registered `slug`/`id` and raises `ValueError(f"Unknown project: {project}")` when unmatched, builds `projectChoices` sorted by `slug`, filters `impromptu_rows`/`roadmap_rows`/`tickets` in Python when `project` is set, emits `queueOrder: ["impromptu", "roadmap"]`, orders `queues["impromptu"]` and `queues["roadmap"]` unsettled-first then by `row_id` with pre-formatted `detail` and linked `ticketId`, and emits `tickets` ordered Impromptu-sourced ahead of Roadmap-sourced with `artifacts` for `run_record`/`checks`/`review`/`diagnosis`/`rework` and pre-formatted `detail` sections), `async def fetch_workspace_snapshot(client, *, project=None, ensure_started=False) -> dict | None` (queries `project.list`, `impromptu.list`, `roadmap.list`, `ticket.list`, and per-ticket `ticket.revision`/`ticket.attempts`/`handoff.list` over `ServiceClient`, returning `None` on `ServiceUnavailable`), and `workspace_only_snapshot(workspace: dict, *, now: datetime | None = None, help_data=None) -> dict` (builds a valid dashboard snapshot shell with `workspace` and empty legacy collections for pure-v2 workspaces without `tickets/`).
- compatibility: `observe.snapshot(...)` signature and output are unchanged; all existing `observe` callers and tests remain intact. `workspace_only_snapshot` guards `"commit"` in `headerHelp` and `"commitLock"` on `"lock.commit" in help`, making it compatible both before and after `retire-host-core-and-file-intake-commit-lock` merges.
- acceptance: `workspace_snapshot` raises `ValueError` on an unknown project, filters rows and tickets to the selected project in Python, sets `queueOrder == ["impromptu", "roadmap"]`, formats `run_record`/`checks`/`review`/`diagnosis`/`rework` artifacts and `detail` sections from `stage_handoffs`, and `fetch_workspace_snapshot` returns `None` on `ServiceUnavailable`.
- tests: `tests/unit/test_dashboard_workspace_views.py`, `tests/integration/test_dashboard_workspace_views.py`
- post-merge source of truth: `clutch/observe.py`

### Workspace help vocabulary (`clutch/help.py`)
- disposition: extend
- owner: clutch/help.py
- consumers: `clutch/observe.py`, `clutch/ui/app.js`, `tests/unit/test_help.py`, `tests/integration/test_help.py`
- observable change: Register `queue.impromptu` and `queue.roadmap` help topics in `clutch/help.py::TOPICS` linking to `docs/workspace-mcp-plan.md` heading `3.3 Workspace folder and contention-free Markdown views (\`1A\` + \`2A\`)`.
- compatibility: Purely additive to `TOPICS`; `COMMANDS` and VS Code manifest coverage remain unchanged.
- acceptance: `{"queue.impromptu", "queue.roadmap"} <= TOPICS.keys()`, `help_map` resolves both links to the real heading in `docs/workspace-mcp-plan.md`, and `tests/unit/test_help.py` and `tests/integration/test_help.py` pass unchanged.
- tests: `tests/unit/test_dashboard_workspace_views.py`, `tests/unit/test_help.py`, `tests/integration/test_help.py`
- post-merge source of truth: `clutch/help.py`

### MCP snapshot and dashboard project filter (`clutch/mcp.py`)
- disposition: extend
- owner: clutch/mcp.py
- consumers: MCP App dashboard (`clutch/ui/app.js`), MCP clients calling `clutch_snapshot`, `clutch_app_snapshot`, and `clutch_open_dashboard`
- observable change: Add optional `project: str | None = None` to `Snapshot` and `Dashboard` request models (keeping `TOOLS` at the exact same 37 tools). Add `_workspace_snapshot(self, project: str | None)` on `ClutchMCPServer`: when `self._client is None and project is None`, returns `None` (so legacy callers and unit tests with no `service_client` never touch a socket); otherwise fetches `observe.fetch_workspace_snapshot(...)` and maps `ValueError` to `runner.Refusal(..., code="unknown_project")`. Extend `clutch_open_dashboard` to return `ready: True` with `workspace` counts when no legacy `tickets/` checkout exists but registered projects exist in the service. Extend `clutch_snapshot` and `clutch_app_snapshot` to include `args.project` in the single-flight key, attach `"workspace"` when non-None without mutating shared dicts, and return `observe.workspace_only_snapshot(...)` when no legacy `tickets/` checkout exists but workspace data is available. In `serve_stdio`, default `service_client` to `ServiceClient(...)` when `stdin is None` and `"service_client"` is not provided so live `clutch mcp serve` automatically loads workspace data.
- compatibility: Existing 37-tool catalog, `clutch_app_ui_state` defaults, and all legacy unit tests (`test_mcp_app_dashboard.py`, `test_mcp_tools.py`, `test_mcp_snapshot_single_flight.py`, `test_mcp_app_dedup_payload.py`) pass unchanged.
- acceptance: `clutch_app_snapshot(project="proj-b")` returns Python-filtered workspace data for `proj-b`, raises `unknown_project` for an unregistered project, returns `workspace_only_snapshot` without a `tickets/` checkout when the service has registered projects, and preserves exact legacy payloads when `service_client` is absent.
- tests: `tests/unit/test_dashboard_workspace_views.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/unit/test_mcp_tools.py`, `tests/integration/test_dashboard_workspace_views.py`
- post-merge source of truth: `clutch/mcp.py`

### Thin-wrapper dashboard workspace UI (`clutch/ui/app.js`, `clutch/ui/dashboard.css`, `clutch/ui/dashboard.html`)
- disposition: extend
- owner: clutch/ui/app.js, clutch/ui/dashboard.css (regenerated into `clutch/ui/dashboard.html` via `./dev.py ui-bundle`)
- consumers: Antigravity MCP App host (`ui://clutch/dashboard.html`), `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_dashboard_workspace_views.py`
- observable change: Render a collapsible `<details class="workspace-panel" open>` (hidden when `!snap?.workspace`, without `data-section` so the 7 sidebar sections stay intact) containing: (1) a multi-project `<select class="project-select" aria-label="Filter project">` populated solely from `snap.workspace.projectChoices` that updates `selectedProject` and calls `clutch_app_snapshot` with `project: selectedProject` (omitting `project` when empty so legacy history-limit calls stay exact); (2) queue blocks iterated in `snap.workspace.queueOrder` order (`impromptu` strictly ahead of `roadmap`), rendering rows from `snap.workspace.queues[queueKey]`; (3) DB-backed tickets from `snap.workspace.tickets` with artifact badges; and (4) Details-pane rendering of pre-formatted `detail` entries and DB-backed `run_record`/`checks`/`review`/`diagnosis`/`rework` artifacts when a DB ticket or queue row is clicked. Skip `clutch_app_config` when `!snap.configPath`. Regenerate `clutch/ui/dashboard.html` with `./dev.py ui-bundle`.
- compatibility: When `snap.workspace` is absent, `workspacePanel.hidden = true` and all existing dashboard DOM structure, section ordering, `view-header` count, and Node harnesses (`tests/mcp_app_dashboard*.js`) behave identically. Zero filtering, sorting, parsing, or time math in JavaScript.
- acceptance: Built `clutch/ui/dashboard.html` renders the project switcher, switches projects by passing `project` to `clutch_app_snapshot`, renders Impromptu strictly ahead of Roadmap in DOM order, inspects DB-backed `run_record`/`checks`/`review` artifacts in the Details pane, handles `configPath: null` without calling `clutch_app_config`, and passes both the new workspace Node harness and all existing dashboard Node harnesses.
- tests: `tests/mcp_app_dashboard_workspace.js`, `tests/integration/test_dashboard_workspace_views.py`, `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_mcp_app_dashboard_history.py`
- post-merge source of truth: `clutch/ui/app.js`, `clutch/ui/dashboard.css`, `clutch/ui/dashboard.html`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_dashboard_workspace_views.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries remain unchanged.
- acceptance: `tests/integration/test_dashboard_workspace_views.py` runs `dev.build_ui_bundle`, Node, and a real `StateService`/`StateDB` under `tmp_path`, and `tests/integration/test_disk_io_skip_list.py` passes unchanged.
- tests: `tests/integration/test_dashboard_workspace_views.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `tests/integration/conftest.py`

## Scope in / Scope out
In:
- `clutch/help.py`:
  - Register `queue.impromptu` and `queue.roadmap` in `TOPICS` via `_add("queue", {"impromptu": "Append-ordered ad-hoc tasks prioritized ahead of roadmap work.", "roadmap": "Planned multi-project work grouped by milestone."}, "3.3 Workspace folder and contention-free Markdown views (`1A` + `2A`)", <the `docs/` workspace plan string declared in Boundary contract>)`. Passing that `docs/...` string takes `help_map`'s `doc.startswith("docs/")` GitHub URL branch (not the `clutch/docs/` path branch), so `tests/integration/test_help.py::test_links_resolve` validates the heading slug against the workspace plan via its URL branch.
  - Never name `dev.py` in `clutch/help.py`.
- `clutch/observe.py`:
  - Import `ServiceUnavailable` from `clutch.service`.
  - Add `workspace_snapshot(projects, impromptu_rows, roadmap_rows, tickets, *, revisions=None, attempts=None, handoffs=None, project=None) -> dict`:
    - Validates `project` (when non-empty) against `p["slug"]` or `p["id"]`; raises `ValueError(f"Unknown project: {project}")` when not found.
    - Builds `projects` (sorted by `slug`) and `projectChoices` (`[{"value": "", "label": f"All projects ({len(sorted_projects)})"}, *[{"value": p["slug"], "label": p["slug"], "rootPath": p["root_path"], "active": bool(p.get("active", True))} for p in sorted_projects]]`).
    - Filters `impromptu_rows`, `roadmap_rows`, and `tickets` to the selected project when `project` is set.
    - Orders `impromptu` and `roadmap` queue rows by `(row["state"] in ("merged", "already_satisfied"), row["row_id"])`, attaches `ticketId` when a ticket exists for `(project_id, stem)`, `help: {"queue": f"queue.{queue}"}`, and pre-formatted `detail` entries (`heading`, `text`).
    - Orders `tickets` by `({"impromptu": 0, "roadmap": 1}.get(t["source_kind"], 2), t["state"] in ("merged", "already_satisfied"), t["priority"], project_slug, t["stem"])`.
    - For each ticket, formats `artifacts` from `handoffs.get(ticket_id, [])` covering `run_record`, `checks`, `review`, `diagnosis`, and `rework` (each with `attempt`, `stage`, `status`, `branchSha`, `evidenceCallId`, `createdAt`, `summary`, `payload`) and builds pre-formatted `detail` sections including project/source/priority/state/rev, revision `Goal / Why`, `Review status`, `Scope fence`, `Base SHA`, and one formatted section per DB-backed artifact (`Attempt <n> · <Stage Label>` with summary and key details such as `verification_ran`, check `commands`/`fence_findings`, review `findings`, diagnosis `lessons`).
    - Emits `selectedProject`, `projects`, `projectChoices`, `queueOrder: ["impromptu", "roadmap"]`, `queues: {"impromptu": ..., "roadmap": ...}`, `tickets`, `counts`, and `help: {"impromptu": "queue.impromptu", "roadmap": "queue.roadmap"}`.
  - Add `async def fetch_workspace_snapshot(client, *, project=None, ensure_started=False) -> dict | None`:
    - Calls `await client.call("project.list", {}, ensure_started=ensure_started)`; returns `None` on `ServiceUnavailable`.
    - Fetches `impromptu.list`, `roadmap.list`, and `ticket.list`; determines the filtered ticket list (validating `project` before fetching per-ticket artifacts) and fetches `ticket.revision`, `ticket.attempts`, and `handoff.list` for each matching ticket.
    - Returns `workspace_snapshot(...)`.
  - Add `workspace_only_snapshot(workspace: dict, *, now: datetime | None = None, help_data: tuple[dict, list] | None = None) -> dict`:
    - Builds a complete dashboard snapshot shell (using `help_data or help_payload()`) with `root: None`, `configPath: None`, `rows: []`, `box: []`, `steps: []`, `verdictDecisions: []`, `verdictDecisionsHelp: "verdict.decisions"`, `counts: {"blocked": 0, "queued": 0, "running": 0, "merged": 0}`, `boxCounts: {"pending": 0, "author": 0, "tombstone": 0, "declined": 0}`, `headerHelp` (including `"commit": "lock.commit"` and `"commitLock": ""` ONLY when `"lock.commit" in help` so both merge orders with `retire-host-core-and-file-intake-commit-lock` work), `boxHeaderHelp`, `help`, `helpPick`, `runningStem: None`, `engine: False`, `lock: ""`, `blockedCount: 0`, `at`, and `"workspace": workspace`.
  - Never name `dev.py` in `clutch/observe.py`. Leave legacy `snapshot(...)` untouched.
- `clutch/mcp.py`:
  - Add `project: str | None = None` to `Dashboard` and `Snapshot` models.
  - Add `_workspace_snapshot(self, project: str | None)` on `ClutchMCPServer`: returns `None` when `self._client is None and project is None`; otherwise calls `asyncio.run(observe.fetch_workspace_snapshot(self._service_client(), project=project, ensure_started=False))`, converting `ValueError` to `runner.Refusal(str(exc), "choose a registered project slug from clutch_project_list", code="unknown_project")`.
  - In `call_tool`:
    - `clutch_open_dashboard`: when `args.repo is None and self.default_repo() is None`, check `ws = self._workspace_snapshot(args.project)`; if `ws is not None and ws["projects"]`, return `{"repo": None, "tab": args.tab, "ready": True, "workspace": ws["counts"], "version": version("clutchwork")}` with message `"ClutchWork workspace dashboard ready."`; else keep the existing `ready: False` return unchanged.
    - `clutch_snapshot` / `clutch_app_snapshot`: when `args.repo is None and self.default_repo() is None`, check `ws = self._workspace_snapshot(args.project)`; if `ws is not None and (ws["projects"] or args.project is not None)`, return `observe.workspace_only_snapshot(ws, now=self.clock())` directly (with short app text for `clutch_app_snapshot` or JSON text for `clutch_snapshot`). When a checkout exists, include `args.project` in the single-flight key `(str(checkout.repo), args.project, *limits)`, and if `ws := self._workspace_snapshot(args.project)` is not `None`, return `{**value, "workspace": ws}` without mutating `flight["value"]`.
  - In `serve_stdio`: when `stdin is None` and `"service_client"` is not in `kwargs`, wire `service_client=ServiceClient(default_socket_path(kwargs.get("env")), db_path=default_db_path(kwargs.get("env")), spawn=kwargs.get("spawn", seams.spawn_detached))`.
  - Never name `dev.py` in `clutch/mcp.py`, and keep `clutch/mcp.py` unit coverage >= 90%.
- `clutch/ui/app.js` and `clutch/ui/dashboard.css`, then regenerate `clutch/ui/dashboard.html` via `./dev.py ui-bundle`:
  - Add `selectedProject` UI state (default `""`) and pass `...(selectedProject ? { project: selectedProject } : {})` to `clutch_app_snapshot` (preserving exact argument shape when `selectedProject === ""`).
  - Add a collapsible `<details class="workspace-panel" open>` (no `data-section` attribute, hidden when `!snap?.workspace`) mounted right after `promptBar` and before `...Object.values(sections)`.
  - Inside `workspacePanel`:
    - Render `<summary>` with `"Workspace"` and `snap.workspace.counts` summary.
    - Render `<div class="workspace-controls">` with `<select class="project-select" aria-label="Filter project">` populated solely from `snap.workspace.projectChoices` (`selectedProject` synced to `snap.workspace.selectedProject || ""`); changing it updates `selectedProject` and calls `refresh({ force: true })`.
    - Render `<div class="workspace-queues">` by iterating `snap.workspace.queueOrder` (`["impromptu", "roadmap"]`, strictly Impromptu ahead of Roadmap): each `<div class="queue-block queue-${key}">` shows heading, count, help tooltip from `snap.help?.[snap.workspace.help?.[key]]?.text`, and `<div class="queue-row">` items from `snap.workspace.queues[key]` (clicking focuses `dbTicket` when `row.ticketId` is set, else `queueRow`).
    - Render `<div class="queue-block workspace-tickets">` listing `snap.workspace.tickets` as `<div class="db-ticket-row">` with stage:status artifact badges; clicking focuses `dbTicket`.
  - Extend `select(kind, id)` and `refresh()` to render `focus.kind === "dbTicket"` and `focus.kind === "queueRow"` directly into `detail` from the Python-formatted `detail` and `artifacts` fields (falling back to `detailView.render(snap, focus)` for legacy tickets/box).
  - Skip `clutch_app_config` fetch in `refresh()` when `!snap.configPath`.
  - Add styling in `clutch/ui/dashboard.css` for `.workspace-panel`, `.workspace-controls`, `.project-select`, `.queue-block`, `.queue-heading`, `.queue-row`, `.db-ticket-row`, `.artifact-badge`, and `.workspace-detail` without changing any existing CSS selector assertions.
  - Regenerate `clutch/ui/dashboard.html` using `./dev.py ui-bundle` (never hand-edit `clutch/ui/dashboard.html`).
- Merge-order compatibility with confirmed unmerged `retire-host-core-and-file-intake-commit-lock`, draft `retire-host-core-and-file-intake`, and concurrently authoring `cross-project-roadmap-fold`:
  - `retire-host-core-and-file-intake-commit-lock` removes `commitLock` / `lock.commit` in `clutch/observe.py::snapshot`, `clutch/help.py` (`_add("lock", ...)`), `clutch/mcp.py` (`CommitLock`), `vscode-clutchwork/media/view.js`, and regenerates `clutch/ui/dashboard.html`. This ticket leaves `observe.snapshot` and `vscode-clutchwork/media/view.js` untouched, guards `commit`/`commitLock` in `workspace_only_snapshot` on `"lock.commit" in help`, adds `_add("queue", ...)` in `clutch/help.py` at a disjoint location, edits disjoint lines in `clutch/mcp.py`, and regenerates `clutch/ui/dashboard.html` via `./dev.py ui-bundle` so either merge order works cleanly.
  - `cross-project-roadmap-fold` adds `clutch_roadmap_fold` to `clutch/mcp.py::TOOLS` and tests to `tests/integration/conftest.py::REAL_IO_TESTS`; this ticket adds zero entries to `TOOLS` and only adds `"test_dashboard_workspace_views.py"` to `REAL_IO_TESTS`, so either merge order is cleanly compatible.
- Create `tests/unit/test_dashboard_workspace_views.py` (using `tmp_path` and in-memory fakes only; zero real subprocesses, sockets, or repo file reads):
  - Tests `observe.workspace_snapshot`: multi-project `projectChoices`, filtering by `project` (only matching rows/tickets returned, never other projects), `ValueError` on unknown project, `queueOrder == ["impromptu", "roadmap"]`, Impromptu-ahead-of-Roadmap ordering of rows and tickets, and DB-backed `run_record`/`checks`/`review`/`diagnosis`/`rework` artifact extraction + `detail` formatting.
  - Tests `observe.fetch_workspace_snapshot` with a fake async `ServiceClient`: returns `None` on `ServiceUnavailable`, fetches revision/attempts/handoffs for filtered tickets, and propagates `ValueError` on unknown project.
  - Tests `observe.workspace_only_snapshot` with injected `help_data` (both with and without `"lock.commit"` in `help`).
  - Tests `clutch/help.py` contains `"queue.impromptu"` and `"queue.roadmap"`.
  - Tests `ClutchMCPServer` with fake `service_client`: `clutch_app_snapshot` / `clutch_snapshot` attaching `"workspace"`, filtering by `project`, returning `unknown_project` refusal on invalid project, returning `workspace_only_snapshot` when no `tickets/` checkout exists, `clutch_open_dashboard` returning `ready: True` in pure-v2 workspace mode, and `clutch_app_snapshot` omitting `"workspace"` when `service_client` is `None`.
- Create `tests/mcp_app_dashboard_workspace.js` (Node harness exercising the built `dashboard.html` bundle):
  - Verifies `<details class="workspace-panel">` renders when `snap.workspace` is present and hides when absent.
  - Verifies `<select class="project-select">` lists all `projectChoices`, switching to `"proj-b"` invokes `clutch_app_snapshot` with `project: "proj-b"`, and renders the Python-returned filtered rows.
  - Verifies `.queue-impromptu` appears strictly before `.queue-roadmap` in DOM order.
  - Verifies clicking a DB ticket row (and a linked queue row) renders DB-backed `run_record`, `checks`, and `review` artifact details in the Details section.
  - Verifies pure-v2 workspace snapshot (`configPath: null`, `rows: []`) renders cleanly without calling `clutch_app_config`.
- Create `tests/integration/test_dashboard_workspace_views.py` (using `tmp_path`, never `/tmp`):
  - Builds `dashboard.html` via `dev.build_ui_bundle` and runs `node tests/mcp_app_dashboard_workspace.js <bundle>`.
  - Starts a real `StateService` on a `tmp_path` Unix socket with a real `StateDB`, registers two projects (`proj-a`, `proj-b`), adds impromptu and roadmap rows plus a DB-backed ticket with `run_record`, `checks`, and `review` handoffs, and calls `ClutchMCPServer(service_client=...).dispatch("tools/call", {"name": "clutch_app_snapshot", ...})` with `project=None` and `project="proj-b"` (with zero `tickets/` checkout on disk) to verify end-to-end multi-project switching, Impromptu-ahead-of-Roadmap ordering, and DB-backed artifact inspection.
- `tests/integration/conftest.py`:
  - Add `"test_dashboard_workspace_views.py"` to `REAL_IO_TESTS` (and nothing else).

Out:
- Modifying `vscode-clutchwork/media/view.js`, `vscode-clutchwork/media/detail.js`, or `vscode-clutchwork/package.json`.
- Adding new MCP tool names to `clutch/mcp.py::TOOLS` or modifying `clutch_app_ui_state` section keys.
- Editing `clutch/docs/host-running.md`, `README.md`, or `docs/how-clutch-works.md` (no CLI verbs or groups change).
- Modifying `test-gate.toml` or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).
- Implementing `clutch_roadmap_fold`, MCP `InitializeResult.instructions`, or loopback HTTP serving (covered by rows 242, 243, and 251).

## Scope fence
- clutch/observe.py
- clutch/mcp.py
- clutch/help.py
- clutch/ui/app.js
- clutch/ui/dashboard.css
- clutch/ui/dashboard.html
- tests/unit/test_dashboard_workspace_views.py
- tests/mcp_app_dashboard_workspace.js
- tests/integration/test_dashboard_workspace_views.py
- tests/integration/conftest.py

## Acceptance criteria
1. `clutch/observe.py::workspace_snapshot` returns Python-owned `projectChoices`, filters `impromptu`, `roadmap`, and `tickets` to the requested `project` (raising `ValueError` on an unknown project rather than returning unfiltered rows), sets `queueOrder == ["impromptu", "roadmap"]`, orders Impromptu ahead of Roadmap, and formats DB-backed `run_record`, `checks`, `review`, `diagnosis`, and `rework` handoffs into `artifacts` and `detail`; `fetch_workspace_snapshot` returns `None` on `ServiceUnavailable`; `workspace_only_snapshot` succeeds both with and without `"lock.commit"` in `help`, checked by `./dev.py test tests/unit/test_dashboard_workspace_views.py`.
2. `clutch/help.py::TOPICS` includes `"queue.impromptu"` and `"queue.roadmap"` resolving to `docs/workspace-mcp-plan.md`, and `tests/unit/test_help.py` and `tests/integration/test_help.py` pass unchanged, checked by `./dev.py test tests/unit/test_dashboard_workspace_views.py tests/unit/test_help.py tests/integration/test_help.py`.
3. `ClutchMCPServer` attaches `"workspace"` to `clutch_app_snapshot` / `clutch_snapshot` when a `service_client` is present, filters by `project` (returning `code="unknown_project"` on an unregistered project rather than silently ignoring it), serves `workspace_only_snapshot` and `clutch_open_dashboard` (`ready: True`) without a legacy `tickets/` checkout when projects are registered, and preserves exact legacy behavior when `service_client` is absent (`test_mcp_app_dashboard.py`, `test_mcp_tools.py`, `test_mcp_snapshot_single_flight.py`, `test_mcp_app_dedup_payload.py` pass unchanged), checked by `./dev.py test tests/unit/test_dashboard_workspace_views.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_app_dedup_payload.py`.
4. Unit coverage on `clutch/mcp.py` and `clutch/help.py` stays at or above 90% (without lowering any floor in `test-gate.toml`), and `tests/integration/test_engine_text_verbs.py` passes with zero `dev.py` references under `clutch/`, checked by `./dev.py test tests/unit/test_dashboard_workspace_views.py tests/unit/test_help.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_mcp_atomic_state_writes.py tests/unit/test_mcp_auto_project.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_protocol.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_ui_state_history_limits.py --cov=clutch.mcp --cov=clutch.help --cov-branch --cov-fail-under=90` and `./dev.py test tests/integration/test_engine_text_verbs.py`.
5. Built `clutch/ui/dashboard.html` (regenerated via `./dev.py ui-bundle`) renders the multi-project switcher/filter (passing `project` to `clutch_app_snapshot` instead of filtering in JS), renders Impromptu strictly ahead of Roadmap in DOM order, inspects DB-backed `run_record`/`checks`/`review` artifacts in the Details pane, works end-to-end against a real `StateService` + `StateDB` with zero `tickets/` checkout, and passes all existing dashboard harnesses (`test_mcp_app_dashboard.py`, `test_mcp_app_dashboard_history.py`, `test_dev_ui_bundle.py`, `test_disk_io_skip_list.py`), checked by `./dev.py test tests/integration/test_dashboard_workspace_views.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py tests/integration/test_disk_io_skip_list.py tests/unit/test_dev_ui_bundle.py`.

## Verification
```
./dev.py test tests/unit/test_dashboard_workspace_views.py tests/unit/test_help.py tests/unit/test_dev_ui_bundle.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_mcp_atomic_state_writes.py tests/unit/test_mcp_auto_project.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_protocol.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_ui_state_history_limits.py --cov=clutch.mcp --cov=clutch.help --cov-branch --cov-fail-under=90
./dev.py test tests/integration/test_dashboard_workspace_views.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py tests/integration/test_help.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- JavaScript in `clutch/ui/app.js` filters projects, sorts Impromptu/Roadmap rows, parses stage payloads, or duplicates clutch constants instead of rendering Python-computed `snap.workspace` fields.
- Roadmap queue renders ahead of Impromptu queue, or switching projects fails to pass `project` to `clutch_app_snapshot`.
- `clutch/ui/dashboard.html` is hand-edited instead of regenerated via `./dev.py ui-bundle`, or any existing `tests/mcp_app_dashboard*.js` harness fails.
- Any file under `clutch/` mentions `dev.py`, or unit coverage on `clutch/mcp.py` or `clutch/help.py` drops below 90%.
- Any test in `tests/unit/test_dashboard_workspace_views.py` spawns a real subprocess, opens a real socket, or reads/writes outside `tmp_path`, or `tests/integration/test_dashboard_workspace_views.py` writes under `/tmp`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m
