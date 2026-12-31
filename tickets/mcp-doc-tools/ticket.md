---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- doc-fold-apply
- doc-draft
- dashboard-workspace-impromptu-views

## Context
- docs/document-agent/plan.md#Status
- docs/document-agent/plan.md#2. Doc sets: one canonical document and its derived versions
- docs/document-agent/plan.md#10. Plugin surface (evaluation)
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer
- clutch/mcp.py::_error
- clutch/observe.py::snapshot
- clutch/observe.py::workspace_only_snapshot
- clutch/help.py::TOPICS
- clutch/docs_agent/docset.py::status_report
- clutch/docs_agent/docset.py::docset_status
- clutch/docs_agent/facets.py::list_facets
- clutch/docs_agent/review.py::run_doc_review
- clutch/docs_agent/review.py::render_report_markdown
- clutch/docs_agent/derive.py::derive_document
- clutch/docs_agent/derive.py::derive_stale_documents
- clutch/docs_agent/fold.py::fold_derived
- clutch/docs_agent/fold.py::apply_review_report
- clutch/docs_agent/fold.py::accept_proposal
- clutch/docs_agent/fold.py::reject_proposal
- clutch/docs_agent/render.py::render_document
- tests/integration/test_dashboard_workspace_views.py
- tests/mcp_app_dashboard_workspace.js

## On-demand
- clutch/ui/app.js
- clutch/ui/dashboard.css
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_app_dashboard.py
- tests/integration/conftest.py

## Goal / Why
Deliver release `0.9.0` roadmap row 245 (`mcp-doc-tools`, `docs/document-agent/plan.md` §11 / replacing row 85): expose five `clutch_doc_*` MCP tools (`clutch_doc_status`, `clutch_doc_review`, `clutch_doc_derive`, `clutch_doc_fold`, `clutch_doc_render`) in `clutch/mcp.py`, project Python-owned docset status and facet choices into dashboard snapshots in `clutch/observe.py`, and render a thin-wrapper Documents panel in the MCP App dashboard (`clutch/ui/app.js`, `clutch/ui/dashboard.css`) with controls for docset status, review, derive, fold (propose/accept/reject), and render.

Today all document-agent operations (`clutch/docs_agent/`) are reachable only through the CLI (`clutch doc ...`), and neither MCP clients nor the MCP App dashboard can inspect docset staleness/divergence or trigger docset status, review, derive, fold, or render actions. Exposing them over MCP and the MCP App dashboard completes the document-agent operator surface without duplicating any engine logic in JavaScript.

## Boundary contract
### Document MCP tools (`clutch/mcp.py`)
- disposition: extend
- owner: clutch/mcp.py
- consumers: MCP clients (model and MCP App dashboard `clutch/ui/app.js`), unit and integration tests
- observable change: Add five Pydantic request models (`DocStatus`, `DocReview`, `DocDerive`, `DocFold`, `DocRender`, all subclassing `Repo` with `extra="forbid"`) and register five tools in `clutch/mcp.py::TOOLS` with `visibility=("model", "app")` (bringing `TOOLS` from 38 to 43): `clutch_doc_status` (`paths`, `workspace`, `project`, calling `clutch.docs_agent.docset.status_report` without requiring `tickets/` or `config.yaml`), `clutch_doc_review` (`lens`, `path`, `params`, `panel`, running `run_doc_review` through an injectable `doc_driver_runner` seam and returning `{"report": <DocReviewReport>, "markdown": <render_report_markdown>}`), `clutch_doc_derive` (`docset`, `type`, `audience`, `tone`, `out`, `examples`, `stale`, `discard_edits`, validating `--stale` exclusivity and running `derive_stale_documents` or `derive_document` through `doc_driver_runner`), `clutch_doc_fold` (`action: Literal["fold", "apply", "accept", "reject"]`, `path`, `base`, `docset`, `patch`, running `accept_proposal`/`reject_proposal` mechanically and `fold_derived`/`apply_review_report` through `doc_driver_runner`), and `clutch_doc_render` (`input`, `format`, `theme`, `out`, `workspace`, running `render_document` mechanically with `self.exec_factory()`). All `DocsetError`, `DocReviewError`, `DocDeriveError`, `DocFoldError`, `RenderError`, `FacetError`, and `WorkspaceError` exceptions map to structured `runner.Refusal` payloads (`isError: True` with `code`, `message`, `paved_road`). Add optional `doc_driver_runner` parameter to `ClutchMCPServer.__init__` defaulting to the production `build_control` + `_preflighted_llm` + `Driver.from_config` async helper.
- compatibility: All 38 existing tools, `clutch_app_ui_state` section keys, and existing `ClutchMCPServer` constructor call sites remain backward-compatible (`doc_driver_runner` defaults to `None`). Exact tool-catalog assertions in `tests/unit/test_mcp_tools.py` and `tests/unit/test_mcp_app_dashboard.py` are updated in the same change.
- acceptance: All five `clutch_doc_*` tools appear in `tools/list` with `visibility: ["model", "app"]`, execute their success and refusal paths cleanly via `tools/call`, run mechanical actions (`clutch_doc_status`, `clutch_doc_render`, `clutch_doc_fold` `accept`/`reject`) without invoking `doc_driver_runner`, pass updated `tests/unit/test_mcp_tools.py` and `tests/unit/test_mcp_app_dashboard.py`, pass `tests/unit/test_mcp_surface_contract.py` unchanged (its visibility rule dynamically maps non-`clutch_app_*` tools to `["model", "app"]`), and pass new `tests/unit/test_mcp_doc_tools.py`.
- tests: `tests/unit/test_mcp_doc_tools.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/unit/test_mcp_surface_contract.py`, `tests/integration/test_mcp_doc_tools.py`
- post-merge source of truth: `clutch/mcp.py`

