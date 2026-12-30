---
state: confirmed
source: human
priority: P1
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/workspace-mcp-plan.md#3.5
- docs/workspace-mcp-plan.md#3.8
- docs/document-agent/plan.md#1. Dimensions, triggers, and tag-named files
- docs/document-agent/type/plan.md
- clutch/specs/doc/facets/type/roadmap.md
- clutch/statedb.py::VALID_REVIEW_STATUSES
- clutch/statedb.py::_SCHEMA
- clutch/statedb.py::StateDB._save_rows
- clutch/statedb.py::StateDB.set_revision_review_status
- clutch/workspace.py::write_view
- clutch/workspace.py::check_digest
- clutch/service.py::ERROR_CODES
- clutch/service.py::ServiceDispatcher
- clutch/unified_serve.py::UnifiedServe.refresh_revision
- clutch/unified_serve.py::UnifiedServe._frontier
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer.call_tool
- clutch/index.py::_extract
- test-gate.toml
- tests/integration/conftest.py::REAL_IO_TESTS

## On-demand
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_roadmap_no_phase_gates.py

## Goal / Why
Deliver `docs/workspace-mcp-plan.md` Phase 5 (`docs/roadmap.md` row 242): ship `clutch/fold.py`, the minimal tag-keyed document facets and trigger (`clutch/specs/doc/facets/type/plan.md`, extended `clutch/specs/doc/facets/type/roadmap.md`, and `clutch/specs/doc/triggers/revise.md`), the explicit `clutch_roadmap_fold` MCP tool, and the `clutch roadmap fold` CLI subcommand so settled edits across one or more `<project>/docs/*.md` and `<workspace>/docs/*.md` files fold into project-routed `roadmap_rows` in `StateDB` with `doc_provenance` tracking, cross-project `Depends on` edges, atomic `<workspace>/roadmap.md` rendering, and `stale_plan` invalidation of affected authored-unrun tickets.

Today there is no bridge from settled multi-project design-document edits into `StateDB`'s `roadmap_rows` and `doc_provenance` tables: chat sessions would have to call `clutch_roadmap_row_upsert` one row at a time with no provenance hashes, no tag-keyed facet guidance, no project index lookup, and no automatic `stale_plan` invalidation when a plan section changes. Delivering `cross-project-roadmap-fold` finishes the doc-to-roadmap fold boundary and unblocks `mcp-vibe-instructions-and-bootstrap`, `doc-facet-registry`, and `docset-manifest`.

## Boundary contract
### Multi-project document fold engine and tag-keyed facets (`clutch/fold.py`, `clutch/specs/doc/`)
- disposition: create
- owner: clutch/fold.py
- consumers: `clutch/service.py::ServiceDispatcher` (`roadmap.fold` RPC), `clutch/mcp.py` (`clutch_roadmap_fold`), `clutch/__main__.py` (`clutch roadmap fold`), unit and E2E tests
- closest existing: `clutch/workspace.py` (owns `workspace.yaml` and one-way `roadmap.md`/`impromptu.md` rendering/parsing) and `clutch/index.py` (owns per-repo symbol/heading extraction and DuckDB index queries). Neither owns tag-keyed facet loading, multi-project document scope resolution, fold prompt/proposal synthesis, or provenance-diff computation.
- earning reason: Multiple production consumers (`ServiceDispatcher`, MCP `clutch_roadmap_fold`, CLI `clutch roadmap fold`) plus an independently tested synthesis/index seam (`synthesize_fn`, `specs_dir`, `connect`) and Phase 5 / `v2.1` document-agent boundary declared in `docs/workspace-mcp-plan.md` §3.8.
- observable change: Create `clutch/specs/doc/facets/type/plan.md` and `clutch/specs/doc/triggers/revise.md` (with `aliases: [fold]`), and extend `clutch/specs/doc/facets/type/roadmap.md` with multi-project workspace routing (`Project` column, `<project>:<stem>` references, `doc_provenance` tracing, preserving zero phase-gate blocks). In `clutch/fold.py`, expose `FoldError`, `FacetDoc`, `DocSection`, `FoldDoc`, `FoldRowProposal`, `FoldInput`, `load_facet(key, *, specs_dir=...)`, `load_trigger(key, *, specs_dir=...)` (fail-closed allowlist for `type/plan`, `type/roadmap`, `revise` / alias `fold`), `resolve_doc_scope(path, projects, workspace_dir)` (`.md` strictly under `<project>/docs/` or `<workspace>/docs/`), `extract_sections(path, text)`, `query_project_index(project_root, queries, *, limit=5, connect=duckdb.connect, index_path=None)` (read-only `<project_root>/.clutch/index.duckdb`), `build_fold_prompt(fold_input)`, `default_synthesize(fold_input)` (deterministic Markdown plan-table parser), and `fold_documents(*, db, paths, workspace_dir=None, dry_run=False, milestone=None, synthesize_fn=None, specs_dir=..., index_connect=duckdb.connect, request_id=None)`.
- compatibility: Purely additive module and doc spec files; `tests/integration/test_ask_queue_automation.py::test_roadmap_facet` continues to pass against `clutch/specs/doc/facets/type/roadmap.md`.
- acceptance: Unknown facet/trigger keys and out-of-scope doc paths fail closed with `FoldError`; valid `<project>/docs/*.md` and `<workspace>/docs/*.md` fold into project-routed `roadmap_rows` with `doc_provenance` hashes and cross-project `Depends on` edges; `dry_run=True` mutates zero rows and writes zero files.
- tests: `tests/unit/test_cross_project_roadmap_fold.py`, `tests/integration/test_cross_project_roadmap_fold_e2e.py`, `tests/integration/test_ask_queue_automation.py`
- post-merge source of truth: `clutch/fold.py`, `clutch/specs/doc/facets/type/plan.md`, `clutch/specs/doc/facets/type/roadmap.md`, `clutch/specs/doc/triggers/revise.md`

