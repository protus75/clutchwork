---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- none

## Context
- clutch/config.py::Config
- clutch/observe.py::recent_steps
- clutch/observe.py::snapshot
- clutch/status.py::Status
- clutch/status.py::render
- clutch/__main__.py::_parser
- clutch/__main__.py::main
- clutch/mcp.py::Snapshot
- clutch/mcp.py::Status
- clutch/mcp.py::ClutchMCPServer.call_tool
- tests/unit/test_main_view_group.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_snapshot_single_flight.py
- tests/unit/test_mcp_app_dedup_payload.py
- tests/regression/mcp_app_dedup_payload.py
- tests/unit/test_status_short.py
- tests/unit/test_evidence_warn_threshold.py
- tests/integration/test_snapshot_merged_cap.py
- tests/integration/conftest.py

## On-demand
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md

## Goal / Why
Bound historical lists in `view snapshot`, `view status`, `clutch_snapshot`, `clutch_app_snapshot`, and `clutch_status` to small per-list defaults (`20`) while allowing callers to request `0`, any non-negative integer, or `"all"` (full history).

Today `observe.snapshot` returns every resolved Suggestion Box item unbounded (`1,172` items = `1.62 MB` on this repo) and defaults to `100` merged tickets (`455 KB`), while `status` / `clutch_status` returns all resolved Suggestion Box entries (`224 KB`) and all merged stems (`25.7 KB`) even when `short=True` is passed to `clutch_status`. Bounding each historical list independently with small defaults and full-history expansion prevents MCP/WebSocket packet-size failures and exposes truncation metadata (`shown`, `total`, `limit`) so the dashboard UI (`dashboard-history-controls`) can render expand controls without client-side logic.

## Boundary contract
### Config snapshot history limits
- disposition: extend
- owner: clutch/config.py
- consumers: `clutch view snapshot`, `clutch/mcp.py` (`clutch_open_dashboard`, `clutch_snapshot`, `clutch_app_snapshot`)
- observable change: Change `Config.snapshot_merged_limit` to allow non-negative integers (`ge=0`) with default `20` (was `Count = 100`), and add `Config.snapshot_resolved_box_limit` (`ge=0`, default `20`) and `Config.snapshot_steps_limit` (`ge=0`, default `20`). Negative values are still refused with `ConfigError`.
- compatibility: Existing configs omitting these keys use default `20`; configs setting `snapshot_merged_limit: N` for `N >= 1` remain valid, and `0` is now valid.
- acceptance: `load_config` defaults all three fields to `20`, accepts `0`, and raises `ConfigError` on `-1`.
- tests: `tests/unit/test_history_limits.py`, `tests/integration/test_snapshot_merged_cap.py`
- post-merge source of truth: clutch/config.py

### Snapshot projection (`observe.snapshot`)
- disposition: extend
- owner: clutch/observe.py
- consumers: `clutch view snapshot`, `clutch/mcp.py`, `vscode-clutchwork`, `clutch/ui/app.js`
- observable change: `observe.snapshot(ctx, *, merged_limit=None, resolved_box_limit=None, steps_limit=None)` bounds settled rows to the newest `merged_limit`, resolved Suggestion Box rows (`m.status != "pending"`) to the newest `resolved_box_limit` while always keeping all pending/reopened rows, and recent steps to the newest `steps_limit` (reading the full engine log without the 4000-line truncation when `steps_limit is None` or `> 4000`). Adds `"history": {"merged": {"shown": int, "total": int, "limit": int | None}, "resolvedBox": {"shown": int, "total": int, "limit": int | None}, "steps": {"shown": int, "total": int, "limit": int | None}}`. `boxCounts` still reflects totals across all messages; `promptArgs["box"]` lists only the included `box` row IDs.
- compatibility: Existing snapshot keys remain present with the same shapes; `history` is additive.
- acceptance: `observe.snapshot` enforces each limit independently, always preserves all pending box items, returns accurate `history` totals/shown/limit, and returns all steps when `steps_limit=None`.
- tests: `tests/unit/test_history_limits.py`, `tests/integration/test_snapshot_merged_cap.py`
- post-merge source of truth: clutch/observe.py

