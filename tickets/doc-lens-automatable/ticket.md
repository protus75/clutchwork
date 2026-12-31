---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- doc-review-runner
- fence-overlap

## Context
- docs/document-agent/plan.md#4.3 The AI Automatable lens, and how it compares with BuildIt
- docs/document-agent/review/AutomatableReview.md
- docs/CLUTCH_FEEDBACK.md#3. Deterministic vs. Model-Judgment Split (`doc-lens-automatable`)
- clutch/docs_agent/facets.py::FACET_TAGS
- clutch/docs_agent/facets.py::_stage
- clutch/docs_agent/review.py::DocReviewReport
- clutch/docs_agent/review.py::parse_lens_sections
- clutch/docs_agent/review.py::run_doc_review
- clutch/docs_agent/review.py::render_report_markdown
- clutch/tickets.py::fences_overlap
- clutch/tickets.py::lint_memory
- clutch/tickets.py::template
- clutch/requisition.py::FIRST_REVIEW
- clutch/requisition.py::review_ticket
- clutch/seams.py::FileSystem
- docs/how-clutch-works.md#15. Documents
- tests/unit/test_doc_lenses.py::CASES

## On-demand
- tests/integration/test_doc_facet_registry.py

## Goal / Why
Deliver release `0.9.0` roadmap row 80 (`doc-lens-automatable`): add the shipped `review/automatable` lens facet from `docs/document-agent/review/AutomatableReview.md`, generic Stage 0 and intermediate mechanical stage support (`kind: "mechanical"`) in `clutch/docs_agent/facets.py` and `clutch/docs_agent/review.py`, the deterministic `ticket_lint` mechanical stage in `clutch/docs_agent/automatable.py` calling real `clutch/tickets.py` lint (`lint_memory` / `validate_ticket` + `lint_findings`) and `fences_overlap`, consensus `automation_ratio` calculation, authoring-contract `guide_sha256` recording, and opt-in `deep=True` (`requisition_review`) execution.

Without this lens and mechanical stage split, document reviews cannot run deterministic Stage 0 pre-passes before isolated model calls (`docs/CLUTCH_FEEDBACK.md` §3) or measure whether a design document can be carried to merged code as lint-clean, machine-verifiable Clutch tickets without human decisions.

## Boundary contract
### Mechanical stage declaration and `review/automatable` facet registration
- disposition: extend
- owner: clutch/docs_agent/facets.py, clutch/specs/doc/facets/review/automatable.md
- consumers: clutch/docs_agent/review.py, clutch/docs_agent/docset.py, clutch/__main__.py (`clutch doc facets`)
- observable change: extend `clutch/docs_agent/facets.py::_stage` to accept optional `kind` in `("llm", "mechanical")` (defaulting to `"llm"`, preserving `count >= 1` and rejecting unknown keys or unknown `kind` values); add `"automatable"` to `FACET_TAGS["review"]`; ship `clutch/specs/doc/facets/review/automatable.md` (`version: "1.0"`, `applies_to: [review]`, `source: docs/document-agent/review/AutomatableReview.md`, `params: {PLAN_PATH: document, GUIDE_PATH: guide, PHASE_SCOPE: required}`, stages `dry_run_author` -> mechanical `ticket_lint` -> `synthesis`, and verdicts `[AUTOMATABLE, AUTOMATABLE-WITH-GATES, NOT AUTOMATABLE AS WRITTEN]`).
- compatibility: existing lens declarations without `kind` default to `"llm"`; existing `count < 1` and invalid-stage refusals in `test_doc_facet_registry.py` remain unchanged; `clutch doc facets --json` reports `review: 8` (the seven existing review lenses plus `automatable`).
- acceptance: `load_facet("review/automatable")` and `resolve_selection("review", {"review": "automatable"})` succeed, `parse_facet` accepts `kind: "mechanical"` and refuses unknown `kind` values, `tests/integration/test_doc_facet_registry.py` passes with `"review": 8`, and `tests/unit/test_doc_lenses.py` (`test_aliases`) and `tests/integration/test_doc_lenses.py` (`test_review_listing_and_selection`) pass with `automatable` in `CASES`.
- tests: new unit and integration tests in `tests/unit/test_doc_lens_automatable.py` and `tests/integration/test_doc_lens_automatable.py`, updated count pin in `tests/integration/test_doc_facet_registry.py`, updated `CASES` entry in `tests/unit/test_doc_lenses.py`, and unchanged `tests/unit/test_doc_facet_registry.py`.
- post-merge source of truth: clutch/docs_agent/facets.py, clutch/specs/doc/facets/review/automatable.md

