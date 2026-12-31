---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- docset-manifest
- doc-lenses-from-owner-prompts

## Context
- docs/document-agent/plan.md#3. Surfaces and isolation
- docs/document-agent/plan.md#5. Fold-back, review dispositions, and fidelity
- clutch/docs_agent/docset.py::DocsetManifest
- clutch/docs_agent/docset.py::DerivedDoc
- clutch/docs_agent/docset.py::FidelityRecord
- clutch/docs_agent/docset.py::docset_status
- clutch/docs_agent/docset.py::ensure_can_derive
- clutch/docs_agent/docset.py::hash_markdown_sections
- clutch/docs_agent/docset.py::write_docset
- clutch/docs_agent/facets.py::resolve_selection
- clutch/docs_agent/facets.py::load_facet
- clutch/docs_agent/review.py::check_protected_regions
- clutch/docs_agent/review.py::check_locations
- clutch/docs_agent/review.py::check_verdict
- clutch/docs_agent/review.py::parse_lens_sections
- clutch/docs_agent/review.py::render_report_markdown
- clutch/specs/__init__.py::ENGINE_LLM_SURFACES
- clutch/specs/__init__.py::SURFACE_SPEC_PATHS
- clutch/specs/__init__.py::load_spec
- clutch/specs/doc/triggers/derive.md
- clutch/specs/doc/facets/review/compression.md
- clutch/driver.py::LlmStage
- clutch/driver.py::Driver
- clutch/llm.py::IsolatedInput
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
Deliver release `0.9.0` roadmap row 81 (`doc-derive-fidelity`): add isolated document derivation over the `doc_derive` LLM surface (`clutch/specs/doc/derive.md`, `clutch/docs_agent/derive.py`, and `clutch doc derive`), reuse the `review/compression` fidelity auditor on `doc_review` with derive-class gating (`form_only` vs `audience_change`), enforce `spec` promotion requirements (`LOSSLESS` plus human-reviewed diff), write the derived Markdown and fidelity report, and record provenance (`built_from`, `hash`, and `fidelity`) in `docset.yaml`.

Without this ticket, `docset.yaml` tracks derived documents and fidelity records in its schema and `clutch doc status` checks drift, but Clutch has no `doc_derive` surface or fidelity-gated derivation workflow to produce derived documents from a canonical document and populate `docset.yaml`.

## Boundary contract
### Document derive surface and step parity
- disposition: extend
- owner: clutch/specs/__init__.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- consumers: clutch/docs_agent/derive.py, clutch/providers.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- observable change: add `"doc_derive"` to `ENGINE_LLM_SURFACES` and `"doc_derive": "doc/derive.md"` to `SURFACE_SPEC_PATHS` in `clutch/specs/__init__.py`; add `clutch/specs/doc/derive.md` (`llm_surface: doc_derive`, `tier: high`, `effort: high`, `version: "1.0"`); add `"doc_derive": "Doc derive"` to `clutch/observe.py::STEP_NAMES`; add `_add("step", {"doc_derive": "Derives a target document from a canonical docset source."}, "15. Documents")` to `clutch/help.py`; add `doc_derive_start`, `doc_derive_ok`, and `doc_derive_failed` to `vscode-clutchwork/extension.js` `icons` using distinct codicon `references`; add `doc_derive` SVG path to `clutch/ui/app.js` `shapes`.
- compatibility: all existing surfaces keep their spec resolution, step names, help topics, extension icons, and MCP dashboard SVG shapes unchanged; `clutch/providers.py::spec_version("doc_derive")` resolves automatically via `spec_relpath`.
- acceptance: `lint_spec` accepts `clutch/specs/doc/derive.md`, `spec_relpath("doc_derive") == "doc/derive.md"`, `spec_version("doc_derive") == "1.0"`, and `test_closed_sets.py`, `test_step_names_cover_surfaces.py`, `test_help.py`, `test_step_icons.py`, `test_mcp_app_dashboard.py`, and `test_mcp_app_dashboard_history.py` pass.
- tests: new unit and integration tests in `tests/unit/test_doc_derive.py` and `tests/integration/test_doc_derive.py`, updated closed-set pin in `tests/integration/test_closed_sets.py`, and existing dynamic parity tests passing unchanged (`test_step_names_cover_surfaces.py`, `test_help.py`, `test_step_icons.py`, `test_mcp_app_dashboard.py`, `test_mcp_app_dashboard_history.py`).
- post-merge source of truth: clutch/specs/__init__.py, clutch/specs/doc/derive.md, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js