### Status projection and rendering (`clutch/status.py`)
- disposition: extend
- owner: clutch/status.py
- consumers: `clutch view status`, `clutch/mcp.py` (`clutch_status`)
- observable change: `render(status, *, short=False, resolved_box_limit=20)` always renders all pending/reopened Suggestion Box rows plus at most the newest `resolved_box_limit` resolved rows (`None` = all, `0` = none). When `short=True`, `render` always forces `0` resolved rows and omits tombstones and scorecard, keeping the existing header `Suggestion Box (<pending> pending, <resolved> resolved):` unchanged. When `not short` and resolved rows are truncated (`shown < total`), the Suggestion Box header appends `; showing <shown> resolved` (e.g. `Suggestion Box (1 pending, 5 resolved; showing 2 resolved):`). Add a pure helper `bound_status_payload(status, *, short=False, merged_limit=20, resolved_box_limit=20)` used by `clutch_status` to bound `merged` and resolved `box` entries in structured output, attach `"history": {"merged": {"shown": int, "total": int, "limit": int | None}, "resolvedBox": {"shown": int, "total": int, "limit": int | None}}`, and when `short=True` always force `0` merged stems and `0` resolved box rows (ignoring any explicit `merged_limit` or `resolved_box_limit`) and omit `scorecard` and `tombstones`.
- compatibility: `render(status, short=True)` output is completely unchanged (header and sections preserved). Test stubs replacing `render` with a one-argument callable (`tests/unit/test_evidence_warn_threshold.py` line 39) are updated to accept keyword arguments in this change.
- acceptance: Default `render` bounds resolved box rows to `20` with the `; showing N resolved` header when truncated; `resolved_box_limit=None` renders all; `resolved_box_limit=0` renders none; `short=True` always forces `0` merged stems and `0` resolved box rows in both `render` and `bound_status_payload` even if explicit limits are passed, while preserving the exact `short=True` header.
- tests: `tests/unit/test_history_limits.py`, `tests/unit/test_status_short.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_evidence_warn_threshold.py`
- post-merge source of truth: clutch/status.py

### CLI `view snapshot` and `view status` flags
- disposition: replace
- owner: clutch/__main__.py
- consumers: operators, VS Code extension, scripts
- observable change: On `clutch view snapshot`, replace `--all-merged` in place with `--merged-limit <N|all>`, `--resolved-box-limit <N|all>`, and `--steps-limit <N|all>` (omitted flags use the corresponding `config.yaml` defaults). On `clutch view status`, add `--resolved-box-limit <N|all>` (default `20`; invalid values refuse with exit 2 and a clear message; `--short` always forces `0` resolved box rows). `view status` always forwards `short` and `resolved_box_limit` to `render` as keyword arguments, with no special-cased call path at the default.
- compatibility: Breaking flag rename on `view snapshot` (`--all-merged` replaced by `--merged-limit all`, per no dual-path code); all repo call sites, docs, and tests updated in this change, including the one-argument `cli.render` stub in `tests/unit/test_evidence_warn_threshold.py` (changed to `lambda projection, **kw: projection + "\n"`).
- acceptance: `clutch view snapshot` and `clutch view status` parse non-negative integers and `all`, refuse negative or non-integer strings with exit 2, and forward parsed `int | None` limits to `observe.snapshot` and `status.render`.
- tests: `tests/unit/test_main_view_group.py`, `tests/unit/test_history_limits.py`, `tests/unit/test_evidence_warn_threshold.py`, `tests/integration/test_snapshot_merged_cap.py`
- post-merge source of truth: clutch/__main__.py

### MCP `clutch_snapshot`, `clutch_app_snapshot`, and `clutch_status` parameters
- disposition: replace
- owner: clutch/mcp.py
- consumers: Antigravity chat agents and dashboard (`clutch/ui/app.js`)
- observable change: On `Snapshot`, replace `all_merged: bool = False` in place with `merged_limit: int | Literal["all"] | None = None`, `resolved_box_limit: int | Literal["all"] | None = None`, and `steps_limit: int | Literal["all"] | None = None` (integers must be `>= 0`; omitted/None uses config defaults; `"all"` passes `None` to `observe.snapshot`). Key single-flight coalescing by `(str(checkout.repo), merged_limit, resolved_box_limit, steps_limit)`. On `Status`, add `merged_limit: int | Literal["all"] | None = None` and `resolved_box_limit: int | Literal["all"] | None = None` (integers `>= 0`; omitted defaults to `20`; `"all"` = unlimited; when `short=True`, both text rendering and `structuredContent` always force `0` merged stems and `0` resolved box rows regardless of explicit limit arguments). `clutch_open_dashboard` passes the three config limits to `observe.snapshot`.
- compatibility: Breaking parameter rename on `Snapshot` (`all_merged` replaced by `merged_limit: "all"`, per no dual-path code); all repo callers and tests updated in this change, including the config fixtures in `tests/unit/test_mcp_app_dedup_payload.py` and `tests/regression/mcp_app_dedup_payload.py`, which gain `snapshot_resolved_box_limit=20` and `snapshot_steps_limit=20` next to `snapshot_merged_limit`.
- acceptance: MCP tools validate limits (refusing negative integers and strings other than `"all"` with `InvalidParams`), coalesce single-flight snapshots per distinct limit tuple, and bound `clutch_status` structured output and text output consistently including when `short=True` is combined with explicit limits.
- tests: `tests/unit/test_history_limits.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_mcp_snapshot_single_flight.py`, `tests/unit/test_mcp_app_dedup_payload.py`
- post-merge source of truth: clutch/mcp.py

