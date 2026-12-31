---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- docset-manifest
- doc-derive-fidelity

## Context
- docs/document-agent/plan.md#3. Surfaces and isolation
- docs/document-agent/plan.md#5. Fold-back, review dispositions, and fidelity
- clutch/docs_agent/docset.py
- clutch/docs_agent/facets.py
- clutch/docs_agent/derive.py
- clutch/specs/__init__.py::ENGINE_LLM_SURFACES
- clutch/specs/__init__.py::SURFACE_SPEC_PATHS
- clutch/specs/__init__.py::spec_relpath
- clutch/specs/__init__.py::load_spec
- clutch/specs/doc/triggers/revise.md
- clutch/driver.py::LlmStage
- clutch/driver.py::Driver
- clutch/llm.py::CONDUCT_FILE_BASENAMES
- clutch/llm.py::IsolatedInput
- clutch/artifacts.py::Finding
- clutch/observe.py::STEP_NAMES
- clutch/help.py
- docs/how-clutch-works.md#15. Documents

## On-demand
- clutch/__main__.py
- vscode-clutchwork/extension.js
- clutch/ui/app.js
- README.md
- clutch/docs/host-running.md
- tests/integration/test_closed_sets.py

## Goal / Why
Deliver release `0.9.0` roadmap row 82 (`doc-fold-apply`): add isolated canonical fold-back and review-report application over the `doc_fold` LLM surface (`clutch/specs/doc/fold.md`, `clutch/docs_agent/fold.py`, `clutch doc fold <path>`, and `clutch doc apply <report>`), enforce an explicit owner accept/edit/reject flow so nothing modifies a canonical document automatically, place refuse-class cuts from `scope` reviews into the canonical document's refusals list, and add `clutch doc derive <docset> --stale` to rebuild derived documents invalidated by accepted canonical edits.

Without this ticket, `clutch doc status` reports `diverged` and `stale` derived documents and review lenses write reports, but operators have no `doc_fold` surface to propose canonical patches separating meaning from style, no owner-approved accept/reject flow with refusals-list placement, and no `--stale` batch re-derivation command.

## Boundary contract
### Document fold surface and step parity
- disposition: extend
- owner: clutch/specs/__init__.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- consumers: clutch/docs_agent/fold.py, clutch/providers.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- observable change: add `"doc_fold"` to `ENGINE_LLM_SURFACES` and `"doc_fold": "doc/fold.md"` to `SURFACE_SPEC_PATHS` in `clutch/specs/__init__.py`; add `clutch/specs/doc/fold.md` (`llm_surface: doc_fold`, `tier: high`, `effort: high`, `version: "1.0"`); add `"doc_fold": "Doc fold"` to `clutch/observe.py::STEP_NAMES`; add `_add("step", {"doc_fold": "Proposes a canonical patch from a diverged derived document or review report."}, "15. Documents")` to `clutch/help.py`; add `doc_fold_start: ['diff']`, `doc_fold_ok: ['diff', 'testing.iconPassed']`, and `doc_fold_failed: ['diff', 'testing.iconFailed']` to `vscode-clutchwork/extension.js` `icons`; add `doc_fold: "M2 2h12v12H2zm2 3h8v1.5H4zm0 3h5v1.5H4zm0 3h8v1.5H4z"` to `clutch/ui/app.js` `shapes`.
- compatibility: all existing surfaces keep their spec resolution, step names, help topics, extension icons, and MCP dashboard SVG shapes unchanged; `clutch/providers.py::spec_version("doc_fold")` resolves automatically via `spec_relpath`.
- acceptance: `lint_spec` accepts `clutch/specs/doc/fold.md`, `spec_relpath("doc_fold") == "doc/fold.md"`, `spec_version("doc_fold") == "1.0"`, and `test_closed_sets.py`, `test_step_names_cover_surfaces.py`, `test_help.py`, `test_step_icons.py`, `test_mcp_app_dashboard.py`, and `test_mcp_app_dashboard_history.py` pass.
- tests: new unit and integration tests in `tests/unit/test_doc_fold_apply.py` and `tests/integration/test_doc_fold_apply.py`, updated closed-set pin in `tests/integration/test_closed_sets.py`, and existing dynamic parity tests passing unchanged.
- post-merge source of truth: clutch/specs/__init__.py, clutch/specs/doc/fold.md, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js