### Document derivation and fidelity gate engine
- disposition: create
- owner: clutch/docs_agent/derive.py
- consumers: clutch/__main__.py (`clutch doc derive`), upcoming `doc-fold-apply` (row 82) and `mcp-doc-tools` (row 245)
- closest existing: `clutch/docs_agent/docset.py` (manifest schema, section hashing, drift status, and `ensure_can_derive` only), `clutch/docs_agent/facets.py` (trigger/facet resolution only), `clutch/docs_agent/review.py` (review lens stage runner, `check_protected_regions`, `check_locations`, `check_verdict`, `parse_lens_sections`, and `render_report_markdown` only)
- earning reason: owns isolated `doc_derive` execution, derive-class classification (`form_only` vs `audience_change`), derive-class fidelity auditing reusing `review/compression`'s fidelity role, `spec` promotion gating, and atomic derived-file + fidelity-report + `docset.yaml` persistence consumed by CLI, `doc-fold-apply`, and `mcp-doc-tools`.
- observable change: add `clutch/docs_agent/derive.py` exporting `DocDeriveError`, `DeriveClass`, `FORM_ONLY_FIDELITY_CODES`, `AUDIENCE_CHANGE_FIDELITY_CODES`, `DeriveReply`, `DeriveResult`, `classify_derive`, `fidelity_codes_for`, `check_derived_reply`, `can_promote_spec`, and `derive_document`.
- compatibility: additive module in `clutch/docs_agent/`; reuses `docset.py`, `facets.py`, and `review.py` helpers without modifying their contracts.
- acceptance: `derive_document` enforces `ensure_can_derive` before invoking any model, executes isolated `doc_derive` and `doc_review` (fidelity) stages via `Driver.run`, applies derive-class finding-code and mechanical protected-region gates, writes the derived Markdown and `reviews/<date>-fidelity-<slug>.md` report, records `built_from`, `hash`, and `fidelity` in `docset.yaml` while preserving existing `renders`, and gates `spec` promotion on `LOSSLESS` + zero mechanical violations + `human_reviewed_diff=True`.
- tests: unit tests in `tests/unit/test_doc_derive.py` (using `tmp_path` and fakes only) and integration tests in `tests/integration/test_doc_derive.py`.
- post-merge source of truth: clutch/docs_agent/derive.py

### Document derive CLI subcommand
- disposition: extend
- owner: clutch/__main__.py
- consumers: operators, CLI help and docs, upcoming `doc-fold-apply` (row 82)
- observable change: add `clutch doc derive <docset> --type TYPE --audience AUDIENCE [--tone TONE] [--out PATH] [--examples PATH ...] [--discard-edits] [--json]` under the `doc` command group; keep `doc facets`, `doc render`, and `doc status` config-free while routing `doc derive` after config load without taking the writer lock; update `doc` group help, `README.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md`.
- compatibility: `clutch doc facets`, `clutch doc render`, and `clutch doc status` keep their exact config-free behavior and exit codes.
- acceptance: `clutch doc derive` parses and validates options, exits 0 printing `doc derive: <path> (<verdict>)` (or JSON with `--json`) on success, exits 2 with a paved road on `DocDeriveError` (diverged target without `--discard-edits`, invalid facets, missing docset, or model/gate failure), and `test_main_help.py` passes.
- tests: unit tests in `tests/unit/test_doc_derive.py`, integration tests in `tests/integration/test_doc_derive.py`, and existing `tests/unit/test_main_help.py`.
- post-merge source of truth: clutch/__main__.py