### Python-owned docset snapshot projection (`clutch/observe.py`) and help (`clutch/help.py`)
- disposition: extend
- owner: clutch/observe.py, clutch/help.py
- consumers: `clutch/mcp.py`, `clutch/ui/app.js`, unit and integration tests
- observable change: Add `docsets_snapshot(root: Path, *, workspace_dir: Path | None = None, project: str | None = None, specs_dir: Path | None = None) -> dict` in `clutch/observe.py` that discovers docsets via `clutch.docs_agent.docset.discover_docsets` / `docset_status` (recording per-manifest errors without crashing the snapshot if a manifest is malformed), precomputes display fields (`scope`, `docsetDir`, `manifestPath`, `canonicalPath`, `canonicalRel`, `sectionCount`, `hasStale`, `derived` items with `path`, `fullPath`, `state`, `staleSections`, `canFold`, `facets`, `fidelity`, `renderArtifacts` with `path`, `fullPath`, `kind`, `state`, and `counts`), and attaches closed facet choices from `clutch.docs_agent.facets.list_facets` (`reviewLenses`, `renderFormats`, `renderThemes`, `themeFormats: ["html", "pdf"]`) plus `help: {"docsets": "doc.docsets"}`. Include `"docsets": docsets_snapshot(ctx.root)` in `observe.snapshot(ctx, ...)` and optional `docsets: dict | None = None` in `observe.workspace_only_snapshot(...)`. Register `doc.docsets` in `clutch/help.py::TOPICS` linking to `docs/how-clutch-works.md` heading `15. Documents`.
- compatibility: `observe.snapshot(...)` and `observe.workspace_only_snapshot(...)` keep all existing keys and signatures intact; legacy callers and unit tests mocking `observe.snapshot` are unaffected. `clutch/help.py` additions are purely additive.
- acceptance: `docsets_snapshot` computes `hasStale`, `canFold`, `counts`, `reviewLenses`, `renderFormats`, and `renderThemes` in Python (returning empty `items` when no `docs/*/docset.yaml` exists and surfacing malformed manifests cleanly without raising), `doc.docsets` resolves in `tests/unit/test_help.py` and `tests/integration/test_help.py` (both passing unchanged because they check subset coverage and heading resolution against `TOPICS`), and `observe.snapshot` includes `"docsets"`.
- tests: `tests/unit/test_mcp_doc_tools.py`, `tests/unit/test_help.py`, `tests/integration/test_help.py`, `tests/integration/test_mcp_doc_tools.py`
- post-merge source of truth: `clutch/observe.py`, `clutch/help.py`