### Transactional roadmap fold, `doc_provenance`, and `stale_plan` state (`clutch/statedb.py`, `clutch/unified_serve.py`)
- disposition: extend
- owner: clutch/statedb.py, clutch/unified_serve.py
- consumers: `clutch/fold.py`, `clutch/service.py`, `clutch/unified_serve.py`, unit and E2E tests
- observable change: In `clutch/statedb.py`, add `"stale_plan"` to `VALID_REVIEW_STATUSES`, add `list_doc_provenance(self, *, row_id=None, doc_path=None) -> list[dict]`, and add transactional `apply_roadmap_fold(self, *, proposals, changed_sections, request_id=None) -> dict` under `self._mutation("roadmap.fold", request_id)` that preserves merged and in-flight rows untouched with original `row_id`s, upserts unsettled non-in-flight rows with stable `row_id`s and cross-project `row_dependencies`, replaces `doc_provenance` rows, and flags confirmed non-in-flight tickets whose source plan section changed or disappeared as `review_status = "stale_plan"`. In `clutch/unified_serve.py`, treat `"stale_plan"` alongside `"needs_refresh"` in `_frontier()` and `refresh_revision()` so `serve` refreshes stale-plan tickets before dispatch.
- compatibility: Additive status value and methods; DuckDB schema version stays `1` (`doc_provenance` table already exists in `_SCHEMA`); existing `tests/unit/test_statedb.py`, `tests/unit/test_statedb_serve_state.py`, and `tests/unit/test_unified_serve.py` remain unchanged and pass.
- acceptance: `apply_roadmap_fold` commits rows, `row_dependencies`, `doc_provenance`, and `stale_plan` updates atomically; merged and in-flight rows are never modified; `UnifiedServe.refresh_revision` re-reviews a `stale_plan` revision and approves it before dispatch.
- tests: `tests/unit/test_cross_project_roadmap_fold.py`, `tests/integration/test_cross_project_roadmap_fold_e2e.py`, `tests/unit/test_statedb.py`, `tests/unit/test_statedb_serve_state.py`, `tests/unit/test_unified_serve.py`
- post-merge source of truth: `clutch/statedb.py`, `clutch/unified_serve.py`