## Scope in / Scope out
### Scope in
- `clutch/specs/__init__.py`: add `"doc_derive"` to `ENGINE_LLM_SURFACES` and `"doc_derive": "doc/derive.md"` to `SURFACE_SPEC_PATHS`.
- `clutch/specs/doc/derive.md`: create the `doc_derive` prompt spec (`llm_surface: doc_derive`, `tier: high`, `effort: high`, `version: "1.0"`, sections `Role`, `Task`, `Inputs`, `Output format`, `On-failure`, data blocks `trigger_instructions`, `facets`, `canonical_sections`, `inputs_manifest`, `retry_findings`, and the JSON first-character instruction). Output JSON object has `markdown` (non-blank string), `used_sections` (non-empty list of canonical heading slugs drawn from `canonical_sections`), and `summary` (non-blank string). Instructs the model to follow the supplied Type, Audience, and Tone facets, preserve obligations and protected blocks according to the facets, and cite only existing canonical section slugs in `used_sections`.
- `clutch/observe.py`: add `"doc_derive": "Doc derive"` to `STEP_NAMES`.
- `clutch/help.py`: add `_add("step", {"doc_derive": "Derives a target document from a canonical docset source."}, "15. Documents")` resolving to `docs/how-clutch-works.md#15-documents`.
- `vscode-clutchwork/extension.js`: add `doc_derive_start`, `doc_derive_ok`, and `doc_derive_failed` to `icons` using distinct codicon `references`.
- `clutch/ui/app.js`: add `doc_derive` SVG path to `shapes`.
- `clutch/docs_agent/derive.py`:
  - `DocDeriveError(ValueError)` with actionable paved-road messages.
  - `DeriveClass = Literal["form_only", "audience_change"]`.
  - `FORM_ONLY_FIDELITY_CODES: frozenset[str] = frozenset({"DROPPED", "ALTERED", "INVENTED", "RESOLVED AMBIGUITY", "VERBATIM VIOLATION", "BROKEN REFERENCE"})`.
  - `AUDIENCE_CHANGE_FIDELITY_CODES: frozenset[str] = frozenset({"INVENTED", "ALTERED", "RESOLVED AMBIGUITY"})`.
  - `DeriveReply(FrozenModel)`: `markdown: NonBlank` (preserving trailing/internal whitespace via `mode="wrap"` validator, like `CompressorReply.draft_text`), `used_sections: list[NonBlank] = Field(min_length=1)`, `summary: NonBlank`.
  - `DeriveResult(FrozenModel)`: `docset_dir: str`, `derived_path: str`, `manifest_path: str`, `facets: dict[str, str]`, `derive_class: DeriveClass`, `used_sections: list[str]`, `fidelity_verdict: NonBlank`, `fidelity_report: NonBlank`, `mechanical_findings: list[Finding] = []`, `fidelity_findings: list[DocFinding] = []`, `promotion_ready: bool`, `summary: NonBlank`.
  - `classify_derive(canonical_facets: Mapping[str, str], target_facets: Mapping[str, str]) -> DeriveClass`: returns `"form_only"` when `target_facets.get("type") == "spec"` or `target_facets.get("audience") == canonical_facets.get("audience")`, else `"audience_change"`.
  - `fidelity_codes_for(derive_class: DeriveClass) -> frozenset[str]`: returns `FORM_ONLY_FIDELITY_CODES` for `"form_only"` and `AUDIENCE_CHANGE_FIDELITY_CODES` for `"audience_change"`.
  - `check_derived_reply(reply: DeriveReply, *, canonical_text: str, canonical_sections: Mapping[str, str], type_tag: str) -> list[Finding]`:
    - Fails with code `"doc_used_sections"` if any slug in `reply.used_sections` is not in `canonical_sections`.
    - Extracts ATX heading slugs from `reply.markdown` outside fenced code blocks via `hash_markdown_sections(reply.markdown)`:
      - When `type_tag == "spec"`, requires every canonical section slug from `list(hash_markdown_sections(canonical_text))` to appear in `reply.markdown` in the exact same order (failing with code `"doc_sections"` if any canonical heading is missing or reordered).
      - When `type_tag == "plan"`, requires `("status", "current-state", "target-design", "ticket-breakdown", "risks", "open-decisions")` to appear in order (failing with code `"doc_sections"`).
      - For all other Type tags, requires at least one heading outside fenced code blocks (failing with code `"doc_sections"` if none exists).
  - `can_promote_spec(result: DeriveResult, *, human_reviewed_diff: bool) -> bool`: returns `True` only when `result.facets.get("type") == "spec"`, `result.fidelity_verdict == "LOSSLESS"`, `not result.mechanical_findings`, and `human_reviewed_diff` is `True`.
  - `derive_document(...)`: async orchestrator taking `driver: Driver`, `manifest_path: Path`, `type_tag: str`, `audience_tag: str`, `tone_tag: str = "default"`, `out_path: str | None = None`, `example_paths: Sequence[Path] = ()`, `discard_edits: bool = False`, `commit: str | None = None`, `clock: Callable[[], datetime] | None = None`, `extra_facets: Mapping[str, str] | None = None`, `specs_dir: Path | None = None`, `doc_specs_dir: Path | None = None`, `tier: AgentTier = "high"`, `effort: AgentEffort = "high"`, `stuck_budget: float = 600.0`, `subject: str | None = None`.
    - Accepts either a directory containing `docset.yaml` or a `docset.yaml` path.
    - Resolves trigger `"derive"` and `{"type": type_tag, "audience": audience_tag, "tone": tone_tag}` via `resolve_selection("derive", ..., specs_dir=doc_specs_dir, extra_facets=extra_facets)` (converting `FacetError` to `DocDeriveError`).
    - Loads the manifest via `load_docset` and status via `docset_status` (converting `DocsetError` to `DocDeriveError`).
    - Chooses `derived_rel_path`: explicit `out_path` if supplied, else `f"{type_tag}.md"` when `type_tag == "spec"` or `audience_tag == manifest.canonical.facets.get("audience")`, else `f"{type_tag}.{audience_tag}.md"`. Validates safe relative POSIX path, not equal to `manifest.canonical.path`, and not inside `reviews/`.
    - If `derived_rel_path` already exists in `status["derived"]`, calls `ensure_can_derive(existing_status, discard_edits=discard_edits)` before any model call (converting `DocsetError` to `DocDeriveError`).
    - Reads the canonical UTF-8 Markdown, computes `live_sections = hash_markdown_sections(canonical_text)`, refuses empty `live_sections` with `DocDeriveError`.
    - Stages `IsolatedInput(manifest.canonical.path, canonical_text.encode("utf-8"))` plus optional tone example files under `examples/<name>` (refusing conduct files in `CONDUCT_FILE_BASENAMES`, missing/unreadable files, or `reviews/` paths with `DocDeriveError`).
    - Loads `doc_derive` spec from `(specs_dir or DEFAULT_DOC_SPECS_DIR.parent) / spec_relpath("doc_derive")`, builds `LlmStage(surface="doc_derive", emits=DeriveReply, gates=[], render=..., review=..., isolated=True)` whose `review` runs `check_derived_reply`, and runs `driver.run(..., isolated_inputs=derive_inputs)`. Refuses non-`"ok"` outcomes with `DocDeriveError`.
    - Classifies `derive_class = classify_derive(manifest.canonical.facets, target_facets)` and loads `review/compression` via `load_facet("review/compression", specs_dir=doc_specs_dir)` + `parse_lens_sections` to reuse its `fidelity` role prompt, schema, and `verdicts` (`LOSSY`, `LOSSY-MINOR`, `LOSSLESS`).
    - For `"form_only"`: runs `mechanical_findings = check_protected_regions(canonical_text, derived_reply.markdown)` and stages `canonical`, `derived_rel_path`, and `protected-regions-diff.json` into the isolated `doc_review` fidelity call.
    - For `"audience_change"`: sets `mechanical_findings = []`, stages `canonical` and `derived_rel_path` (no `protected-regions-diff.json`), and prepends derive-class scope instructions to the fidelity role prompt stating that only `INVENTED`, `ALTERED`, and `RESOLVED AMBIGUITY` count (intentional omissions for the new audience are not `DROPPED`).
    - Runs isolated `doc_review` fidelity stage (loading the `doc_review` spec via `spec_relpath("doc_review")`, `emits=PanelistReply`, `isolated=True`) via `driver.run`. Its `review` gate checks:
      1. `check_verdict(reply.verdict, compression_facet.verdicts, required=True)`
      2. `check_locations(reply.findings, canonical_text)`
      3. Distinct finding IDs (`code="doc_accounting"`)
      4. Every finding's `code` is in `fidelity_codes_for(derive_class)` (otherwise fails with `code="doc_fidelity_class"`)
      5. When `derive_class == "form_only"` and `mechanical_findings` is non-empty and `reply.verdict == "LOSSLESS"`, fails with `code="verbatim_violation"` so a draft with byte-changed protected blocks cannot pass as `LOSSLESS`.
    - Builds a `DocReviewReport(lens="fidelity", document_name=derived_rel_path, verdict=fidelity_reply.verdict, summary=fidelity_reply.summary, clusters=[], stages=[StageTrace(role="fidelity", ...)], draft_text=derived_reply.markdown, mechanical_findings=mechanical_findings, findings=fidelity_reply.findings)` and renders it with `render_report_markdown`.
    - Computes report path `f"reviews/{now.strftime('%Y-%m-%d')}-fidelity-{slugify_heading(Path(derived_rel_path).stem)}.md"` using the injected `clock` (default `lambda: datetime.now(UTC)`).
    - Atomically writes the fidelity report and the derived Markdown file (`atomic_write`), updates `manifest.canonical.sections = live_sections`, replaces or appends the `DerivedDoc` entry (preserving existing `renders` when updating an existing derived path, setting `built_from=BuiltFrom(commit=commit, sections={k: live_sections[k] for k in dict.fromkeys(derived_reply.used_sections)})`, `hash=hash_bytes(derived_bytes)`, and `fidelity=FidelityRecord(verdict=fidelity_reply.verdict, report=report_rel_path)`), writes `docset.yaml` via `write_docset`, and returns `DeriveResult` with `promotion_ready=(type_tag == "spec" and fidelity_reply.verdict == "LOSSLESS" and not mechanical_findings)`.