### Thin-wrapper dashboard Documents panel (`clutch/ui/app.js`, `clutch/ui/dashboard.css`)
- disposition: extend
- owner: clutch/ui/app.js, clutch/ui/dashboard.css
- consumers: MCP App host (`ui://clutch/dashboard.html` built via `dev.build_ui_bundle`), `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_mcp_doc_tools.py`
- observable change: Render a collapsible `<details class="docs-panel" open>` (without `data-section` so the 7 sidebar sections stay intact; hidden when `!snap?.docsets?.items?.length`) displaying each docset from `snap.docsets.items` with status summary, Refresh Status (`clutch_doc_status`), Review (`clutch_doc_review` with lens `<select>` populated from `snap.docsets.reviewLenses`), Derive Stale (`clutch_doc_derive` with `{docset, stale: true}` enabled when `item.hasStale`), Render (`clutch_doc_render` with format `<select>` from `snap.docsets.renderFormats` and theme `<select>` from `snap.docsets.renderThemes`), per-derived-doc Fold (`clutch_doc_fold` with `{action: "fold", path}` rendered when `derived.canFold`), and Accept / Reject proposal buttons (`clutch_doc_fold` with `action: "accept"` / `"reject"`) when a fold produces a `proposal_path`. Add matching CSS classes in `clutch/ui/dashboard.css`.
- compatibility: When `snap.docsets` is absent or empty, `docsPanel.hidden = true` and all existing dashboard Node harnesses (`tests/mcp_app_dashboard*.js`) behave identically. JavaScript never filters, sorts, derives states, or hardcodes facet/lens names. `clutch/ui/dashboard.html` is gitignored and never staged; integration tests build it into `tmp_path` via `dev.build_ui_bundle`.
- acceptance: Built bundle renders the Documents panel from a real `clutch_app_snapshot`, hides it when `docsets` is absent/empty, dispatches all five `clutch_doc_*` tools with expected arguments, renders Accept/Reject proposal buttons after a fold, and passes all existing dashboard harnesses.
- tests: `tests/mcp_app_dashboard_docs.js`, `tests/integration/test_mcp_doc_tools.py`, `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_mcp_app_dashboard_history.py`
- post-merge source of truth: `clutch/ui/app.js`, `clutch/ui/dashboard.css`

### Operator documentation (`docs/how-clutch-works.md`, `clutch/docs/host-running.md`) and real-I/O test allowlist (`tests/integration/conftest.py`)
- disposition: extend
- owner: docs/how-clutch-works.md, clutch/docs/host-running.md, tests/integration/conftest.py
- consumers: operators, `tests/unit/test_host_running.py`, `tests/integration/test_help.py`, `tests/integration/conftest.py` I/O guard
- observable change: Document the five `clutch_doc_*` MCP tools and dashboard Documents panel in `docs/how-clutch-works.md` (`## 2.1 Verbs` `mcp serve` row and `## 15. Documents`) and update the `mcp serve` description in `clutch/docs/host-running.md` (preserving the exact two-token `mcp serve` key). Add `"test_mcp_doc_tools.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: No CLI verbs or verb-table keys change (`test_host_running.py` and `test_help.py` pass); existing `REAL_IO_TESTS` entries remain unchanged.
- acceptance: `test_host_running.py`, `test_help.py`, `test_disk_io_skip_list.py`, and `test_mcp_doc_tools.py` pass.
- tests: `tests/unit/test_host_running.py`, `tests/integration/test_help.py`, `tests/integration/test_disk_io_skip_list.py`, `tests/integration/test_mcp_doc_tools.py`
- post-merge source of truth: `docs/how-clutch-works.md`, `clutch/docs/host-running.md`, `tests/integration/conftest.py`

## Scope in / Scope out
### Scope in
- `clutch/help.py`:
  - Add `_add("doc", {"docsets": "Shows document sets, derived drift states, and actions for status, review, derive, fold, and render."}, "15. Documents")` (linking to `docs/how-clutch-works.md#15-documents`).