## Scope in / Scope out
Scope in:
- `clutch/config.py`: allow `ge=0` on `snapshot_merged_limit` with default `20`; add `snapshot_resolved_box_limit` (default `20`, `ge=0`) and `snapshot_steps_limit` (default `20`, `ge=0`).
- `clutch/observe.py`: add `resolved_box_limit` and `steps_limit` to `snapshot(...)`, allow `limit: int | None` in `recent_steps` (reading full engine log when `steps_limit is None` or exceeds `4000`), always keep all pending/reopened box items, cap resolved box items newest-first, and emit the `"history"` block (`merged`, `resolvedBox`, `steps` with `shown`, `total`, `limit`).
- `clutch/status.py`: add `resolved_box_limit: int | None = 20` to `render(...)` (keeping all pending/reopened items, showing newest `resolved_box_limit` resolved items, appending `; showing <shown> resolved` to the Suggestion Box header only when `not short` and truncated, and forcing `0` resolved rows with the unchanged header when `short=True`), and add `bound_status_payload(...)` to produce the bounded `clutch_status` structured payload with `"history"` where `short=True` always forces `0` merged stems and `0` resolved box rows and omits `scorecard` and `tombstones`.
- `clutch/__main__.py`: add shared limit parsing (`<N|all>`, refusing negative or invalid values with exit 2); replace `--all-merged` on `view snapshot` with `--merged-limit`, `--resolved-box-limit`, `--steps-limit`; add `--resolved-box-limit` to `view status`; update `_command` descriptions and examples for both commands.
- `clutch/mcp.py`: update `Snapshot` (`merged_limit`, `resolved_box_limit`, `steps_limit`, replacing `all_merged`) and single-flight cache key; update `clutch_open_dashboard` to pass all three config limits; update `Status` (`merged_limit`, `resolved_box_limit`) and `clutch_status` to use `bound_status_payload` and pass `resolved_box_limit` to `render`.
- Docs: update `docs/how-clutch-works.md` (section 2 verb table for `view snapshot` and `view status`, section 10.3/config table for the three snapshot limit keys), `clutch/docs/host-running.md` (verb rows for `view snapshot` and `view status`), and `clutch/docs/host-contract.md` (config example showing the three `snapshot_*_limit: 20` keys).
- Tests: add `tests/unit/test_history_limits.py` covering config validation, `observe.snapshot` limits and `history` metadata, `status.render` and structured bounding (including `short=True` combined with explicit limits), CLI limit parsing/refusals including the end-to-end `view snapshot --merged-limit all` expansion through `main`, and MCP `clutch_snapshot`/`clutch_app_snapshot`/`clutch_status` limits; update forced assertions in `tests/unit/test_main_view_group.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_mcp_snapshot_single_flight.py`, `tests/unit/test_status_short.py`, and `tests/integration/test_snapshot_merged_cap.py`; add `snapshot_resolved_box_limit=20` and `snapshot_steps_limit=20` to the `SimpleNamespace` config fixtures in `tests/unit/test_mcp_app_dedup_payload.py` (near line 23) and `tests/regression/mcp_app_dedup_payload.py` (near line 20); change the `cli.render` stub in `tests/unit/test_evidence_warn_threshold.py` line 39 to `lambda projection, **kw: projection + "\n"` so `view status` forwarding keyword arguments does not raise `TypeError`.

Scope out:
- Eliminating duplicate `content[0].text` JSON in app-only MCP tools (`mcp-app-dedup-payload`).
- Dashboard UI Settings selectors and inline "Show more" / "Show all" buttons (`dashboard-history-controls`). Neither `clutch/ui/app.js` nor `vscode-clutchwork/` calls `all_merged` or `--all-merged` (both call `clutch_app_snapshot` / `view snapshot` with no history flags), so no caller outside the fence breaks.
- Rewriting `tests/integration/test_snapshot_merged_cap.py` onto in-memory fakes or removing its `disk_io_skip` marker.
- Special-casing the `render` call in `clutch/__main__.py` to omit keyword arguments at their defaults (a dual path).
- Any changes to `vscode-clutchwork/`.