### Service RPC, MCP `clutch_roadmap_fold`, and CLI `clutch roadmap fold` (`clutch/service.py`, `clutch/mcp.py`, `clutch/__main__.py`)
- disposition: extend
- owner: clutch/service.py, clutch/mcp.py, clutch/__main__.py
- consumers: IDE chat agents calling `clutch_roadmap_fold`, operators running `clutch roadmap fold`, `ServiceClient`, CLI help and command docs, unit and E2E tests
- observable change: In `clutch/service.py`, add `"FOLD_ERROR"` to `ERROR_CODES`, map `FoldError` to `"FOLD_ERROR"`, add optional `fold_synthesizer=None` to `ServiceDispatcher.__init__`, register `"doc_provenance.list": db.list_doc_provenance`, and handle `"roadmap.fold"` by calling `fold_documents(...)` and atomically re-rendering `<workspace>/roadmap.md` via `write_view` on non-dry-run commits. In `clutch/mcp.py`, add `RoadmapFold`, register `"clutch_roadmap_fold"` in `TOOLS`, and route it to `"roadmap.fold"`. In `clutch/__main__.py`, add `fold` under `roadmap` (`paths`, `--workspace`, `--milestone`, `--dry-run`) and dispatch it early through `ServiceClient` without requiring `config.yaml`, updating `clutch/docs/host-running.md`, `README.md`, `docs/how-clutch-works.md`, `tests/unit/test_mcp_app_dashboard.py` (37 -> 38), `tests/unit/test_mcp_tools.py`, and the roadmap subcommand-set pin in `tests/unit/test_roadmap_no_phase_gates.py::test_roadmap_commands`.
- compatibility: Purely additive RPC method, MCP tool, and CLI subcommand; existing `roadmap status|author|merged` verbs and all 37 existing MCP tools remain unchanged.
- acceptance: `clutch_roadmap_fold` and `clutch roadmap fold` both invoke `"roadmap.fold"` over the service, return structured diff + render info, respect `--dry-run`, and return structured errors / exit 2 on `FoldError` or `ServiceError`; `test_mcp_app_dashboard.py`, `test_mcp_tools.py`, `test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_roadmap_no_phase_gates.py`, and `test_help.py` all pass.
- tests: `tests/unit/test_cross_project_roadmap_fold.py`, `tests/integration/test_cross_project_roadmap_fold_e2e.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/unit/test_roadmap_no_phase_gates.py`, `tests/integration/test_help.py`
- post-merge source of truth: `clutch/service.py`, `clutch/mcp.py`, `clutch/__main__.py`, `clutch/docs/host-running.md`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_cross_project_roadmap_fold_e2e.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries remain unchanged.
- acceptance: `tests/integration/test_cross_project_roadmap_fold_e2e.py` executes real DuckDB, Unix socket service, and `<workspace>/roadmap.md` I/O under `tmp_path`, and `tests/integration/test_disk_io_skip_list.py` passes unchanged.
- tests: `tests/integration/test_cross_project_roadmap_fold_e2e.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `tests/integration/conftest.py`

## Scope in / Scope out
In:
- `clutch/specs/doc/facets/type/plan.md`: create tag-keyed `type/plan` facet with YAML frontmatter (`facet: type/plan`, `version: "1.0"`, `summary`, `aliases: []`, `applies_to: [create, derive]`, `requires: []`) and concise plan-section guidance adapted from the plan-type design document in `## Context` (no `clutch:meta` header, no `dev.py` mention).
- `clutch/specs/doc/facets/type/roadmap.md`: add a concise `## Multi-project workspace routing` section documenting the 9-column workspace `roadmap.md` schema (`Project` column, `<project>:<stem>` cross-project `Depends on`/`Runs before`, `doc_provenance` section tracing, and preserving merged/in-flight rows and stable row numbers). Keep existing sections intact and never introduce ` ```gate `, ` ```start `, or `roadmap accept` (preserving `tests/integration/test_ask_queue_automation.py::test_roadmap_facet`).
- `clutch/specs/doc/triggers/revise.md`: create tag-keyed `revise` trigger with YAML frontmatter (`trigger: revise`, `version: "1.0"`, `summary`, `aliases: [fold]`, `applies_to: [doc_fold]`) describing explicit fold rules: map added/revised/deleted plan sections across 1+ `<project>/docs/` and `<workspace>/docs/` into project-routed ticket-sized roadmap rows with `doc_provenance` and cross-project `Depends on`, preserving merged/in-flight rows and stable row numbers.
- `clutch/fold.py`: create the multi-project doc-fold engine (never mentioning `dev.py`, >= 90% unit branch coverage):
  - Tag-keyed facet & trigger loader (`DEFAULT_DOC_SPECS_DIR = Path(__file__).parent / "specs" / "doc"`, closed registries `FACETS = {"type/plan": ..., "type/roadmap": ...}` and `TRIGGERS = {"revise": ...}` with `TRIGGER_ALIASES = {"fold": "revise"}`), `load_facet(key, *, specs_dir=DEFAULT_DOC_SPECS_DIR)` and `load_trigger(key, *, specs_dir=DEFAULT_DOC_SPECS_DIR)` refusing unknown keys fail-closed with `FoldError` naming the allowed keys.
  - `resolve_doc_scope(path, projects, workspace_dir)`: resolves each path to a real existing `.md` file strictly under `<project_root>/docs/` (project scope) or `<workspace_dir>/docs/` (workspace scope); refuses empty `paths`, missing files, non-`.md` files, and paths outside registered `<project>/docs/` and `<workspace>/docs/` with `FoldError`.
  - `extract_sections(path, text)`: uses `clutch.index._extract(str(path), text.encode("utf-8"))` to extract Markdown heading chunks and SHA-256 hashes (falling back to a single document-root section when a Markdown file has no `#` headings).
  - `query_project_index(project_root, queries, *, limit=5, connect=duckdb.connect, index_path=None)`: opens `<project_root>/.clutch/index.duckdb` read-only when present, scores chunks against query terms (using `fts_main_chunks.match_bm25` when available, else deterministic token-overlap scoring over `chunks JOIN files`), returns `[]` if missing or unreadable, and closes the connection in `finally`.
  - `build_fold_prompt(fold_input)`: renders the loaded `triggers/revise`, `type/plan`, and `type/roadmap` facets, resolved docs with section hashes, project index hits, registered project slugs, and current unsettled `roadmap_rows` + `impromptu_rows`.
  - `default_synthesize(fold_input)`: parses Markdown deliverable tables inside folded sections (supporting both workspace 9-column `| # | Project | Stem | Owner | Kind | P | Depends on | Runs before | Content |` / 8-column `| # | Project | Stem | ... |` tables and single-project plan tables like `| # | Stem | Phase | Kind | P | Depends on | ... |` where `Project` defaults to the owning project's slug when in project scope, refusing missing `Project` in workspace-scoped docs with `FoldError`), returning validated `FoldRowProposal` objects with `doc_provenance` (`doc_path`, `heading`, `content_hash`) and `milestone` (defaulting to `fold_input.milestone`, the table's `Phase` column / section heading, or `"default"`).
  - `fold_documents(*, db, paths, workspace_dir=None, dry_run=False, milestone=None, synthesize_fn=None, specs_dir=DEFAULT_DOC_SPECS_DIR, index_connect=duckdb.connect, request_id=None)`: validates `paths`, loads `triggers/revise`, `type/plan`, and `type/roadmap`, resolves doc scopes and sections, queries affected project indexes, builds `FoldInput`, calls `synthesize_fn(fold_input)` (defaulting to `default_synthesize`), validates every proposal (registered project slug, valid `kind`/`priority`, non-empty `stem`/`content`, cross-project `<project>:<stem>` references), and either returns a non-mutating dry-run diff (`dry_run=True`) or commits atomically via `db.apply_roadmap_fold(...)`.