### Stage 0 / intermediate mechanical stage execution and report metadata
- disposition: extend
- owner: clutch/docs_agent/review.py
- consumers: clutch/docs_agent/automatable.py, upcoming web/document lenses (`doc-lenses-from-owner-prompts`, `mcp-doc-tools`)
- observable change: extend `parse_lens_sections` to skip requiring `## Role: <role>` for stages with `kind == "mechanical"`; extend `DocReviewReport` with optional `guide_sha256: str | None = None`, `automation_ratio: float | None = None`, and `mechanical_facts: dict[str, object] | None = None`; extend `run_doc_review` with optional keyword-only `guide_text: str | None = None`, `repo: Path | None = None`, `deep: bool = False`, `mechanical_stages: Mapping[str, Callable[..., Any]] | None = None`, `scratch_root: Path | None = None`, and `fs: FileSystem | None = None` to support `"guide"` param/sees staging (recording `guide_sha256`), execute `kind == "mechanical"` stages (at Stage 0 or between model stages) with zero LLM calls and stage their compact JSON `IsolatedInput` files for downstream isolated model stages, refuse unknown mechanical stage roles with `DocReviewError`, and record `automation_ratio` and `mechanical_facts` on `DocReviewReport`; extend `render_report_markdown` to emit `Guide SHA-256` and `Automation ratio` lines only when non-`None`.
- compatibility: all new `run_doc_review` parameters and `DocReviewReport` fields are optional with `None`/`False` defaults; existing callers and Markdown reports without guide/automation metadata stay unchanged.
- acceptance: Stage 0 mechanical pre-pass runs before any model call with zero LLM calls and stages compact JSON into the isolated model stage's `isolated_inputs`, unknown mechanical roles raise `DocReviewError`, and existing `test_doc_review_runner.py` unit and integration tests pass unchanged.
- tests: new unit and integration tests in `tests/unit/test_doc_lens_automatable.py` and `tests/integration/test_doc_lens_automatable.py`, plus unchanged `tests/unit/test_doc_review_runner.py` and `tests/integration/test_doc_review_runner.py`.
- post-merge source of truth: clutch/docs_agent/review.py

### Automatable lens models, mechanical ticket-lint stage, fence-overlap estimate, and automation ratio
- disposition: create
- owner: clutch/docs_agent/automatable.py
- consumers: clutch/docs_agent/review.py, tests/unit/test_doc_lens_automatable.py, tests/integration/test_doc_lens_automatable.py
- closest existing: `clutch/docs_agent/review.py` (generic stage runner only, no ticket-lint or oracle/gate ledger models) and `clutch/tickets.py` (single-ticket lint and `fences_overlap` primitives, no multi-author consensus or automation ratio)
- earning reason: isolates the Automatable lens reply schemas, authoring-contract bundle/hashing, multi-set ticket linting over `clutch/tickets.py`, pairwise `fences_overlap` estimation, consensus `automation_ratio`, and opt-in `deep` `requisition_review` orchestration from the generic `review.py` runner so `review.py` stays lens-agnostic.
- observable change: add `clutch/docs_agent/automatable.py` providing `DraftTicket`, `OracleEntry`, `HumanGateEntry`, `InventedDecisionEntry`, `AutomatableAuthorReply`, `TicketLintRecord`, `AuthorSetLintFacts`, `AutomatableMechanicalFacts`, `build_authoring_contract`, `compute_automation_ratio`, and `run_ticket_lint_stage`.
- compatibility: additive module in `clutch/docs_agent/`; never copies ticket-lint or fence-overlap rules (calls `clutch.tickets.lint_memory`, `clutch.tickets.fences_overlap`, `clutch.tickets.template`, and `clutch.requisition.review_ticket` directly) and never writes `tickets/` into a host `repo`.
- acceptance: `run_ticket_lint_stage` catches real grammar/cycle/context/time-budget lint errors via `lint_memory`, computes pairwise fence overlaps via `fences_overlap`, computes `automation_ratio` as the consensus share of deliverables covered in at least `min(2, len(sets))` author sets by lint-clean tickets with zero `"none"` oracles, records `guide_sha256`, and runs `requisition_review` on lint-clean tickets only when `deep=True`.
- tests: unit tests in `tests/unit/test_doc_lens_automatable.py` (using `tmp_path`, injected `guide_text`, and in-memory fakes) and integration tests in `tests/integration/test_doc_lens_automatable.py`.
- post-merge source of truth: clutch/docs_agent/automatable.py