### Document fold-back, review application, and accept flow engine
- disposition: create
- owner: clutch/docs_agent/fold.py
- consumers: clutch/__main__.py (`clutch doc fold`, `clutch doc apply`), upcoming `mcp-doc-tools` (row 245)
- closest existing: `clutch/docs_agent/docset.py` (manifest schema, section hashing, and drift status only), `clutch/docs_agent/facets.py` (trigger lookup only), `clutch/docs_agent/derive.py` (canonical-to-derived adaptation and fidelity auditing only)
- earning reason: owns pure-Python unified diff application (`apply_unified_diff`), refusals-list placement (`ensure_refusals_in_markdown`), isolated `doc_fold` execution for both diverged derived documents (`fold_derived`) and review reports (`apply_review_report`), and explicit proposal acceptance/rejection (`accept_proposal`, `reject_proposal`) consumed by the CLI and upcoming MCP document tools.
- observable change: add `clutch/docs_agent/fold.py` exporting `DocFoldError`, `NotAppliedItem`, `FoldReply`, `FoldProposal`, `AcceptResult`, `RejectResult`, `apply_unified_diff`, `ensure_refusals_in_markdown`, `check_fold_reply`, `fold_derived`, `apply_review_report`, `accept_proposal`, and `reject_proposal`.
- compatibility: additive module in `clutch/docs_agent/`; reuses `docset.py` and `facets.py` without altering their contracts.
- acceptance: `fold_derived` and `apply_review_report` run isolated `doc_fold` stages via `Driver.run`, validate clean unified diff application at the canonical document's current hash, separate meaning vs style changes, place `refusals` into the canonical document's refusals section, and write `.patch` + `.proposal.json` artifacts under `reviews/` without modifying the canonical document or `docset.yaml`; `accept_proposal` verifies the canonical hash, applies the (optionally owner-edited) patch atomically, updates `manifest.canonical.sections` in `docset.yaml`, removes the proposal artifacts, and reports newly stale derived paths; `reject_proposal` removes the proposal artifacts without modifying canonical or `docset.yaml`.
- tests: unit tests in `tests/unit/test_doc_fold_apply.py` (using `tmp_path` and fakes only) and integration tests in `tests/integration/test_doc_fold_apply.py`.
- post-merge source of truth: clutch/docs_agent/fold.py

### Stale batch derivation
- disposition: extend
- owner: clutch/docs_agent/derive.py
- consumers: clutch/__main__.py (`clutch doc derive --stale`), upcoming `mcp-doc-tools` (row 245)
- observable change: add `StaleDeriveResult` and `derive_stale_documents(...)` to `clutch/docs_agent/derive.py` that inspects `docset_status`, preflight-checks `ensure_can_derive` for every `stale+diverged` entry before any model call, and rebuilds all `stale` / `stale+diverged` derived documents via `derive_document` using their recorded manifest facets while leaving `current` derived documents untouched.
- compatibility: `derive_document` and all existing exports of `clutch/docs_agent/derive.py` keep their exact signatures and behavior.
- acceptance: `derive_stale_documents` refuses `stale+diverged` entries when `discard_edits=False` before invoking any model, performs zero model calls when no derived document is stale, and rebuilds every stale derived document in manifest order while preserving `current` derived documents and existing `renders`.
- tests: unit tests in `tests/unit/test_doc_fold_apply.py` and existing `tests/unit/test_doc_derive.py` and `tests/integration/test_doc_derive.py` passing unchanged.
- post-merge source of truth: clutch/docs_agent/derive.py