- `clutch/__main__.py`:
  - Update the `doc` group description and epilog to list `derive` alongside `facets`, `render`, and `status`.
  - Add `doc derive` via `_command` with positional `docset` (`Path`), `--type` (required), `--audience` (required), `--tone` (default `"default"`), `--out` (optional relative path string), `--examples` (`nargs="*"`, `type=Path`, default `()`), `--discard-edits` (`action="store_true"`), and `--json` (`action="store_true"`).
  - Keep `doc facets`, `doc render`, and `doc status` before config load; route `doc derive` through `handlers["doc"]` after config load, constructing `Driver` from `build_control(checkout).providers` + `_preflighted_llm` (closing `session` in `finally`), resolving `commit` from `checkout.git.rev_parse(checkout.repo, "HEAD")` (falling back to `None` on `GitError`), calling `derive_document` without taking the writer lock, printing JSON when `--json` else `doc derive: <derived_path> (<fidelity_verdict>)`, returning 0 on success and 2 via `_fail("doc derive", ...)` on `DocDeriveError`.
- `README.md`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`: document `clutch doc derive` in the verb tables (`docs/how-clutch-works.md#2.1 Verbs`, `clutch/docs/host-running.md`, `README.md`) and explain `doc_derive`, derive classes, fidelity gating, and `spec` promotion in `docs/how-clutch-works.md#15. Documents`.
- `tests/integration/test_closed_sets.py`: add `"doc_derive"` to the expected `specs.ENGINE_LLM_SURFACES` set.
- `tests/unit/test_doc_derive.py` and `tests/integration/test_doc_derive.py`: new unit and integration test modules.