## Scope in / Scope out
### Scope in
- `clutch/docs_agent/facets.py`:
  - Add `"automatable"` to `FACET_TAGS["review"]`.
  - Extend `_stage` to accept optional `kind` in `("llm", "mechanical")` (default `"llm"`) while preserving `count >= 1` and rejecting unknown keys or invalid `kind` values.
- `clutch/specs/doc/facets/review/automatable.md`:
  - Create the shipped `review/automatable` lens facet (`version: "1.0"`, no `clutch:meta` block, `applies_to: [review]`, `source` set to the AutomatableReview prompt path from `## Context`, `params: {PLAN_PATH: document, GUIDE_PATH: guide, PHASE_SCOPE: required}`, `verdicts: [AUTOMATABLE, AUTOMATABLE-WITH-GATES, NOT AUTOMATABLE AS WRITTEN]`).
  - Declare three stages:
    1. `{role: dry_run_author, count: 3, isolated: true, sees: [document, guide]}`
    2. `{role: ticket_lint, count: 1, isolated: true, sees: [stage.0], kind: mechanical}`
    3. `{role: synthesis, count: 1, isolated: true, sees: [document, guide, stage.0, stage.1]}`
  - Include `## Role: dry_run_author` and `## Role: synthesis` carrying the verbatim prompts from the AutomatableReview source prompt in `## Context`, plus `## Schema: dry_run_author` and `## Schema: synthesis` describing the structured JSON fields.