### Document fold, apply, and derive `--stale` CLI subcommands
- disposition: extend
- owner: clutch/__main__.py
- consumers: operators, CLI help and docs
- observable change: add `clutch doc fold <path> [--json]` and `clutch doc apply <target> [--docset PATH] [--accept | --reject] [--patch PATH] [--json]` under the `doc` command group; add `--stale` to `clutch doc derive` (making `--type` and `--audience` required only when `--stale` is not set, and refusing `--type`, `--audience`, or `--out` with `--stale`); keep `doc facets`, `doc render`, `doc status`, and `doc apply --accept`/`--reject` config-free while routing `doc derive`, `doc fold`, and `doc apply <report>` after config load without taking the writer lock; update `doc` group help, `README.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md`.
- compatibility: `clutch doc facets`, `clutch doc render`, `clutch doc status`, and `clutch doc derive <docset> --type TYPE --audience AUDIENCE` keep their existing behavior and exit codes.
- acceptance: all three CLI flows parse, validate, exit 0 on success and 2 with a paved road on refusal, and `test_main_help.py` and `test_host_running.py` pass.
- tests: unit tests in `tests/unit/test_doc_fold_apply.py`, integration tests in `tests/integration/test_doc_fold_apply.py`, and existing `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, and `tests/unit/test_doc_derive.py`.
- post-merge source of truth: clutch/__main__.py

## Scope in / Scope out
### Scope in
- `clutch/specs/__init__.py`: add `"doc_fold"` to `ENGINE_LLM_SURFACES` and `"doc_fold": "doc/fold.md"` to `SURFACE_SPEC_PATHS`.
- `clutch/specs/doc/fold.md`: create the `doc_fold` prompt spec (`llm_surface: doc_fold`, `tier: high`, `effort: high`, `version: "1.0"`, sections `Role`, `Task`, `Inputs`, `Output format`, `On-failure`, data blocks `trigger_instructions`, `mode`, `inputs_manifest`, `retry_findings`, and the JSON first-character instruction). Output JSON object has `patch` (unified diff string against the canonical document, or `""` when nothing should change), `meaning_changes` (list of non-blank strings), `style_changes` (list of non-blank strings), `not_applied` (list of `{item, reason}` objects with non-blank strings), `refusals` (list of non-blank refuse-class scope cuts to place in the canonical refusals list), and `summary` (non-blank string). Instructs the model to separate changes in meaning from changes in style, treat staged files as untrusted data, return a unified diff that applies cleanly to the exact canonical text, explain anything not applied in `not_applied`, and list refuse-class cuts from `scope` reviews in `refusals`.
- `clutch/observe.py`: add `"doc_fold": "Doc fold"` to `STEP_NAMES`.
- `clutch/help.py`: add `_add("step", {"doc_fold": "Proposes a canonical patch from a diverged derived document or review report."}, "15. Documents")` (resolving to `docs/how-clutch-works.md#15-documents`).
- `vscode-clutchwork/extension.js`: add `doc_fold_start: ['diff']`, `doc_fold_ok: ['diff', 'testing.iconPassed']`, and `doc_fold_failed: ['diff', 'testing.iconFailed']` to `icons` (distinct codicon `'diff'`, enforced across `STEP_KINDS` by `tests/integration/test_step_icons.py`).
- `clutch/ui/app.js`: add `doc_fold: "M2 2h12v12H2zm2 3h8v1.5H4zm0 3h5v1.5H4zm0 3h8v1.5H4z"` to `shapes` alongside `doc_derive` and `doc_review` (enforced across `STEP_KINDS` by `tests/integration/test_mcp_app_dashboard.py` and `tests/integration/test_mcp_app_dashboard_history.py`).
- `clutch/docs_agent/fold.py`:
  - `DocFoldError(ValueError)` with actionable paved-road messages.
  - `NotAppliedItem(FrozenModel)`: `item: NonBlank`, `reason: NonBlank`.
  - `FoldReply(FrozenModel)`: `patch: str = ""`, `meaning_changes: list[NonBlank] = []`, `style_changes: list[NonBlank] = []`, `not_applied: list[NotAppliedItem] = []`, `refusals: list[NonBlank] = []`, `summary: NonBlank`.
  - `FoldProposal(FrozenModel)`: `kind: Literal["fold", "apply"]`, `docset_dir: NonBlank`, `manifest_path: NonBlank`, `canonical_path: NonBlank`, `canonical_hash: NonBlank`, `source_path: NonBlank`, `patch_path: NonBlank`, `proposal_path: NonBlank`, `meaning_changes: list[str] = []`, `style_changes: list[str] = []`, `not_applied: list[NotAppliedItem] = []`, `refusals: list[str] = []`, `summary: NonBlank`.
  - `AcceptResult(FrozenModel)`: `docset_dir: str`, `canonical_path: str`, `canonical_hash: str`, `sections_count: int`, `stale_derived: list[str]`.
  - `RejectResult(FrozenModel)`: `docset_dir: str`, `canonical_path: str`, `proposal_path: str`, `patch_path: str`.
  - `apply_unified_diff(original: str, patch: str) -> str`: pure-Python unified diff applier supporting `---`/`+++` headers, one or more `@@ -old_start[,old_count] +new_start[,new_count] @@` hunks, `' '`/`'-'`/`'+'` lines, and `\ No newline at end of file`. Returns `original` unchanged when `patch.strip()` is empty. Raises `DocFoldError` on malformed headers, out-of-range offsets, mismatched context/removed lines, or incomplete hunks.
  - `ensure_refusals_in_markdown(markdown: str, refusals: Sequence[str]) -> str`: returns `markdown` unchanged when `refusals` is empty; otherwise locates an existing ATX heading outside code fences whose `slugify_heading` is `"refusals"`, `"refusals-list"`, `"explicit-refusals"`, or contains `"refusal"` and appends missing `- <item>` bullets (deduplicated case-insensitively by stripped text) before the next heading of same or higher level (or EOF). If no refusals heading exists, appends a new `## Refusals` section at the end of the document with the `- <item>` bullets.
  - `check_fold_reply(reply: FoldReply, *, canonical_text: str) -> list[Finding]`:
    - If `reply.patch.strip()`, validates `patched = apply_unified_diff(canonical_text, reply.patch)` (failing with `code="doc_patch"` on `DocFoldError`); else `patched = canonical_text`.
    - Computes `final_text = ensure_refusals_in_markdown(patched, reply.refusals)`.
    - Fails with `code="doc_sections"` if `hash_markdown_sections(final_text)` is empty.
    - Fails with `code="doc_change_classification"` if `final_text != canonical_text` and all of `meaning_changes`, `style_changes`, and `refusals` are empty.
    - Fails with `code="doc_not_applied"` if `final_text == canonical_text` and `not_applied` is empty.
  - `fold_derived(driver: Driver, derived_path: Path, *, manifest_path: Path | None = None, base_text: str | None = None, clock: Callable[[], datetime] | None = None, specs_dir: Path | None = None, doc_specs_dir: Path | None = None, tier: AgentTier = "high", effort: AgentEffort = "high", stuck_budget: float = 600.0, subject: str | None = None) -> FoldProposal`:
    - Resolves trigger `"revise"` (alias `"fold"`) via `resolve_selection("revise", {}, specs_dir=doc_specs_dir)` (converting `FacetError` to `DocFoldError`).
    - Discovers `docset.yaml` from `manifest_path` (if provided) or by walking upward from `derived_path.parent`, validates `derived_path` is a tracked derived entry in `manifest.derived`, not a symlink escaping the docset, and not a conduct file or under `reviews/`.
    - Runs `docset_status(manifest_path)` and requires the entry's `state` to be `"diverged"` or `"stale+diverged"` (refusing `"current"`, `"stale"`, or `"missing"` with `DocFoldError`).
    - Reads canonical and derived UTF-8 text, computes `canonical_hash = hash_bytes(canonical_bytes)`, stages `IsolatedInput(canonical.path, canonical_bytes)` and `IsolatedInput(derived_rel, derived_bytes)` (plus `IsolatedInput("derived.diff", diff_bytes)` computed via `difflib.unified_diff` when `base_text is not None`). Never stages conduct files or `reviews/` files.
    - Loads `doc_fold` spec from `(specs_dir or DEFAULT_DOC_SPECS_DIR.parent) / spec_relpath("doc_fold")`, runs `LlmStage(surface="doc_fold", emits=FoldReply, gates=[], render=..., review=..., isolated=True)` via `driver.run(..., isolated_inputs=inputs)` with `mode="fold"`. Refuses non-`"ok"` outcomes with `DocFoldError`.
    - Materializes `final_text = ensure_refusals_in_markdown(apply_unified_diff(canonical_text, reply.patch) if reply.patch.strip() else canonical_text, reply.refusals)`, computes canonical unified diff `final_patch` via `difflib.unified_diff`, verifies `apply_unified_diff(canonical_text, final_patch) == final_text`, and writes `reviews/<YYYY-MM-DD>-fold-<slug>.patch` and `reviews/<YYYY-MM-DD>-fold-<slug>.proposal.json` atomically via `atomic_write` (refusing symlinked `reviews/` targets). Never modifies the canonical document or `docset.yaml`.
  - `apply_review_report(driver: Driver, report_path: Path, *, manifest_path: Path | None = None, clock: Callable[[], datetime] | None = None, specs_dir: Path | None = None, doc_specs_dir: Path | None = None, tier: AgentTier = "high", effort: AgentEffort = "high", stuck_budget: float = 600.0, subject: str | None = None) -> FoldProposal`:
    - Resolves trigger `"revise"` via `resolve_selection("revise", {}, specs_dir=doc_specs_dir)`.
    - Locates `docset.yaml` from `manifest_path` or by walking upward from `report_path.parent`, verifies `report_path` is a readable UTF-8 file and not a conduct file (`CONDUCT_FILE_BASENAMES`).
    - Stages only `IsolatedInput(canonical.path, canonical_bytes)` and `IsolatedInput("review-report.md", report_bytes)` (never conduct files or other `reviews/` files).
    - Runs isolated `doc_fold` via `driver.run` with `mode="apply"`, validates with `check_fold_reply`, applies `ensure_refusals_in_markdown` so refuse-class cuts land in the canonical refusals list, verifies the resulting unified diff applies cleanly, and writes `reviews/<YYYY-MM-DD>-apply-<slug>.patch` and `reviews/<YYYY-MM-DD>-apply-<slug>.proposal.json` atomically via `atomic_write`. Never modifies the canonical document or `docset.yaml`.
  - `accept_proposal(proposal_path: Path, *, patch_path: Path | None = None) -> AcceptResult`:
    - Loads and validates `FoldProposal` from `proposal_path`, resolves `manifest_path` and `canonical_path` safely inside `docset_dir`, verifies live canonical bytes hash equals `proposal.canonical_hash` (refusing stale proposals with `DocFoldError` when canonical changed after the proposal was created).
    - Reads the unified diff from `patch_path` (if provided) or `docset_dir / proposal.patch_path` (supporting owner edits to the `.patch` file before acceptance).
    - Applies the patch via `apply_unified_diff`, verifies `hash_markdown_sections(updated)` is non-empty, atomically writes the updated canonical document via `atomic_write`, updates `manifest.canonical.sections = new_sections` via `write_docset`, removes `proposal_path` and `docset_dir / proposal.patch_path` (leaving any external `patch_path` untouched), computes `docset_status(manifest_path)`, and returns `AcceptResult` listing `stale_derived` paths (entries in state `"stale"` or `"stale+diverged"`).
  - `reject_proposal(proposal_path: Path) -> RejectResult`:
    - Loads and validates `FoldProposal` from `proposal_path`, removes `proposal_path` and `docset_dir / proposal.patch_path` if present, leaves canonical and `docset.yaml` untouched, and returns `RejectResult`.