- `clutch/observe.py`:
  - Add `docsets_snapshot(root: Path, *, workspace_dir: Path | None = None, project: str | None = None, specs_dir: Path | None = None) -> dict`:
    - Uses `discover_docsets` and `docset_status` from `clutch.docs_agent.docset`, catching `DocsetError` per manifest to emit an item with `error: str(exc)` rather than failing the whole snapshot, and returning empty `items: []` when no `docset.yaml` exists.
    - Uses `list_facets` from `clutch.docs_agent.facets` (passing `specs_dir=specs_dir`) to populate `reviewLenses` (sorted review lens tags), `renderFormats` (format tags), `renderThemes` (theme tags), and `themeFormats: ["html", "pdf"]`.
    - For each valid docset, computes `scope`, `docsetDir`, `manifestPath`, `canonicalPath` (absolute path to canonical doc), `canonicalRel` (relative to `root` when under `root`, else `canonicalPath`), `sectionCount`, `hasStale` (True iff any derived entry has `state in ("stale", "stale+diverged")`), `derived` (each entry with `path`, `fullPath`, `state`, `staleSections`, `canFold: state in ("diverged", "stale+diverged")`, `facets`, `fidelity`), `renderArtifacts` (each entry with `path`, `fullPath`, `kind`, `state`), and `counts` (`derived`, `stale`, `diverged`, `missing`, `drifted`).
    - Computes top-level `counts` (`docsets`, `stale`, `diverged`, `drifted`) and `help: {"docsets": "doc.docsets"}`.
  - Include `"docsets": docsets_snapshot(ctx.root)` in `snapshot(ctx, ...)`.
  - Add optional `docsets: dict | None = None` to `workspace_only_snapshot(...)`, including `"docsets": docsets` when not `None`.
- `clutch/mcp.py`:
  - Add request models subclassing `Repo`: `DocStatus`, `DocReview`, `DocDerive`, `DocFold`, `DocRender`.
  - Register `"clutch_doc_status"`, `"clutch_doc_review"`, `"clutch_doc_derive"`, `"clutch_doc_fold"`, `"clutch_doc_render"` in `TOOLS` with `ToolSpec(<Model>, ("model", "app"))`.
  - Add optional `doc_driver_runner=None` parameter to `ClutchMCPServer.__init__` and a helper `_run_doc_driver(self, checkout, fn)` that invokes `self.doc_driver_runner(checkout, fn)` when provided, or otherwise builds a `Driver` via `build_control(checkout).providers`, `_preflighted_llm`, and `Driver.from_config(...)` (closing the provider session in `finally`, matching `clutch/__main__.py::handle_doc_model`).
  - Add a helper `_doc_cwd(self, repo: str | None) -> Path` for mechanical doc tools (`clutch_doc_status`, `clutch_doc_render`, `clutch_doc_fold` `accept`/`reject`): if `repo` is provided, rejects blank or non-directory paths with `runner.Refusal(..., code="invalid_repo")`; if `repo is None`, uses `self.default_repo() or self.cwd`.
  - Implement handlers in `call_tool`:
    - `clutch_doc_status`: resolves `cwd = self._doc_cwd(args.repo)`, optional `workspace_dir` from `args.workspace or default_workspace_dir(self.env)`, calls `status_report(cwd=cwd, paths=[cwd / p for p in args.paths] if args.paths else None, workspace_dir=cwd / ws if ws else None, project=args.project)`, mapping `DocsetError` / `WorkspaceError` to `runner.Refusal(..., code="doc_status_error")`.
    - `clutch_doc_review`: calls `self.checkout(args.repo)`, resolves `target = checkout.repo / args.path`, reads UTF-8 bytes (refusing missing/unreadable file with `code="doc_review_error"`), runs `run_doc_review(driver, args.lens, target.name, text, params=args.params, panel_count=args.panel)` through `_run_doc_driver`, and returns `{"report": report, "markdown": render_report_markdown(report)}`, mapping `DocReviewError` / `FacetError` to `code="doc_review_error"`.
    - `clutch_doc_derive`: validates `stale` vs `type`/`audience`/`out` (refusing invalid combinations with `code="invalid_arguments"`), calls `self.checkout(args.repo)`, resolves `commit` via `checkout.git.rev_parse(checkout.repo, "HEAD")` (catching `GitError` -> `None`), runs `derive_stale_documents` or `derive_document` through `_run_doc_driver`, mapping `DocDeriveError` / `DocsetError` / `FacetError` to `code="doc_derive_error"`.
    - `clutch_doc_fold`: refuses `args.patch is not None and args.action != "accept"` with `code="invalid_arguments"`. For `accept`/`reject`, uses `cwd = self._doc_cwd(args.repo)` and calls `accept_proposal` / `reject_proposal` directly without calling `self.checkout` or `_run_doc_driver`. For `fold`/`apply`, calls `self.checkout(args.repo)`, validates optional `args.base` against `CONDUCT_FILE_BASENAMES` and `"reviews"` path segments (matching `clutch/__main__.py`), and runs `fold_derived` or `apply_review_report` through `_run_doc_driver`. Maps `DocFoldError` / `DocsetError` to `code="doc_fold_error"`.
    - `clutch_doc_render`: uses `cwd = self._doc_cwd(args.repo)`, loads optional `workspace.yaml` `documents` config when `args.workspace` or `(ws / "workspace.yaml").exists()`, calls `asyncio.run(render_document(cwd / args.input, fmt=args.format, theme=args.theme, output_path=cwd / args.out if args.out else None, documents=documents, workspace_dir=ws_path, exec_=self.exec_factory(), cwd=cwd, env=...))`, mapping `RenderError` / `WorkspaceError` to `code="doc_render_error"`.
  - In workspace-only `clutch_snapshot` / `clutch_app_snapshot`, pass `docsets=observe.docsets_snapshot(self.cwd, workspace_dir=ws_dir, project=args.project)` when a workspace directory is configured via `default_workspace_dir(self.env)` (so pure-v2 workspaces also surface their docsets).