- `clutch/statedb.py`:
  - Add `"stale_plan"` to `VALID_REVIEW_STATUSES`.
  - Add `list_doc_provenance(self, *, row_id=None, doc_path=None) -> list[dict]`.
  - Add `apply_roadmap_fold(self, *, proposals, changed_sections, request_id=None) -> dict` under `self._mutation("roadmap.fold", request_id)`:
    - Computes `in_flight_keys` (roadmap `(project_slug, stem)` whose ticket has an `attempts` row with `status == "running"`) and `merged_keys` (roadmap rows with `state in ("merged", "already_satisfied")`).
    - Skips proposals targeting merged or in-flight rows (recording them in `preserved_merged` / `preserved_in_flight` without altering those rows or their `row_id`s).
    - Upserts remaining proposals via `_save_rows("roadmap", ...)` (preserving stable `row_id`s for existing unsettled rows and assigning fresh `row_id`s for new rows, recording intra- and cross-project `row_dependencies`).
    - Replaces `doc_provenance` entries for each inserted/updated row with its folded `(doc_path, heading, content_hash)` entries.
    - Identifies confirmed, non-in-flight tickets (`state == "confirmed"`, no `running` attempt, current revision `review_status in ("approve", "needs_refresh")`) whose roadmap row was updated OR whose prior `doc_provenance` references a `doc_path` in `changed_sections` whose `heading` is missing or has a different `content_hash`, updates their current revision's `review_status = "stale_plan"`, and returns `stale_plan_tickets`, `inserted`, `updated`, `unchanged`, `preserved_merged`, `preserved_in_flight`, `rows`, and `provenance`.
  - Keep unit coverage >= 90%.