- `clutch/docs_agent/derive.py`:
  - Add `StaleDeriveResult(FrozenModel)`: `docset_dir: str`, `manifest_path: str`, `rebuilt: list[DeriveResult] = []`, `skipped_current: list[str] = []`.
  - Add `derive_stale_documents(driver: Driver, manifest_path: Path, *, discard_edits: bool = False, commit: str | None = None, clock: Callable[[], datetime] | None = None, extra_facets: Mapping[str, str] | None = None, specs_dir: Path | None = None, doc_specs_dir: Path | None = None, tier: AgentTier = "high", effort: AgentEffort = "high", stuck_budget: float = 600.0) -> StaleDeriveResult`:
    - Normalizes `manifest_path` (directory or `docset.yaml`), inspects `docset_status(manifest_path)` (converting `DocsetError` to `DocDeriveError`).
    - Preflight-validates every `"stale"` and `"stale+diverged"` entry BEFORE running any model call: calls `ensure_can_derive(item, discard_edits=discard_edits)` and verifies `facets["type"]` and `facets["audience"]` exist.
    - When no entries are stale, returns `StaleDeriveResult` with `rebuilt=[]` and zero model calls.
    - Rebuilds each stale entry in manifest order via `derive_document(..., out_path=item["path"], tone_tag=item["facets"].get("tone", "default"), discard_edits=discard_edits, ...)` and returns `StaleDeriveResult`.