- `clutch/docs_agent/automatable.py`:
  - Define frozen Pydantic models (`FrozenModel`):
    - `DraftTicket(stem: NonBlank, deliverable: NonBlank, markdown: NonBlank)`
    - `OracleEntry(ticket_stem: NonBlank, criterion: NonBlank, oracle: Literal["test", "command", "path-exists", "lint", "none"], how: NonBlank)`
    - `HumanGateEntry(step: NonBlank, section: NonBlank, gate_class: Literal["credential", "external", "judgment", "data", "irreversible"], placement: NonBlank)`
    - `InventedDecisionEntry(decision: NonBlank, section: NonBlank, chose: NonBlank, decision_class: Literal["missing", "ambiguous", "contradictory", "deliberate-freedom"])`
    - `AutomatableAuthorReply(PanelistReply)` adding `tickets: list[DraftTicket]`, `oracle_ledger: list[OracleEntry]`, `human_gate_ledger: list[HumanGateEntry]`, and `invented_decisions_ledger: list[InventedDecisionEntry]` (keeping `summary`, `verdict`, and `findings` compatible with `PanelistReply` and `findings_union`).
    - `TicketLintRecord`, `AuthorSetLintFacts`, and `AutomatableMechanicalFacts` capturing per-ticket lint results, ticket/lint-clean counts, oracle counts by class, human-gate counts by class, pairwise fence-overlap pairs/count, optional `deep` requisition-review verdicts, `deliverable_coverage`, and `automation_ratio`.
  - Implement `build_authoring_contract(*, guide_text: str | None = None) -> tuple[IsolatedInput, str]`: when `guide_text is None`, reads the shipped host authoring guide (`host-authoring` under `clutch/docs/`) and appends rendered ticket skeletons from `clutch.tickets.template(kind)` for each kind in `clutch.tickets.KINDS`; when `guide_text` is supplied (unit-test seam), uses it directly; returns `(IsolatedInput("authoring-contract.md", data), hashlib.sha256(data).hexdigest())`.
  - Implement `compute_automation_ratio(author_sets: Sequence[AuthorSetLintFacts]) -> float`: collects all distinct deliverables (normalized by stripped/casefolded key) across author sets; a deliverable is automatable-clean in an author set iff at least one ticket in that set serves it and every ticket serving it in that set is lint-clean, has at least one `oracle_ledger` entry, and has zero `oracle == "none"` entries; returns the fraction of deliverables automatable-clean in at least `min(2, len(author_sets))` sets (`0.0` when no deliverables exist).
  - Implement `async def run_ticket_lint_stage(*, index: int, role: str, inputs: Sequence[IsolatedInput], prior_replies: Mapping[str, Sequence[PanelistReply]], document_name: str, document_text: str, repo: Path | None, scratch_root: Path | None, fs: FileSystem, deep: bool, driver: Driver, specs_dir: Path, tier: AgentTier, run_seq: int, guide_sha256: str | None) -> tuple[list[IsolatedInput], dict[str, object], float]`:
    - Reads the non-dropped `AutomatableAuthorReply` list from `prior_replies["stage.0"]` (raising `DocReviewError` if missing).
    - Resolves `lint_repo`: uses `repo` directly when `repo is not None` (without creating any scratch directory or writing `tickets/` into `repo`); raises `DocReviewError` naming `repo` and `scratch_root` when both `repo` and `scratch_root` are `None` (never falling back to `/tmp`); when `repo is None` and `scratch_root is not None`, creates `lint_repo = scratch_root / f"ticket-lint-{uuid4().hex}"`, stages `document_name` with `document_text.encode("utf-8")` via `fs.mkdir` and `fs.write`, and removes `lint_repo` via `fs.rmtree` in a `finally` block after both linting and any `deep=True` calls finish.
    - For each author reply, builds `known_stems` from that set's ticket stems and runs `clutch.tickets.lint_memory(..., repo=lint_repo, evidence=False)` in two passes so cross-ticket `Depends on` and `Runs before` cycles across the set are caught by real `validate_ticket`, and `lint_findings` runs on every parsed ticket.
    - Runs `clutch.tickets.fences_overlap(a, b, shared=(), rerun=())` over every sorted pair `(a, b)` of parsed tickets in each set to record `overlapping_pairs` and `overlap_count`.
    - When `deep=True`, runs `clutch.requisition.review_ticket` for each lint-clean ticket with an incrementing 1-based `call_seq`: `review_ticket(driver, repo=lint_repo, stem=ticket.stem, text=draft.markdown, specs_dir=specs_dir, coverage_map=None, tier=tier, stem_slot=f"doc_review/{document_name}/m{member_idx}/{ticket.stem}", run_seq=run_seq, attempt=index + 1, call_seq=call_seq, expected_budget="surface", prior=FIRST_REVIEW, key_scope=f"doc_review:{document_name}:m{member_idx}")` (importing `FIRST_REVIEW` from `clutch.requisition`, never mutating `repo`), attaching each ticket's verdict and findings to its `TicketLintRecord`; when `deep=False`, makes zero `requisition_review` calls.
    - Returns `(files, facts_dict, automation_ratio)` where `files` contains `IsolatedInput(f"stage-{index}/mechanical-facts.json", ...)` for downstream synthesis.