- `clutch/unified_serve.py`:
  - In `refresh_revision()`: change `if revision["review_status"] != "needs_refresh":` to `if revision["review_status"] not in ("needs_refresh", "stale_plan"):` so `stale_plan` revisions always re-lint/re-review/rework before dispatch.
  - In `_frontier()`: change `if revision["review_status"] in ("approve", "needs_refresh"):` to `if revision["review_status"] in ("approve", "needs_refresh", "stale_plan"):` so `stale_plan` tickets remain in `waiting` for refresh in `step()`.
  - Nothing else changes in `clutch/unified_serve.py`.
- `clutch/service.py`:
  - Import `FoldError`, `fold_documents` from `clutch.fold`.
  - Add `"FOLD_ERROR"` to `ERROR_CODES` and map `(FoldError, "FOLD_ERROR")` in `ServiceDispatcher.dispatch`.
  - Add optional `fold_synthesizer=None` to `ServiceDispatcher.__init__` and register `"doc_provenance.list": db.list_doc_provenance` in `self.methods`.
  - Handle `method == "roadmap.fold"` in `ServiceDispatcher.dispatch` via `_roadmap_fold(identity, *, paths, dry_run=False, workspace=None, milestone=None, request_id=None)`: resolve `workspace_dir` (validating it is outside registered projects if provided), call `fold_documents(db=self.db, paths=paths, workspace_dir=directory, dry_run=dry_run, milestone=milestone, synthesize_fn=self.fold_synthesizer, request_id=request_id or identity)`, and if `not dry_run and directory`: attach `result["render"] = write_view(directory, "roadmap", self.db.list_roadmap_rows())`.
  - Keep unit coverage >= 90%.
- `clutch/mcp.py`:
  - Add `RoadmapFold(BaseModel)` with `model_config = ConfigDict(extra="forbid")`, `paths: list[str] = Field(min_length=1)`, `dry_run: bool = False`, `workspace: str | None = None`, `milestone: str | None = None`.
  - Add `"clutch_roadmap_fold": ToolSpec(RoadmapFold, ("model", "app"))` to `TOOLS`.
  - Add `"clutch_roadmap_fold": "roadmap.fold"` to `methods` in `ClutchMCPServer.call_tool`.
  - Nothing else changes in `clutch/mcp.py`.
- `clutch/__main__.py`:
  - In `_parser()`: update the `roadmap` group `description` to list `fold` (`Subcommands: author, status, merged, fold.`) and add a `clutch roadmap fold docs/plan.md` example to its `epilog`; add subcommand `fold` via `_command(roadmap_sub, "fold", ...)` with positional `paths` (`nargs="+"`), `--workspace`, `--milestone`, `--dry-run`, and parseable `examples=["clutch roadmap fold docs/plan.md", "clutch roadmap fold --dry-run docs/plan.md"]`.
  - In `main(...)`: handle `args.verb == "roadmap" and args.roadmap_verb == "fold"` in the early service-dispatch block (alongside `service`, `project`, `self`, requiring zero checkout lock and zero `config.yaml`): resolve relative `args.paths` against `repo`, pass `workspace` (from `--workspace` or `default_workspace_dir(env)`), `milestone`, and `dry_run` to `service_client.call("roadmap.fold", params)`, print JSON to stdout and return `0`, or `_fail("roadmap fold", str(exc))` (exit 2) on `(ServiceError, WorkspaceError, OSError)`.
  - Never name `dev.py` in `clutch/__main__.py`.
- Command documentation updates (do not hand-edit `clutch:meta` headers; Check owns them via `clutch meta refresh`):
  - `clutch/docs/host-running.md`: update the `roadmap` verb row (line 62) to include `roadmap fold [--workspace DIR] [--milestone NAME] [--dry-run] PATH [PATH ...]` (exact match for `tests/unit/test_host_running.py::test_verb_table_matches_parser`, zero `dev.py` mentions).
  - `README.md`: mention `uv run clutch roadmap fold <path...>` (above `## Developing clutch`) and include `roadmap fold` in the MCP tools summary bullet.
  - `docs/how-clutch-works.md`: add a `roadmap fold [--workspace DIR] [--milestone NAME] [--dry-run] PATH [PATH ...]` row (`| ... | no | ... |`) in section `2.1 Verbs` next to `roadmap author`.