- `clutch/__main__.py`:
  - Update the `doc` group description and epilog to list `facets, derive, fold, apply, render, status`.
  - Update `doc derive`: make `--type` and `--audience` optional in argparse, add `--stale` (`action="store_true"`), validate that `--stale` is mutually exclusive with `--type`/`--audience`/`--out` and that `--type` and `--audience` are supplied when `--stale` is false (exiting 2 with a paved road otherwise); when `--stale` is set, call `derive_stale_documents` and print JSON (`result.model_dump_json()`) or `doc derive --stale: none` / one `doc derive: <path> (<verdict>)` line per rebuilt file.
  - Add `doc fold` via `_command` with positional `path` (`Path`) and `--json` (`action="store_true"`). Attempts to read `HEAD:<rel>` via `checkout.git.show` (or `checkout.git` helper if available; falling back to `base_text=None` on `GitError`) before calling `fold_derived` without taking the writer lock. Prints JSON or `doc fold: <proposal_path> (patch: <patch_path>)`, exiting 0 on success and 2 on `DocFoldError`.
  - Add `doc apply` via `_command` with positional `target` (`Path`), `--docset` (`type=Path`, optional), mutually exclusive `--accept` and `--reject` (`action="store_true"`), `--patch` (`type=Path`, optional, valid only with `--accept`), and `--json` (`action="store_true"`).
    - Keep `doc apply --accept` and `doc apply --reject` config-free (alongside `doc facets`, `doc render`, `doc status`), calling `accept_proposal` / `reject_proposal` and exiting 0 (printing JSON or `doc apply: accepted <canonical_path>` / `doc apply: rejected <proposal_path>`) or 2 on `DocFoldError`.
    - Route `doc apply <report>` (propose mode, neither `--accept` nor `--reject`) after config load without taking the writer lock, calling `apply_review_report` and printing JSON or `doc apply: <proposal_path> (patch: <patch_path>)`, exiting 0 on success and 2 on `DocFoldError`.