- `clutch/docs_agent/review.py`:
  - Update `parse_lens_sections` so stages with `kind == "mechanical"` do not require a `## Role: <role>` section.
  - Add optional fields `guide_sha256: str | None = None`, `automation_ratio: float | None = None`, and `mechanical_facts: dict[str, object] | None = None` to `DocReviewReport`.
  - Extend `run_doc_review` with optional keyword-only `guide_text: str | None = None`, `repo: Path | None = None`, `deep: bool = False`, `mechanical_stages: Mapping[str, Callable[..., Any]] | None = None`, `scratch_root: Path | None = None`, and `fs: FileSystem | None = None`:
    - When `facet.params` declares a `"guide"` parameter or any stage lists `"guide"` in `sees`, call `build_authoring_contract(guide_text=guide_text)`, map `"guide"` params to `"authoring-contract.md"`, stage that `IsolatedInput` only for stages declaring `"guide"` in `sees`, and record `guide_sha256` on `DocReviewReport`.
    - Support `kind == "mechanical"` stages anywhere in `facet.stages` (including Stage 0 before any model call and intermediate stages like `ticket_lint`): resolve handler from `mechanical_stages` (defaulting `"ticket_lint"` to `run_ticket_lint_stage`), raise `DocReviewError` with a paved road if no handler is registered for the role, execute without calling `driver.run` or `driver.run_panel` by invoking the handler (awaiting if awaitable) with explicit keyword arguments `index=index`, `role=role`, `inputs=inputs`, `prior_replies=stage_replies` (mapping each seen `"stage.<k>"` to its non-dropped replies), `document_name=document_name`, `document_text=document_text`, `repo=repo`, `scratch_root=scratch_root`, `fs=fs or LocalFileSystem()`, `deep=deep`, `driver=driver`, `specs_dir=root`, `tier=tier`, `run_seq=sequence`, `guide_sha256=guide_sha256`; unpack the handler's returned `(files, facts_dict, ratio)` tuple, store `(list(files), [])` under `outputs[f"stage.{index}"]` so downstream stages seeing `stage.<index>` receive those `IsolatedInput` files, merge `facts_dict` into `mechanical_facts` and update `automation_ratio` when `ratio is not None`, and append `StageTrace(role=role, members=[], panel=None, verdict=None)`.
    - Use `AutomatableAuthorReply` as `emits` for `dry_run_author` stages (keeping `PanelistReply` / `SynthesisReply` for all other stages), record non-dropped replies per LLM stage for downstream mechanical stages, and include `automation_ratio` and `mechanical_facts` on `DocReviewReport`.
  - Update `render_report_markdown` to include `Guide SHA-256: <hash>` when `report.guide_sha256` is set and `Automation ratio: <ratio:.2f>` when `report.automation_ratio` is not `None`.
- `docs/how-clutch-works.md`: update `## 15. Documents` to document `review/automatable`, Stage 0 / intermediate `kind: "mechanical"` stages, the `ticket_lint` stage (`lint_memory`, `fences_overlap`, optional `deep` requisition review), `automation_ratio`, and `guide_sha256`.
- `tests/integration/test_doc_facet_registry.py`: update expected `"review"` count in `test_complete_listing` from `7` to `8` (seven existing review lenses plus `automatable`).
- `tests/unit/test_doc_lenses.py`: extend `CASES` with `"automatable"` (`(["dry_run_author", "synthesis"], {"PHASE_SCOPE": "required"}, "AUTOMATABLE")` — the `dry_run_author` and `synthesis` schema roles, the required `PHASE_SCOPE` param, and a valid verdict) so `test_aliases` and `tests/integration/test_doc_lenses.py::test_review_listing_and_selection` pass.
- `tests/unit/test_doc_lens_automatable.py`: new unit tests (strictly `tmp_path` + in-memory fakes only; zero repo file reads, zero `/tmp`, zero subprocesses/network) covering:
  - `facets.py::_stage` accepting `kind: "mechanical"` and `"llm"` and refusing invalid `kind`.
  - Stage 0 mechanical pre-pass split: a synthetic 2-stage lens (`kind: "mechanical"` at Stage 0 -> isolated model Stage 1 seeing `[document, stage.0]`) runs Stage 0 with zero LLM calls, passes `stage-0/mechanical-facts.json` into Stage 1's `isolated_inputs`, and records `StageTrace(members=[], panel=None, verdict=None)`; unknown mechanical role raises `DocReviewError`.
  - `run_ticket_lint_stage` catching real lint errors (missing section, bad time budget, cross-ticket `Depends on` cycle, missing `## Context` file), resolving `## Context` against `repo` vs. isolated `scratch_root` through the `FileSystem` seam (cleaning up the scratch subdirectory on exit), raising `DocReviewError` naming `scratch_root` when both `repo` and `scratch_root` are `None`, computing pairwise `fences_overlap`, and tallying oracle/human-gate counts.
  - `compute_automation_ratio` distinguishing lint-clean consensus coverage from single-author coverage, lint-failed tickets, and `"none"`-oracle criteria.
  - End-to-end `run_doc_review` for an automatable lens (using synthetic `tmp_path` specs and injected `guide_text`): stages `authoring-contract.md` only where `"guide"` is in `sees`, records `guide_sha256` and `automation_ratio`, runs zero `requisition_review` calls when `deep=False`, runs real `requisition_review` over `FakeLLM` on lint-clean tickets when `deep=True` without creating `tickets/` in `repo`, and renders `Guide SHA-256` and `Automation ratio` in `render_report_markdown`.