- Update existing pins on the MCP tool catalog and roadmap subcommand set:
  - `tests/unit/test_mcp_app_dashboard.py`: update `assert len(catalog) == 37` -> `38`.
  - `tests/unit/test_mcp_tools.py`: add `"clutch_roadmap_fold"` to the expected tool-name set in `test_schemas_and_prompts`.
  - `tests/unit/test_roadmap_no_phase_gates.py`: in `test_roadmap_commands` (line 29), change the expected set `{"author", "status", "merged"}` to `{"author", "status", "merged", "fold"}`. Nothing else changes in this file (its `clutch:meta` header is refreshed by Check, never by hand).
- Merge-order compatibility with unmerged/concurrent tickets:
  - `retire-host-core-and-file-intake-commit-lock` (confirmed, blocked): touches `clutch/__main__.py`, `clutch/mcp.py`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md` on disjoint lines (removing `CommitLock`/`commit.lock` imports/args and updating `meta refresh` / section 10.1 docs). Neither merge order breaks the other.
  - `dashboard-workspace-impromptu-views` (Phase 5 sibling, if authored concurrently): may also touch `clutch/mcp.py`, `tests/unit/test_mcp_app_dashboard.py`, `tests/unit/test_mcp_tools.py`, and `tests/integration/conftest.py`. If both add entries to `TOOLS` or `REAL_IO_TESTS`, whichever merges second adjusts `len(catalog)` and the expected tool-name set against current `main`.
- Create `tests/unit/test_cross_project_roadmap_fold.py` (using `tmp_path` and in-memory fakes only; zero repo file reads, zero subprocesses, zero sockets):
  - Tag-keyed facet & trigger loader (`specs_dir=tmp_path / "specs"`): loads `type/plan`, `type/roadmap`, `revise`, and alias `fold`; refuses unknown facet (`type/unknown`) and unknown trigger (`unknown`) with `FoldError` listing allowed keys.
  - Scope resolution: accepts `<proj-a>/docs/plan.md`, `<proj-b>/docs/spec.md`, and `<workspace>/docs/arch.md`; refuses missing file, non-`.md` file, empty `paths`, and out-of-scope file with `FoldError`.
  - Read-only project index query: returns matching selectors from a `tmp_path` DuckDB index without modifying it, and returns `[]` cleanly when the index file is absent or unreadable.
  - Fold synthesis, prompt building, and `dry_run=True`: verifies `build_fold_prompt` embeds the loaded facets, section hashes, index hits, and unsettled rows; verifies `default_synthesize` parses both project-scoped and workspace-scoped tables with cross-project `Depends on` (`proj-a:base-api`) and `doc_provenance`; verifies `dry_run=True` returns the diff preview while writing zero rows to `StateDB` and zero files to `<workspace>/roadmap.md`.
  - Transactional commit, preservation, and `stale_plan`: verifies `fold_documents` inserts new rows with `doc_provenance` and cross-project `row_dependencies`, preserves stable `row_id`s on update, preserves already-merged rows and in-flight rows (`attempts.status == "running"`) untouched, and flags confirmed non-in-flight tickets as `stale_plan` when a source plan section's hash changes OR its heading is deleted; verifies `UnifiedServe.refresh_revision` re-reviews a `stale_plan` ticket back to `approve` before dispatch.
  - Service RPC, MCP `clutch_roadmap_fold`, and CLI `clutch roadmap fold`: verifies `ServiceDispatcher.dispatch({"id": 1, "method": "roadmap.fold", ...})` commits and atomically renders `<workspace>/roadmap.md` (and returns `FOLD_ERROR` on invalid path); verifies `ClutchMCPServer.dispatch("tools/call", {"name": "clutch_roadmap_fold", ...})` routes to `"roadmap.fold"`; verifies `clutch.__main__.main(["roadmap", "fold", ...])` prints JSON and exits 0 on success and exits 2 on `ServiceError`.
- Create `tests/integration/test_cross_project_roadmap_fold_e2e.py` (real-I/O allowlisted, using `tmp_path`, never `/tmp`):
  - Verifies the shipped `clutch/specs/doc/facets/type/plan.md`, `clutch/specs/doc/facets/type/roadmap.md`, and `clutch/specs/doc/triggers/revise.md` load cleanly through default `load_facet` and `load_trigger("fold")`.
  - Starts a real `StateService` on a Unix socket under `tmp_path`, registers two projects (`proj-a`, `proj-b`) and a `<workspace>` directory outside both projects, populates a read-only `proj-a/.clutch/index.duckdb`, writes settled plan docs in `proj-a/docs/webhook-plan.md`, `proj-b/docs/ui-plan.md`, and `<workspace>/docs/cross-plan.md`.
  - Calls `clutch_roadmap_fold` via `ClutchMCPServer` -> `ServiceClient` -> `StateService`: verifies project-routed `roadmap_rows`, cross-project `Depends on` (`proj-a:webhook-payload`), `doc_provenance` records with matching section hashes, and an atomically rendered `<workspace>/roadmap.md` that passes `workspace.check_digest(..., "roadmap")["status"] == "clean"`.
  - Authors a confirmed ticket for one folded row, edits that row's source section in `proj-a/docs/webhook-plan.md`, re-runs `clutch_roadmap_fold`, and proves: (1) stable `row_id` is preserved, (2) the authored-unrun ticket's revision is flagged `stale_plan`, and (3) `UnifiedServe.refresh_revision` re-reviews and refreshes it to `approve` before dispatch.
- `tests/integration/conftest.py`:
  - Add `"test_cross_project_roadmap_fold_e2e.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).