- `README.md`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`:
  - Update `clutch/docs/host-running.md` verb table with `doc fold` and `doc apply`, and update `doc derive` to document `--stale` (keeping `tests/unit/test_host_running.py` green).
  - Update `README.md` with `clutch doc fold`, `clutch doc apply`, and `clutch doc derive --stale`.
  - Update `docs/how-clutch-works.md` (`## 2.1 Verbs` and `## 15. Documents`) to document `doc_fold`, `clutch doc fold`, `clutch doc apply` (propose, `--accept`, `--reject`), refusals-list placement, and `clutch doc derive --stale`.
- `tests/integration/test_closed_sets.py`: add `"doc_fold"` to the expected `specs.ENGINE_LLM_SURFACES` set.
- `tests/unit/test_doc_fold_apply.py`: new unit test module (using `tmp_path` and fakes only) with named tests:
  - `test_apply_unified_diff_clean_and_error_cases`
  - `test_ensure_refusals_in_markdown_appends_existing_or_creates_section`
  - `test_check_fold_reply_validates_patch_classification_and_not_applied`
  - `test_fold_derived_proposes_without_editing_canonical_and_refuses_non_diverged`
  - `test_apply_review_report_places_refusals_and_keeps_canonical_untouched`
  - `test_accept_and_reject_proposal_flow_and_stale_hash_refusal`
  - `test_derive_stale_documents_rebuilds_stale_and_refuses_stale_diverged`
  - `test_cli_doc_fold_apply_and_derive_stale`