- `tests/integration/test_doc_lens_automatable.py`: new integration tests covering shipped `clutch/specs/doc/facets/review/automatable.md` loading/selection, shipped `build_authoring_contract()` content and SHA-256, and end-to-end `run_doc_review(..., lens="automatable", ...)` against shipped `automatable.md` and `doc/lens.md` using `FakeLLM`.

### Scope out
- Adding a `clutch doc review` CLI subcommand in `clutch/__main__.py` or MCP tools in `clutch/mcp.py` (deferred to `mcp-doc-tools`, row 245).
- Other owner review lenses (`scope`, `viability`, `buildability`, `compression`, `rules`, `web-page`, `web-set`; owned by `doc-lenses-from-owner-prompts`, row 79).
- Concrete host web-crawler/Playwright Stage 0 check implementations (host-defined via `mechanical_stages` / `render_artifacts`).
- Promoting an automatable consensus ticket set into `tickets/` or writing `docset.yaml` (owned by `doc-fold-apply` / `doc-draft`).
- Any edits to the 7 hot test files or `clutch/tickets.py` / `clutch/requisition.py`.

## Scope fence
- clutch/docs_agent/facets.py
- clutch/docs_agent/review.py
- clutch/docs_agent/automatable.py
- clutch/specs/doc/facets/review/automatable.md
- docs/how-clutch-works.md
- tests/integration/test_doc_facet_registry.py
- tests/unit/test_doc_lenses.py
- tests/unit/test_doc_lens_automatable.py
- tests/integration/test_doc_lens_automatable.py