- `clutch/ui/app.js` and `clutch/ui/dashboard.css`:
  - Add `<details class="docs-panel" open>` mounted between `workspacePanel` and `...Object.values(sections)` (no `data-section` attribute; hidden when `!snap?.docsets?.items?.length`).
  - Render `renderDocs()` reading only `snap.docsets`:
    - Summary with `"Documents"` and counts from `snap.docsets.counts`, title from `snap.help?.[snap.docsets.help?.docsets]?.text`.
    - Per docset card (`.docset-card`): canonical label (`scope ? `${scope}: ${canonicalRel}` : canonicalRel`, clickable via `openFile`), error display if `item.error`, Refresh Status button calling `clutch_doc_status` with `{paths: [item.manifestPath]}` and updating notice/refreshing, Review `<select class="doc-lens-select">` from `snap.docsets.reviewLenses` + Review button calling `clutch_doc_review` with `{lens, path: item.canonicalPath}` and showing verdict/summary, Derive Stale button (disabled unless `item.hasStale`) calling `clutch_doc_derive` with `{docset: item.manifestPath, stale: true}` and refreshing, Render format `<select class="doc-format-select">` from `snap.docsets.renderFormats` + theme `<select class="doc-theme-select">` from `snap.docsets.renderThemes` (disabled when selected format is not in `snap.docsets.themeFormats`) + Render button calling `clutch_doc_render` with `{input: item.canonicalPath, format, ...(usesTheme ? {theme} : {})}`.
    - Derived rows (`.doc-derived-row`): path, state badge (`.doc-state-badge`), and when `derived.canFold` is true, Fold button calling `clutch_doc_fold` with `{action: "fold", path: derived.fullPath}`, storing the returned `proposal_path` in UI state and rendering Accept (`{action: "accept", path: proposal_path}`) and Reject (`{action: "reject", path: proposal_path}`) buttons in `.doc-proposal-actions` that clear the proposal and refresh on completion.
    - Render artifact rows showing `path` and `state`.
  - Add CSS rules in `clutch/ui/dashboard.css` for `.docs-panel`, `.docset-card`, `.docset-controls`, `.doc-derived-row`, `.doc-state-badge`, `.doc-proposal-actions`.
- `docs/how-clutch-works.md` and `clutch/docs/host-running.md`:
  - Update `docs/how-clutch-works.md` (`## 2.1 Verbs` `mcp serve` row and `## 15. Documents`) to document `clutch_doc_status`, `clutch_doc_review`, `clutch_doc_derive`, `clutch_doc_fold`, `clutch_doc_render`, and the MCP App dashboard Documents panel.
  - Update `clutch/docs/host-running.md` `mcp serve` row description to mention `clutch_doc_*` document tools without altering any verb key in column 1.
  - Do not manually edit `<!-- clutch:meta ... -->` headers (engine-owned by `clutch/meta.py`).