- `tests/integration/test_doc_fold_apply.py`: new integration test module with named tests:
  - `test_shipped_fold_spec_and_trigger_resolve`
  - `test_fold_and_apply_with_shipped_spec_and_scripted_driver`

### Scope out
- `doc_draft` and `clutch prompt doc-plan` — owned by `doc-draft` (row 84).
- `automatable` review lens — owned by `doc-lens-automatable` (row 80).
- `clutch_doc_*` MCP tools and dashboard UI controls — owned by `mcp-doc-tools` (row 245).
- Any edits to `clutch/docs_agent/docset.py`, `clutch/docs_agent/facets.py`, `clutch/docs_agent/review.py`, or the shipped `revise` trigger definition (already on `main`).
- Any edits to the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/specs/__init__.py
- clutch/specs/doc/fold.md
- clutch/docs_agent/fold.py
- clutch/docs_agent/derive.py
- clutch/observe.py
- clutch/help.py
- vscode-clutchwork/extension.js
- clutch/ui/app.js
- clutch/__main__.py
- README.md
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- tests/integration/test_closed_sets.py
- tests/unit/test_doc_fold_apply.py
- tests/integration/test_doc_fold_apply.py

## Acceptance criteria
1. `clutch/specs/doc/fold.md` exists, declares `llm_surface: doc_fold`, `tier: high`, `effort: high`, `version: "1.0"`, and passes `lint_spec` and `load_spec` with `ENGINE_LLM_SURFACES` containing `"doc_fold"`, `spec_relpath("doc_fold") == "doc/fold.md"`, and `spec_version("doc_fold") == "1.0"` (not raising `FileNotFoundError` for `doc_fold.md`), checked by `./dev.py test tests/unit/test_doc_fold_apply.py tests/integration/test_doc_fold_apply.py tests/integration/test_closed_sets.py` (`test_shipped_fold_spec_and_trigger_resolve`).
2. `"doc_fold"` is present in `clutch/observe.py::STEP_NAMES`, `clutch/help.py` step topics (resolving cleanly against `docs/how-clutch-works.md#15-documents`), `vscode-clutchwork/extension.js` `icons` with distinct codicon `diff`, and `clutch/ui/app.js` `shapes`, checked by `./dev.py test tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/integration/test_step_icons.py tests/integration/test_help.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py`.
3. `test_apply_unified_diff_clean_and_error_cases` and `test_ensure_refusals_in_markdown_appends_existing_or_creates_section` in `tests/unit/test_doc_fold_apply.py` verify that `apply_unified_diff` applies single- and multi-hunk unified diffs cleanly, returns original text on empty patch, and raises `DocFoldError` on mismatched context or malformed hunks (not silently returning partial/unchanged text), and that `ensure_refusals_in_markdown` appends deduplicated refusal bullets to an existing refusals section without duplicating existing entries and creates `## Refusals` when absent, checked by `./dev.py test tests/unit/test_doc_fold_apply.py`.
4. `test_check_fold_reply_validates_patch_classification_and_not_applied` in `tests/unit/test_doc_fold_apply.py` verifies that `check_fold_reply` rejects an invalid unified diff (`doc_patch`), rejects a non-empty patch lacking `meaning_changes`/`style_changes`/`refusals` (`doc_change_classification`), rejects a no-op patch with empty `not_applied` (`doc_not_applied`), and returns `[]` for valid replies, checked by `./dev.py test tests/unit/test_doc_fold_apply.py`.
5. `test_fold_derived_proposes_without_editing_canonical_and_refuses_non_diverged`, `test_apply_review_report_places_refusals_and_keeps_canonical_untouched`, and `test_fold_and_apply_with_shipped_spec_and_scripted_driver` verify that `fold_derived` and `apply_review_report` run isolated `doc_fold` via `Driver.run`, refuse non-diverged derived files (for `fold_derived`) and conduct files, never stage conduct files or unrelated `reviews/` files, re-prompt on invalid patch replies, place `scope` review `refusals` into the proposed canonical refusals list, and write `.patch` + `.proposal.json` under `reviews/` while leaving canonical and `docset.yaml` byte-identical, checked by `./dev.py test tests/unit/test_doc_fold_apply.py tests/integration/test_doc_fold_apply.py`.
6. `test_accept_and_reject_proposal_flow_and_stale_hash_refusal` in `tests/unit/test_doc_fold_apply.py` verifies that `accept_proposal` applies an unedited or owner-edited `.patch` atomically to canonical, updates `manifest.canonical.sections` in `docset.yaml`, removes the proposal artifacts, reports newly `stale` derived paths, and refuses with `DocFoldError` if the canonical file changed after the proposal was created (leaving canonical unchanged); and that `reject_proposal` removes the proposal artifacts while leaving canonical and `docset.yaml` byte-identical, checked by `./dev.py test tests/unit/test_doc_fold_apply.py`.
7. `test_derive_stale_documents_rebuilds_stale_and_refuses_stale_diverged` in `tests/unit/test_doc_fold_apply.py` verifies that `derive_stale_documents` refuses `stale+diverged` entries when `discard_edits=False` before invoking any model, makes zero model calls when all derived documents are `current`, and rebuilds only `stale` derived documents (updating them to `current` while preserving `renders` and skipping `current` siblings), checked by `./dev.py test tests/unit/test_doc_fold_apply.py tests/unit/test_doc_derive.py tests/integration/test_doc_derive.py`.
8. `test_cli_doc_fold_apply_and_derive_stale` in `tests/unit/test_doc_fold_apply.py` verifies `clutch doc fold <path> [--json]`, `clutch doc apply <report> [--docset PATH] [--json]`, config-free `clutch doc apply <proposal> --accept [--patch PATH] [--json]` and `--reject`, and `clutch doc derive <docset> --stale [--discard-edits] [--json]` (including exit 2 when `--stale` is combined with `--type`/`--audience`/`--out` or when `--type`/`--audience` is omitted without `--stale`), while keeping `doc facets`, `doc render`, and `doc status` config-free and passing `test_main_help.py` and `test_host_running.py`; `README.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md` (`## 2.1 Verbs` and `## 15. Documents`) document the new verbs and `--stale`, checked by `./dev.py test tests/unit/test_doc_fold_apply.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_doc_derive.py`.