## Scope fence
- clutch/config.py
- clutch/observe.py
- clutch/status.py
- clutch/__main__.py
- clutch/mcp.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- tests/unit/test_history_limits.py
- tests/unit/test_main_view_group.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_snapshot_single_flight.py
- tests/unit/test_mcp_app_dedup_payload.py
- tests/regression/mcp_app_dedup_payload.py
- tests/unit/test_status_short.py
- tests/unit/test_evidence_warn_threshold.py
- tests/integration/test_snapshot_merged_cap.py

## Acceptance criteria
1. `./dev.py test tests/unit/test_history_limits.py` passes and proves that `load_config` defaults `snapshot_merged_limit`, `snapshot_resolved_box_limit`, and `snapshot_steps_limit` to `20`, accepts `0`, and raises `ConfigError` on `-1` (rather than defaulting to `100` or refusing `0`).
2. `./dev.py test tests/unit/test_history_limits.py` proves that `observe.snapshot` independently caps `merged` rows, resolved `box` rows, and `steps` at `0`, a positive integer `N`, or unlimited (`None`), always includes all pending/reopened `box` items even when `resolved_box_limit=0`, reads all engine-log steps when `steps_limit=None`, and emits accurate `history` (`shown`, `total`, `limit`) for all three lists.
3. `./dev.py test tests/unit/test_history_limits.py` proves that `status.render` defaults to at most `20` resolved Suggestion Box rows while keeping all pending rows, appends `; showing <shown> resolved` only when `not short` and truncated, expands to all with `resolved_box_limit=None`, omits resolved rows with `0`, and that `clutch_status` bounds `merged` and resolved `box` in `structuredContent` (defaulting to `20` each, unlimited when `"all"`, and always forcing `0` merged stems and `0` resolved box rows in both text and `structuredContent` when `short=True` even if explicit limits such as `resolved_box_limit=5` are passed, with `tombstones` and `scorecard` omitted and the `short=True` header unchanged).
4. `./dev.py test tests/unit/test_history_limits.py tests/unit/test_main_view_group.py` proves that `clutch view snapshot` accepts `--merged-limit`, `--resolved-box-limit`, `--steps-limit` (`0`, integer, or `all`), refuses `--all-merged` and negative/invalid values with exit 2, and `clutch view status` accepts `--resolved-box-limit` (`0`, integer, or `all`) and refuses invalid values with exit 2.
5. `./dev.py test tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_status_short.py tests/unit/test_evidence_warn_threshold.py tests/unit/test_main_help.py tests/unit/test_help.py` exits 0, proving MCP validation, single-flight keying per limit tuple, the dedup-payload config fixture carrying the new limit fields, the `view status` render stub accepting forwarded keyword arguments, CLI help, and extension help links remain valid.
6. `./dev.py test tests/unit/test_history_limits.py` proves end-to-end CLI snapshot capping through `main` (default cap of `20` merged rows and `--merged-limit all` expansion to every merged row), and `./dev.py test tests/integration/test_snapshot_merged_cap.py` exits 0 with its forced assertions updated to the new defaults and flags (the file stays under its existing `disk_io_skip` marker, so the unit test is the running proof).

## Verification
```
./dev.py test tests/unit/test_history_limits.py tests/unit/test_main_view_group.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_status_short.py tests/unit/test_evidence_warn_threshold.py tests/unit/test_main_help.py tests/unit/test_help.py tests/integration/test_snapshot_merged_cap.py
```

## Definition of rejected
- Any pending/reopened Suggestion Box item is dropped by `resolved_box_limit`.
- `clutch_status(short=True)` still includes unbounded `merged`, resolved `box`, `tombstones`, or `scorecard` in `structuredContent`.
- `--all-merged` or `all_merged` is kept as a parallel dual-path alias instead of replaced in place.
- `steps_limit=None` still truncates at 4000 engine log lines or `STEPS = 40`.
- Docs (`docs/how-clutch-works.md`, `clutch/docs/host-running.md`, `clutch/docs/host-contract.md`) or CLI help still describe the old default `100` or `--all-merged`.
- A config fixture in `tests/unit/test_mcp_app_dedup_payload.py` or `tests/regression/mcp_app_dedup_payload.py` still lacks `snapshot_resolved_box_limit` or `snapshot_steps_limit`.
- `clutch/__main__.py` special-cases the `view status` `render` call to skip keyword arguments at their defaults instead of updating the test stub.

## Time budget
- expected: 20m
- stuck: 40m
- reason: Touches config, observe, status, CLI, MCP, docs, and nine existing test files as one atomic rename of the snapshot/status history contract (no dual-path code).