## Acceptance criteria
1. `clutch/specs/doc/facets/review/automatable.md` loads via `load_facet("review/automatable")` and `resolve_selection("review", {"review": "automatable"})` with `version == "1.0"`, three stages (`dry_run_author`, mechanical `ticket_lint`, `synthesis`), and verdicts `["AUTOMATABLE", "AUTOMATABLE-WITH-GATES", "NOT AUTOMATABLE AS WRITTEN"]`, `tests/integration/test_doc_facet_registry.py::test_complete_listing` pins `"review": 8` (seven existing review lenses plus `automatable`), and `tests/unit/test_doc_lenses.py::CASES` includes `automatable` (`dry_run_author` and `synthesis` schema roles, required `PHASE_SCOPE` param, and a valid verdict) so `test_aliases` and `tests/integration/test_doc_lenses.py::test_review_listing_and_selection` pass rather than raising `FacetError` or failing on a missing lens (`./dev.py test tests/integration/test_doc_lens_automatable.py tests/integration/test_doc_facet_registry.py tests/unit/test_doc_lenses.py tests/integration/test_doc_lenses.py`).
2. `clutch/docs_agent/facets.py::_stage` accepts `kind: "mechanical"` and `kind: "llm"` while rejecting an invalid `kind` (e.g., `kind: "bogus"`) or `count: 0` with `FacetError`, rather than silently accepting invalid stage kinds or breaking existing `count >= 1` validation (`./dev.py test tests/unit/test_doc_lens_automatable.py tests/unit/test_doc_facet_registry.py`).
3. A lens with a Stage 0 `kind: "mechanical"` pre-pass executes Stage 0 with zero LLM calls, stages its `stage-0/mechanical-facts.json` `IsolatedInput` into the downstream isolated model stage's `isolated_inputs`, and records `StageTrace(members=[], panel=None, verdict=None)`, rather than calling the LLM for Stage 0 or omitting mechanical facts from Stage 1; an unregistered mechanical stage role raises `DocReviewError` rather than falling through to an LLM call (`./dev.py test tests/unit/test_doc_lens_automatable.py`).
4. `run_ticket_lint_stage` runs real `clutch.tickets.lint_memory` (catching missing sections, bad time budgets, missing `## Context` files, and cross-ticket `Depends on` cycles) and `clutch.tickets.fences_overlap` (reporting exact overlapping stem pairs), resolving `## Context` against `repo` when supplied without creating `tickets/` in `repo`, staging under `scratch_root` through `clutch.seams.FileSystem` and cleaning up when `repo is None`, and raising `DocReviewError` naming `scratch_root` when both `repo` and `scratch_root` are `None` rather than falling back to `/tmp` or duplicating lint rules (`./dev.py test tests/unit/test_doc_lens_automatable.py`).
5. `compute_automation_ratio` returns the exact fraction of deliverables covered in at least `min(2, len(sets))` author sets by lint-clean tickets whose criteria all have an oracle other than `"none"` (and at least one oracle entry), excluding deliverables covered by only one of three sets, lint-failed tickets, or `"none"`-oracle criteria (`./dev.py test tests/unit/test_doc_lens_automatable.py`).
6. `run_doc_review` for `automatable` stages `authoring-contract.md` only in stages that declare `"guide"` in `sees`, records `guide_sha256` and `automation_ratio` on `DocReviewReport` and in `render_report_markdown`, makes zero `requisition_review` calls when `deep=False`, and runs `clutch.requisition.review_ticket` on each lint-clean ticket when `deep=True` without mutating `repo` (`./dev.py test tests/unit/test_doc_lens_automatable.py tests/integration/test_doc_lens_automatable.py`).
7. Existing doc facet registry, doc lens, and doc review runner tests pass without regression (`./dev.py test tests/unit/test_doc_facet_registry.py tests/integration/test_doc_facet_registry.py tests/unit/test_doc_lenses.py tests/integration/test_doc_lenses.py tests/unit/test_doc_review_runner.py tests/integration/test_doc_review_runner.py`).
8. `docs/how-clutch-works.md` section `## 15. Documents` documents `review/automatable`, `kind: "mechanical"` Stage 0 / intermediate stages, `ticket_lint`, `automation_ratio`, and `guide_sha256`, and `ruff check` passes cleanly (`uv run ruff check clutch/docs_agent/ tests/unit/test_doc_lens_automatable.py tests/integration/test_doc_lens_automatable.py tests/integration/test_doc_facet_registry.py tests/unit/test_doc_lenses.py`).

## Verification
```
./dev.py test tests/unit/test_doc_lens_automatable.py tests/integration/test_doc_lens_automatable.py tests/unit/test_doc_facet_registry.py tests/integration/test_doc_facet_registry.py tests/unit/test_doc_lenses.py tests/integration/test_doc_lenses.py tests/unit/test_doc_review_runner.py tests/integration/test_doc_review_runner.py
uv run ruff check clutch/docs_agent/ tests/unit/test_doc_lens_automatable.py tests/integration/test_doc_lens_automatable.py tests/integration/test_doc_facet_registry.py tests/unit/test_doc_lenses.py
```

## Definition of rejected
- Ticket linting or fence-overlap checks are reimplemented instead of calling `clutch/tickets.py::lint_memory` (or `validate_ticket` + `lint_findings`) and `clutch/tickets.py::fences_overlap`.
- A `kind: "mechanical"` stage invokes an LLM or fails to stage its JSON facts into downstream isolated model stages.
- Any dry-run ticket or scratch file is written into `repo/tickets/` or `/tmp`, `run_ticket_lint_stage` bypasses `clutch.seams.FileSystem` or falls back to `/tmp` instead of raising `DocReviewError` when both `repo` and `scratch_root` are `None`, or any test in `tests/unit/test_doc_lens_automatable.py` reads a tracked repo file directly from disk instead of using `tmp_path` / injected seams.
- `deep=False` makes any `requisition_review` call, or `deep=True` skips `clutch/requisition.py::review_ticket` for lint-clean tickets.
- Any existing test in `test_doc_facet_registry.py` or `test_doc_review_runner.py` is weakened or fails.

## Time budget
- expected: 15m
- stuck: 30m