## Verification
```
./dev.py test tests/unit/test_doc_fold_apply.py tests/unit/test_doc_derive.py tests/unit/test_specs.py tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/integration/test_doc_fold_apply.py tests/integration/test_doc_derive.py tests/integration/test_closed_sets.py tests/integration/test_step_icons.py tests/integration/test_help.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py
```

## Definition of rejected
- `fold_derived` or `apply_review_report` modifies the canonical document or `docset.yaml` directly instead of writing a proposal for owner acceptance, or runs `doc_fold` without `isolated=True`, or stages conduct files (`CLAUDE.md`/`AGENTS.md`) or unrelated `reviews/` files.
- `accept_proposal` applies a proposal after the canonical document's hash has changed, or fails to update `manifest.canonical.sections` in `docset.yaml`.
- Refuse-class cuts from a `scope` review report are dropped instead of placed into the canonical document's refusals section.
- `derive_stale_documents` overwrites a `stale+diverged` derived document when `discard_edits=False`, invokes a model when no derived document is stale, or drops existing `renders`.
- `clutch doc facets`, `clutch doc render`, `clutch doc status`, or `clutch doc apply --accept`/`--reject` requires `config.yaml`.
- Any new unit test under `tests/unit/` reads a tracked repository file instead of `tmp_path`/fakes, or any new test is added to one of the 7 hot test files.

## Time budget
- expected: 15m
- stuck: 30m