Out:
- Full 6-dimension document facet registry (`Audience`, `Tone`, `Review`, `Format`, `Theme`) and `clutch doc facets` (deferred to `docs/roadmap.md` row 75 `doc-facet-registry`).
- `docset.yaml` manifests, `clutch doc status`, and isolated review panels (deferred to `docs/roadmap.md` row 76 `docset-manifest` and `v2.1`).
- MCP `InitializeResult.instructions`, `clutch_prompt` vibe workflow, and global Antigravity bootstrap rule (deferred to `docs/roadmap.md` row 243 `mcp-vibe-instructions-and-bootstrap`).
- MCP App dashboard UI views (`dashboard-workspace-impromptu-views`).
- Automatic background folding on file save (explicitly refused by `docs/workspace-mcp-plan.md` §2).
- Modifying `ENGINE_LLM_SURFACES`, `test-gate.toml`, or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/fold.py
- clutch/specs/doc/facets/type/plan.md
- clutch/specs/doc/facets/type/roadmap.md
- clutch/specs/doc/triggers/revise.md
- clutch/statedb.py
- clutch/unified_serve.py
- clutch/service.py
- clutch/mcp.py
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_roadmap_no_phase_gates.py
- tests/unit/test_cross_project_roadmap_fold.py
- tests/integration/test_cross_project_roadmap_fold_e2e.py
- tests/integration/conftest.py