### Scope out
- `doc_fold`, `clutch doc apply`, and `clutch doc derive --stale` — owned by `doc-fold-apply` (row 82).
- `doc_draft` and `clutch prompt doc-plan` — owned by `doc-draft` (row 84).
- `automatable` review lens — owned by `doc-lens-automatable` (row 80).
- `clutch_doc_*` MCP tools and dashboard UI controls — owned by `mcp-doc-tools` (row 245).
- Moving existing `docs/*-plan.md` files into doc sets — owned by `plans-into-docsets` (row 86).
- Any edits to `clutch/docs_agent/docset.py`, `clutch/docs_agent/facets.py`, or `clutch/docs_agent/review.py` (all required primitives already exist on `main`).

## Scope fence
- clutch/specs/__init__.py
- clutch/specs/doc/derive.md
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
- tests/unit/test_doc_derive.py
- tests/integration/test_doc_derive.py

## Acceptance criteria
1. `clutch/specs/doc/derive.md` exists, declares `llm_surface: doc_derive`, `tier: high`, `effort: high`, `version: "1.0"`, and passes `lint_spec` and `load_spec` with `ENGINE_LLM_SURFACES` containing `"doc_derive"`, `spec_relpath("doc_derive") == "doc/derive.md"`, and `spec_version("doc_derive") == "1.0"` (not raising `FileNotFoundError` for `doc_derive.md`), checked by `./dev.py test tests/unit/test_doc_derive.py tests/integration/test_doc_derive.py tests/integration/test_closed_sets.py`.
2. `"doc_derive"` is present in `clutch/observe.py::STEP_NAMES`, `clutch/help.py` step topics (resolving cleanly against `docs/how-clutch-works.md#15-documents`), `vscode-clutchwork/extension.js` `icons` with a distinct codicon, and `clutch/ui/app.js` `shapes`, checked by `./dev.py test tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/integration/test_step_icons.py tests/integration/test_help.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py`.
3. `clutch/docs_agent/derive.py::classify_derive` and `fidelity_codes_for` classify `type == "spec"` or same-audience derivations as `"form_only"` (all 6 codes: `DROPPED`, `ALTERED`, `INVENTED`, `RESOLVED AMBIGUITY`, `VERBATIM VIOLATION`, `BROKEN REFERENCE`) and different-audience non-spec derivations as `"audience_change"` (only `INVENTED`, `ALTERED`, `RESOLVED AMBIGUITY`, not `DROPPED`), and `can_promote_spec` returns `True` only when `type == "spec"`, `fidelity_verdict == "LOSSLESS"`, `mechanical_findings == []`, and `human_reviewed_diff=True` (returning `False` if any one of those four conditions is false), checked by `./dev.py test tests/unit/test_doc_derive.py`.
4. `clutch/docs_agent/derive.py::check_derived_reply` rejects unknown canonical section slugs in `used_sections` (`doc_used_sections`), rejects a `"spec"` derivation missing or reordering any canonical heading (`doc_sections`), rejects a `"plan"` derivation missing or reordering required plan headings (`doc_sections`), and returns `[]` for valid replies (not passing when a section is missing or unknown), checked by `./dev.py test tests/unit/test_doc_derive.py`.
5. `clutch/docs_agent/derive.py::derive_document` executes isolated `doc_derive` followed by isolated `doc_review` (reusing `review/compression`'s `fidelity` role) with no conduct files or `reviews/` reports staged; re-prompts when `doc_derive` cites an unknown section or drops a `spec` heading; for `"form_only"` runs `check_protected_regions`, stages `protected-regions-diff.json`, and rejects a `LOSSLESS` verdict when mechanical protected-region violations exist; for `"audience_change"` rejects a `DROPPED` finding code via `doc_fidelity_class` and accepts `INVENTED` / `ALTERED` / `RESOLVED AMBIGUITY`; refuses to overwrite a `diverged` or `stale+diverged` derived file unless `discard_edits=True`; writes the derived Markdown and `reviews/<date>-fidelity-<slug>.md` report; updates `docset.yaml` with `built_from`, `hash`, `fidelity`, and preserved `renders` so `docset_status` reports `current`, checked by `./dev.py test tests/unit/test_doc_derive.py tests/integration/test_doc_derive.py`.
6. `clutch doc derive` CLI parses `<docset>`, `--type`, `--audience`, `--tone`, `--out`, `--examples`, `--discard-edits`, and `--json`, returns 0 printing `doc derive: <derived_path> (<fidelity_verdict>)` (or valid JSON with `--json`) on success, returns 2 with an actionable message on `DocDeriveError`, keeps `clutch doc facets`, `clutch doc render`, and `clutch doc status` working without `config.yaml`, and passes CLI help validation, checked by `./dev.py test tests/unit/test_doc_derive.py tests/unit/test_main_help.py tests/integration/test_doc_derive.py`.
7. `tests/unit/test_doc_derive.py` reads and writes disk only under `tmp_path` (no repo-file reads, subprocesses, or network calls) and exercises added lines in `clutch/docs_agent/derive.py`, `clutch/__main__.py`, `clutch/specs/__init__.py`, `clutch/observe.py`, and `clutch/help.py` through injected seams (`specs_dir`, `doc_specs_dir`, `clock`, `driver`) so existing coverage floors pass without editing `test-gate.toml`; `README.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md` (`## 2.1 Verbs` and `## 15. Documents`) document `clutch doc derive`, checked by `./dev.py test tests/unit/test_doc_derive.py tests/integration/test_doc_derive.py`.

## Verification
```
./dev.py test tests/unit/test_doc_derive.py tests/unit/test_specs.py tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/unit/test_main_help.py tests/integration/test_doc_derive.py tests/integration/test_closed_sets.py tests/integration/test_step_icons.py tests/integration/test_help.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard_history.py
```

## Definition of rejected
- `derive_document` runs `doc_derive` or `doc_review` without `isolated=True`, stages conduct files (`CLAUDE.md` / `AGENTS.md`) or `reviews/` reports into `isolated_inputs`, or overwrites a `diverged` / `stale+diverged` derived file when `discard_edits=False`.
- A `"form_only"` derivation accepts `LOSSLESS` despite mechanical protected-region violations, or an `"audience_change"` derivation counts `DROPPED` as a fidelity violation instead of restricting to `INVENTED`, `ALTERED`, and `RESOLVED AMBIGUITY`.
- `can_promote_spec` returns `True` without `LOSSLESS`, zero mechanical violations, and `human_reviewed_diff=True`.
- `derive_document` fails to write the fidelity report or fails to record `fidelity: {verdict, report}`, `built_from`, and `hash` in `docset.yaml`, or drops existing `renders` on re-derivation.
- `clutch doc facets`, `clutch doc render`, or `clutch doc status` begins requiring `config.yaml`.
- Any new unit test under `tests/unit/` reads a tracked repository file instead of `tmp_path`/fakes, or any new test is added to one of the 7 hot test files.

## Time budget
- expected: 15m
- stuck: 30m