- `tests/unit/test_mcp_tools.py`:
  - Add `"clutch_doc_status"`, `"clutch_doc_review"`, `"clutch_doc_derive"`, `"clutch_doc_fold"`, `"clutch_doc_render"` to the expected tool set in `test_schemas_and_prompts`.
- `tests/unit/test_mcp_app_dashboard.py`:
  - Update `assert len(catalog) == 38` to `assert len(catalog) == 43` in `test_dashboard_tools`.
- `tests/integration/conftest.py`:
  - Add `"test_mcp_doc_tools.py"` to `REAL_IO_TESTS` (and nothing else).
- `tests/unit/test_mcp_doc_tools.py`:
  - New unit test module (using `tmp_path` fixtures and in-memory fakes only; zero subprocesses, network connections, or writes outside `tmp_path`; packaged specs/themes under `clutch/` may be read through `clutch`'s default package loaders or overridden under `tmp_path`):
    - `test_doc_tools_in_catalog_and_visibility`
    - `test_clutch_doc_status_discovers_docsets_and_refuses_missing_path`
    - `test_clutch_doc_review_uses_driver_seam_and_maps_errors`
    - `test_clutch_doc_derive_single_stale_and_validation_refusals`
    - `test_clutch_doc_fold_actions_and_mechanical_accept_reject`
    - `test_clutch_doc_render_html_markdown_and_pdf_refusal`
    - `test_observe_docsets_snapshot_states_facets_and_malformed_manifest`
- `tests/mcp_app_dashboard_docs.js` and `tests/integration/test_mcp_doc_tools.py`:
  - Integration test building the dashboard bundle into `tmp_path / "dashboard.html"` via `dev.build_ui_bundle`, generating a real `clutch_app_snapshot` from a `tmp_path` repo with a docset containing `stale` and `diverged` derived docs, verifying end-to-end `clutch_doc_status`, `clutch_doc_render`, and `clutch_doc_fold` (`accept`/`reject`), and running `node tests/mcp_app_dashboard_docs.js <bundle>` to exercise all Documents panel controls and empty-state hiding.

### Scope out
- Staging, fencing, or committing `clutch/ui/dashboard.html` (gitignored build artifact; built into `tmp_path` in tests).
- Editing `vscode-clutchwork/` (row 85 is replaced by these MCP tools and MCP App dashboard controls).
- Adding CLI subcommands under `clutch doc` (already delivered by rows 75–84).
- Editing `<!-- clutch:meta ... -->` headers (engine-owned by `clutch/meta.py`).
- Modifying `test-gate.toml` or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/mcp.py
- clutch/observe.py
- clutch/help.py
- clutch/ui/app.js
- clutch/ui/dashboard.css
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_doc_tools.py
- tests/integration/conftest.py
- tests/integration/test_mcp_doc_tools.py
- tests/mcp_app_dashboard_docs.js

## Acceptance criteria
1. `tools/list` exposes all five `clutch_doc_*` tools (`clutch_doc_status`, `clutch_doc_review`, `clutch_doc_derive`, `clutch_doc_fold`, `clutch_doc_render`) with `visibility: ["model", "app"]` and total tool count 43 (not omitting any tool or marking them app-only), checked by `./dev.py test tests/unit/test_mcp_doc_tools.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_surface_contract.py`.
2. `clutch_doc_status` returns discovered docset status reports (including `current`, `stale`, `diverged` states) without requiring `config.yaml` or `tickets/`, and returns `isError: True` with `code="doc_status_error"` (not an unhandled exception) for a missing path; `clutch_doc_render` renders Markdown to HTML with theme CSS and inline Markdown content without invoking `doc_driver_runner`, and returns `code="doc_render_error"` when `format="pdf"` has no configured PDF argv or `format="markdown"` is given a theme, checked by `./dev.py test tests/unit/test_mcp_doc_tools.py`.
3. `clutch_doc_review`, `clutch_doc_derive`, and `clutch_doc_fold` (`fold` and `apply`) invoke `clutch/docs_agent/{review,derive,fold}.py` through `ClutchMCPServer`'s injectable `doc_driver_runner` seam, refuse invalid argument combinations (`stale=True` with `type`/`audience`/`out`, missing `type`/`audience` when `stale=False`, `patch` with non-`accept` action, or conduct/`reviews/` `base` paths) with structured `isError: True` refusals rather than executing a model call, and `clutch_doc_fold` `accept`/`reject` run mechanically without invoking `doc_driver_runner` or requiring `config.yaml`, checked by `./dev.py test tests/unit/test_mcp_doc_tools.py`.
4. `clutch/observe.py::docsets_snapshot` computes `items`, `counts`, `hasStale`, `canFold`, `reviewLenses`, `renderFormats`, `renderThemes`, and `themeFormats` in Python (returning `items == []` when no docsets exist and recording an `error` field rather than raising on a malformed `docset.yaml`), `observe.snapshot` includes `"docsets"`, and `clutch/help.py::TOPICS["doc.docsets"]` resolves cleanly against `docs/how-clutch-works.md#15-documents`, checked by `./dev.py test tests/unit/test_mcp_doc_tools.py tests/unit/test_help.py tests/integration/test_help.py`.
5. Built dashboard bundle (built into `tmp_path` via `dev.build_ui_bundle`, never touching `clutch/ui/dashboard.html`) renders `<details class="docs-panel">` from a real `clutch_app_snapshot`, populates lens/format/theme selects from `snap.docsets`, dispatches `clutch_doc_status`, `clutch_doc_review`, `clutch_doc_derive`, `clutch_doc_render`, and `clutch_doc_fold` (`fold`, `accept`, `reject`), hides the panel when `snap.docsets` is absent or empty, and passes all existing dashboard harnesses and CLI/doc checks (`test_mcp_app_dashboard.py`, `test_mcp_app_dashboard_history.py`, `test_dashboard_workspace_views.py`, `test_host_running.py`, `test_disk_io_skip_list.py`), checked by `./dev.py test tests/integration/test_mcp_doc_tools.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py tests/integration/test_dashboard_workspace_views.py tests/integration/test_disk_io_skip_list.py tests/unit/test_host_running.py`.
6. Zero `dev.py` mentions appear under `clutch/`, and unit coverage on `clutch/mcp.py` and `clutch/help.py` across the MCP and help unit suites stays at or above 90%, checked by `./dev.py test tests/unit/test_mcp_doc_tools.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_app_dedup_payload.py tests/unit/test_mcp_atomic_state_writes.py tests/unit/test_mcp_auto_project.py tests/unit/test_mcp_cli_service_client.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_mcp_index_query.py tests/unit/test_mcp_protocol.py tests/unit/test_mcp_recent_repos.py tests/unit/test_mcp_repo_resolution.py tests/unit/test_mcp_snapshot_single_flight.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_triage_retro_detached.py tests/unit/test_mcp_ui_state_and_config.py tests/unit/test_mcp_ui_state_history_limits.py tests/unit/test_dashboard_workspace_views.py tests/unit/test_help.py --cov=clutch.mcp --cov=clutch.help --cov-branch --cov-fail-under=90` and `./dev.py test tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_mcp_doc_tools.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_surface_contract.py tests/unit/test_help.py tests/unit/test_host_running.py tests/unit/test_mcp_ui_state_and_config.py
./dev.py test tests/integration/test_mcp_doc_tools.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py tests/integration/test_dashboard_workspace_views.py tests/integration/test_help.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- `clutch/ui/dashboard.html` is staged, modified, or added to the scope fence.
- JavaScript in `clutch/ui/app.js` hardcodes review lens names, render formats/themes, or docset drift state rules instead of drawing `snap.docsets` fields from Python.
- `clutch_doc_status`, `clutch_doc_render`, or `clutch_doc_fold` (`accept`/`reject`) requires `config.yaml` or invokes an LLM driver.
- `clutch_doc_fold` (`fold`/`apply`) modifies the canonical document directly instead of delegating to `clutch/docs_agent/fold.py`'s proposal flow.
- Any unit test in `tests/unit/test_mcp_doc_tools.py` reads or writes workspace files outside `tmp_path` (other than packaged specs/themes under `clutch/` loaded by default), spawns a real subprocess, or opens a real network connection, or any new test is added to the 7 hot test files.
- Any file outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m