## Acceptance criteria
1. Tag-keyed facet and trigger lookup (`clutch/fold.py::load_facet`, `load_trigger`) loads `type/plan`, `type/roadmap`, `revise`, and alias `fold` directly by key and refuses unknown keys fail-closed with `FoldError` listing allowed keys (never silently returning `None` or scanning arbitrary directories); `resolve_doc_scope` accepts `.md` files under registered `<project>/docs/` or `<workspace>/docs/` and refuses missing, non-Markdown, or out-of-scope paths with `FoldError`; `query_project_index` reads `<project_root>/.clutch/index.duckdb` read-only and returns `[]` when absent, checked by `./dev.py test tests/unit/test_cross_project_roadmap_fold.py`.
2. `fold_documents` and `StateDB.apply_roadmap_fold` fold settled edits across 1+ `<project>/docs/` and `<workspace>/docs/` files into project-routed `roadmap_rows` with `doc_provenance` hashes and cross-project `<project>:<stem>` `Depends on` edges, preserve already-merged rows, in-flight rows (`attempts.status == "running"`), and stable `row_id`s on update (never overwriting merged/in-flight rows or renumbering existing rows), leave `StateDB` and `<workspace>/roadmap.md` untouched when `dry_run=True`, and flag confirmed non-in-flight tickets whose source plan section changed or was deleted as `stale_plan`, which `UnifiedServe.refresh_revision` refreshes before dispatch, checked by `./dev.py test tests/unit/test_cross_project_roadmap_fold.py`.
3. `ServiceDispatcher` exposes `"roadmap.fold"` (atomically re-rendering `<workspace>/roadmap.md` on non-dry-run commits and mapping `FoldError` to `"FOLD_ERROR"`), `clutch/mcp.py` exposes `clutch_roadmap_fold` (updating `test_mcp_app_dashboard.py` and `test_mcp_tools.py`), and `clutch roadmap fold [--workspace DIR] [--milestone NAME] [--dry-run] PATH [PATH ...]` parses and dispatches through the service without requiring `config.yaml`, matching all CLI help, subcommand-set, and command-doc pins (`test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_roadmap_no_phase_gates.py`, `test_help.py`, `test_ask_queue_automation.py`), checked by `./dev.py test tests/unit/test_cross_project_roadmap_fold.py tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_roadmap_no_phase_gates.py tests/integration/test_help.py tests/integration/test_ask_queue_automation.py`.
4. Unit coverage of `clutch/fold.py`, `clutch/statedb.py`, `clutch/service.py`, and `clutch/unified_serve.py` under in-memory/tmp_path tests is at least 90% (satisfying `[coverage] default = 90` in `test-gate.toml` without lowering any floor), existing unit tests `tests/unit/test_statedb.py`, `tests/unit/test_statedb_serve_state.py`, `tests/unit/test_service.py`, `tests/unit/test_workspace_store.py`, and `tests/unit/test_unified_serve.py` pass unchanged, and `tests/integration/test_engine_text_verbs.py` passes with zero `dev.py` references under `clutch/`, checked by `./dev.py test tests/unit/test_cross_project_roadmap_fold.py tests/unit/test_statedb.py tests/unit/test_statedb_serve_state.py tests/unit/test_service.py tests/unit/test_workspace_store.py tests/unit/test_unified_serve.py --cov=clutch.fold --cov=clutch.statedb --cov=clutch.service --cov=clutch.unified_serve --cov-branch --cov-fail-under=90` and `./dev.py test tests/integration/test_engine_text_verbs.py`.
5. Over a real `StateService` Unix socket, real `StateDB`, 2 registered project directories (`proj-a` with a read-only `.clutch/index.duckdb`, `proj-b`), and a `<workspace>` directory under `tmp_path`, calling `clutch_roadmap_fold` via `ClutchMCPServer` folds multi-project and workspace plan docs using the shipped `clutch/specs/doc/` facets into `roadmap_rows` with `doc_provenance` and cross-project `Depends on` edges, renders a clean-digest `<workspace>/roadmap.md`, flags an authored-unrun ticket `stale_plan` when its source plan section changes, and `UnifiedServe.refresh_revision` re-approves it before dispatch; `tests/integration/test_disk_io_skip_list.py` passes unchanged, checked by `./dev.py test tests/integration/test_cross_project_roadmap_fold_e2e.py tests/integration/test_disk_io_skip_list.py`.

## Verification
```
./dev.py test tests/unit/test_cross_project_roadmap_fold.py tests/unit/test_statedb.py tests/unit/test_statedb_serve_state.py tests/unit/test_service.py tests/unit/test_workspace_store.py tests/unit/test_unified_serve.py --cov=clutch.fold --cov=clutch.statedb --cov=clutch.service --cov=clutch.unified_serve --cov-branch --cov-fail-under=90
./dev.py test tests/unit/test_mcp_app_dashboard.py tests/unit/test_mcp_tools.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_roadmap_no_phase_gates.py
./dev.py test tests/integration/test_cross_project_roadmap_fold_e2e.py tests/integration/test_help.py tests/integration/test_ask_queue_automation.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- `clutch_roadmap_fold` or `clutch/fold.py` folds automatically on file save, overwrites already-merged or in-flight roadmap rows, renumbers existing `row_id`s, or mutates `StateDB`/`roadmap.md` when `dry_run=True`.
- Unknown facet/trigger keys or document paths outside registered `<project>/docs/` and `<workspace>/docs/` are silently ignored instead of refused with `FoldError`.
- Editing a folded plan section fails to mark an affected confirmed non-in-flight ticket `stale_plan`, or `UnifiedServe` dispatches a `stale_plan` revision without refreshing it first.
- `clutch/specs/doc/facets/type/roadmap.md` introduces ` ```gate `, ` ```start `, or `roadmap accept`, or any file under `clutch/` mentions `dev.py`.
- Unit coverage on `clutch/fold.py`, `clutch/statedb.py`, `clutch/service.py`, or `clutch/unified_serve.py` drops below 90%, or `tests/unit/test_cross_project_roadmap_fold.py` reads repo files, spawns a subprocess, or opens a real socket.
- `tests/integration/test_cross_project_roadmap_fold_e2e.py` writes under `/tmp`, or any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m