---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- doc-facet-registry
- isolated-readonly-call
- panel-combiners

## Context
- docs/document-agent/plan.md#3. Surfaces and isolation
- docs/document-agent/plan.md#4. Review lenses
- docs/CLUTCH_FEEDBACK.md#4.3 Systemic Root-Cause Grouping
- clutch/artifacts.py::Finding
- clutch/artifacts.py::ReviewVerdict
- clutch/panel.py::PanelMember
- clutch/panel.py::PanelFacts
- clutch/panel.py::MergedFinding
- clutch/panel.py::findings_union
- clutch/stages.py
- clutch/scorecard.py
- clutch/specs/__init__.py::ENGINE_LLM_SURFACES
- clutch/specs/__init__.py::load_spec
- clutch/driver.py::LlmStage
- clutch/driver.py::Driver.run_panel
- clutch/docs_agent/facets.py::FacetSpec
- clutch/docs_agent/facets.py::resolve_selection
- clutch/observe.py::STEP_NAMES
- clutch/help.py
- clutch/ui/app.js
- docs/how-clutch-works.md#15. Documents

## On-demand
- clutch/providers.py
- vscode-clutchwork/extension.js
- tests/integration/test_closed_sets.py

## Goal / Why
Deliver release `0.9.0` roadmap row 78 (`doc-review-runner`): add the generic `doc_review` LLM surface over `clutch/specs/doc/lens.md`, the multi-stage document review runner in `clutch/docs_agent/review.py` built on `Driver.run_panel` and `clutch/panel.py`, the location/verdict/accounting reply gates and structured/Markdown report, and `docs/CLUTCH_FEEDBACK.md` §4.3 `scope: "systemic" | "page"` root-cause finding rollup in `clutch/panel.py::findings_union`.

Without this runner, document review lenses (`doc-lenses-from-owner-prompts`, `doc-lens-automatable`) have no engine surface, no stage orchestrator over isolated read-only panels, no accounting gate preventing synthesis from silently dropping panelist findings, and no systemic root-cause grouping in `findings_union`.

## Boundary contract
### Document review surface and spec resolution
- disposition: extend
- owner: clutch/specs/__init__.py, clutch/providers.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- consumers: clutch/docs_agent/review.py, clutch/providers.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- observable change: add `"doc_review"` to `ENGINE_LLM_SURFACES`, `STEP_NAMES` (`"Doc review"`), a separate `_add("step", {"doc_review": "Runs a document review lens stage."}, "15. Documents")` entry in `clutch/help.py` (resolving to `docs/how-clutch-works.md#15-documents`), `vscode-clutchwork/extension.js` `icons` (`doc_review_start`/`doc_review_ok`/`doc_review_failed` using codicon `book`), and `clutch/ui/app.js` `shapes` (`doc_review`, populating `stepIcons` with `doc_review_start`, `doc_review_ok`, and `doc_review_failed` alongside `review_visual`); add `SURFACE_SPEC_PATHS` and `spec_relpath(surface)` in `clutch/specs/__init__.py` mapping `"doc_review"` to `"doc/lens.md"`; update `clutch/providers.py::spec_version(surface, *, specs_dir=None)` and `start_data["engine"]["spec"]` to use `spec_relpath(surface)`; add `clutch/specs/doc/lens.md` (`llm_surface: doc_review`, `tier: high`, `effort: high`, `version: "1.0"`).
- compatibility: existing surfaces keep `<surface>.md` resolution and existing `spec_version(surface)` callers work unchanged.
- acceptance: `lint_spec` accepts `clutch/specs/doc/lens.md`, `spec_relpath("doc_review") == "doc/lens.md"`, `spec_version("doc_review")` returns `"1.0"`, and `test_step_names_cover_surfaces.py`, `test_step_icons.py`, `test_mcp_app_dashboard.py`, `test_help.py`, and `test_closed_sets.py` pass.
- tests: new unit and integration tests in `tests/unit/test_doc_review_runner.py` and `tests/integration/test_doc_review_runner.py`, updated closed-set pin in `tests/integration/test_closed_sets.py`, and existing dynamic parity tests passing unchanged (`test_step_names_cover_surfaces.py`, `test_step_icons.py`, `test_mcp_app_dashboard.py`, `test_help.py`).
- post-merge source of truth: clutch/specs/__init__.py, clutch/specs/doc/lens.md, clutch/providers.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js

### Systemic root-cause finding fields, verdictless panel members, and `findings_union` rollup
- disposition: extend
- owner: clutch/artifacts.py, clutch/panel.py
- consumers: clutch/stages.py, clutch/scorecard.py, clutch/docs_agent/review.py
- observable change: add optional fields `scope: Literal["systemic", "page"] | None = None`, `root_path: NonBlank | None = None`, and `affected_count: Annotated[int, Field(ge=1)] | None = None` to `Finding` with validation (`root_path` requires `scope in ("systemic", "page")`; `affected_count` requires `scope == "systemic"`) and serialization that omits `scope`, `root_path`, and `affected_count` when they are `None` (emitting them only when non-`None`); change `PanelMember.verdict` from `NonBlank` to `NonBlank | None = None` so a member whose stage gives no verdict is recorded as `verdict=None` (no sentinel string); `PanelFacts.verdict_counts` counts only members whose `verdict is not None` (an all-verdictless panel records `verdict_counts == {}`); add `affected_paths: list[str] = Field(default_factory=list)` to `MergedFinding`; extend `findings_union` so findings with non-null `root_path` collapse by `(code, root_path)` into one `scope="systemic"` finding (`path=root_path`, `root_path=root_path`, `affected_count=max(len(affected_paths), max_reported_affected_count)`) while preserving distinct per-page paths in `MergedFinding.affected_paths`, per-page messages, and panel-member attribution in `MergedFinding.members`; add optional `verdict_order: Sequence[str] | None = None` to `findings_union` for safest-first verdict selection over arbitrary closed verdict vocabularies (defaulting to the existing `approve` < `snag` < `rma` order); verdict selection considers only replies whose `verdict is not None`, and when no reply carries a verdict `findings_union` returns a combined reply with `verdict=None`.
- compatibility: all three `Finding` fields, `PanelMember.verdict`'s `None` default, `MergedFinding.affected_paths`, and `verdict_order` default to `None` / `[]`, and `Finding` omits `scope`, `root_path`, and `affected_count` from serialized output when `None`; existing callers (`clutch/stages.py`, `clutch/scorecard.py`, `review.md` JSON output) always pass a nonblank `verdict`, so existing `Finding`, `ReviewVerdict`, `PanelMember`, `PanelFacts.verdict_counts`, `findings_union`, and `scorecard` behavior and serialized `review.md` JSON are byte-identical.
- acceptance: `findings_union` collapses repeated page findings sharing `(code, root_path)` into one systemic finding with `affected_count`, `affected_paths`, per-page messages, and member indexes preserved, while non-`root_path` findings keep exact existing `(code, path)` + `line` behavior and byte-identical JSON serialization; an all-verdictless panel yields `verdict=None` and `verdict_counts == {}`.
- tests: unit tests in `tests/unit/test_doc_review_runner.py` and existing `tests/unit/test_panel_combiners.py` and `tests/unit/test_review_panel_use.py` (regression-run only).
- post-merge source of truth: clutch/artifacts.py, clutch/panel.py

### Document review runner
- disposition: create
- owner: clutch/docs_agent/review.py
- consumers: upcoming lens and CLI/MCP tickets (`doc-lenses-from-owner-prompts`, `doc-lens-automatable`, `mcp-doc-tools`)
- closest existing: `clutch/stages.py::review` (hardcoded to code-diff `ReviewVerdict` and repo worktree) and `clutch/docs_agent/facets.py` (facet registry/loader only, no stage execution or reply gating)
- earning reason: owns the multi-stage isolated document review orchestration (lens role/schema parsing, `doc_review` stage execution over `Driver.run_panel`/`Driver.run`, location/verdict/accounting gates, `DocReviewReport`, and Markdown report rendering) consumed by all document review lenses and CLI/MCP entrypoints.
- observable change: add `clutch/docs_agent/review.py` providing `DocReviewError`, `DocFinding`, `PanelistReply`, `SynthesisCluster`, `DroppedFinding`, `SynthesisReply`, `StageTrace`, `DocReviewReport`, `parse_lens_sections`, `check_locations`, `check_verdict`, `check_accounting`, `run_doc_review`, and `render_report_markdown`.
- compatibility: additive module in `clutch/docs_agent/`.
- acceptance: `run_doc_review` executes multi-stage panel-then-synthesis lenses and direct `findings_union` panel lenses via `Driver.run_panel`/`Driver.run` with `isolated=True` and declared `IsolatedInput` files, enforces location/verdict/accounting gates via `LlmStage.review` (triggering `Driver` re-prompts on failure), requires a verdict only from the final stage, ranks synthesis clusters (blocking first, then descending agreement), and renders a Markdown report with model/provider attribution.
- tests: unit tests in `tests/unit/test_doc_review_runner.py` (using `tmp_path` and in-memory fakes) and integration tests in `tests/integration/test_doc_review_runner.py`.
- post-merge source of truth: clutch/docs_agent/review.py

## Scope in / Scope out
### Scope in
- `clutch/specs/__init__.py`: add `"doc_review"` to `ENGINE_LLM_SURFACES`; add `SURFACE_SPEC_PATHS: dict[str, str] = {"doc_review": "doc/lens.md"}` and `spec_relpath(surface: str) -> str` returning `SURFACE_SPEC_PATHS.get(surface, f"{surface}.md")`.
- `clutch/specs/doc/lens.md`: create the generic `doc_review` prompt spec (`llm_surface: doc_review`, `tier: high`, `effort: high`, `version: "1.0"`, sections `Role`, `Task`, `Inputs`, `Output format`, `On-failure`, data blocks `role_prompt`, `schema`, `inputs_manifest`, `retry_findings`, and the JSON first-character instruction). The output format states that `verdict` is required only when the inputs manifest marks the stage final, and is otherwise optional (JSON `null` or omitted).
- `clutch/providers.py`: update `spec_version(surface: str, *, specs_dir: Path | None = None) -> str` and `start_data["engine"]["spec"]` to use `spec_relpath(surface)` so `doc_review` resolves `doc/lens.md` and unit tests can pass `specs_dir=tmp_path`.
- `clutch/observe.py`: add `"doc_review": "Doc review"` to `STEP_NAMES`.
- `clutch/help.py`: add a separate `_add("step", {"doc_review": "Runs a document review lens stage."}, "15. Documents")` call (matching the separate `_add("step", ...)` pattern used for `resolve` and `meta`), resolving to `docs/how-clutch-works.md#15-documents`.
- `vscode-clutchwork/extension.js`: add `doc_review_start`, `doc_review_ok`, `doc_review_failed` to `icons` using codicon `book`.
- `clutch/ui/app.js`: add `doc_review` to the step-kind `shapes` map alongside `review_visual` so `stepIcons` maps `doc_review_start`, `doc_review_ok`, and `doc_review_failed`.
- `clutch/artifacts.py`: add optional `scope: Literal["systemic", "page"] | None = None`, `root_path: NonBlank | None = None`, and `affected_count: Annotated[int, Field(ge=1)] | None = None` to `Finding` with model validation (`root_path` requires `scope in ("systemic", "page")`; `affected_count` requires `scope == "systemic"`), and serialize `Finding` so `scope`, `root_path`, and `affected_count` are omitted from dumped/JSON output when `None` (keeping existing `review.md` JSON output and `tests/unit/test_review_panel_use.py::test_single` byte-identical) while emitting them when non-`None`.
- `clutch/panel.py`:
  - Change `PanelMember.verdict` to `NonBlank | None = None`. A verdictless member is recorded as `verdict=None`; no sentinel string is invented.
  - In `_facts`, `verdict_counts` counts only members with `verdict is not None`; an all-verdictless panel records `verdict_counts == {}`.
  - Add `affected_paths: list[str] = Field(default_factory=list)` to `MergedFinding`.
  - Extend `findings_union` with optional `verdict_order: Sequence[str] | None = None` (when supplied, safest-first verdict selection picks the reply verdict with the smallest index in `verdict_order`, raising `ValueError` if a non-`None` reply verdict is absent from `verdict_order`; when `None`, preserves existing `{"approve": 0, "snag": 1, "rma": 2}` max order).
  - Verdict selection in `findings_union` ignores replies whose `verdict is None`. When no reply carries a verdict, the combined reply is built with `verdict=None` (the reply type must accept `None`, as `PanelistReply` does; `ReviewVerdict` callers always carry a verdict and are unaffected), and the `rma_code` filter is skipped.
  - Extend `findings_union` so findings with non-null `root_path` group by `(finding.code, finding.root_path)` into a rolled-up finding with `scope="systemic"`, `path=finding.root_path`, `root_path=finding.root_path`, `line=None` when multiple distinct paths or lines collapse, `affected_count=max(len(affected_paths), max_reported_affected_count)`, per-page evidence preserved in `MergedFinding.affected_paths` and `finding.message` (prefixing `f"{finding.path}: "` when `finding.path` differs from `finding.root_path`), and all reporting member indexes in `MergedFinding.members`. Findings with `root_path is None` keep exact existing `(code, path)` + `line` grouping.
- `clutch/docs_agent/review.py`:
  - `DocReviewError(ValueError)` with actionable paved-road messages.
  - `parse_lens_sections(facet: FacetSpec) -> tuple[dict[str, str], dict[str, str]]`: extracts `## Role: <role>` (required for every stage role in `facet.stages`) and optional `## Schema: <role>` sections from `facet.body`, refusing missing role sections with a paved road.
  - Parameter resolution for `facet.params`: maps `document` param values to the staged document filename, requires caller-supplied values for `required` params (refusing missing params with `DocReviewError`), and substitutes `<PARAM>` placeholders in role prompts.
  - Reply models (`FrozenModel`): `DocFinding`, `PanelistReply` (with `verdict: NonBlank | None = None`), `SynthesisCluster`, `DroppedFinding`, `SynthesisReply` (with `verdict: NonBlank | None = None`), `StageTrace`, `DocReviewReport`.
  - Pure reply gates returning `list[Finding]`:
    - `check_locations(findings_or_clusters, document_text: str) -> list[Finding]`: every finding/cluster `location` must cite a Markdown heading (by text or slug, case-insensitive) or valid line/range (`1..line_count`) present in `document_text`; otherwise fails with code `"doc_location"`.
    - `check_verdict(verdict: str | None, allowed: Sequence[str], *, required: bool) -> list[Finding]`: refuses a `None` verdict when `required=True`, and any non-`None` verdict not in `allowed`, with code `"doc_verdict"`; a `None` verdict passes when `required=False`.
    - `check_accounting(reply: SynthesisReply, expected_ids: Sequence[str]) -> list[Finding]`: verifies every expected panel finding ID appears **exactly once** across `clusters[*].finding_ids`, `findability[*].finding_ids`, `low_confidence[*].finding_ids`, and `dropped[*].finding_id`, failing with code `"doc_accounting"` on any missing, duplicated, or unknown ID.
  - Verdict rule: only the final stage in `facet.stages` (the synthesis stage of a panel-then-synthesis lens, or the single panel stage of a direct `findings_union` lens) requires a verdict. Its `LlmStage.review` calls `check_verdict(reply.verdict, facet.verdicts, required=True)`. Every earlier (intermediate) stage calls `check_verdict(reply.verdict, facet.verdicts, required=False)`, so a verdictless intermediate member (such as a buildability dry-run panelist) passes, and a verdict it does give must be in `facet.verdicts`. The report's verdict is always the final stage's verdict.
  - `run_doc_review(...)`: async runner taking `driver: Driver`, `lens: str`, `document_name: str`, `document_text: str`, plus optional `params`, `render_artifacts: Sequence[IsolatedInput] = ()`, `panel_count: int | None = None` (refusing `< 2` with `DocReviewError`), `extra_facets`, `specs_dir: Path | None = None`, `doc_specs_dir: Path | None = None`, `tier: AgentTier = "high"`, `effort: AgentEffort = "high"`, `stuck_budget: float = 600.0`, `subject: str | None = None`.
    - Resolves trigger `"review"` and `review/<lens>` via `resolve_selection`.
    - Runs each stage in `facet.stages` via `driver.run_panel` (when effective count > 1) or `driver.run` (when count == 1) with `LlmStage(surface="doc_review", ..., isolated=stage["isolated"], review=...)`, staging only the `IsolatedInput` entries declared by `stage["sees"]`:
      - `"document"` stages `IsolatedInput(document_name, document_text.encode("utf-8"), kind="input")` followed by any caller-supplied `render_artifacts` (`IsolatedInput` entries with `kind="render_artifact"` and matching `sha256`).
      - `"stage.<k>"` stages one `IsolatedInput(f"stage-{k}/member-{idx}.json", ..., kind="input")` per non-dropped member of stage `k` (UTF-8 JSON containing `summary`, `verdict` (JSON `null` when the member gave none), and `findings` with each finding's `id` namespaced as `f"m{idx}:{finding.id}"`), plus when stage `k` ran as a multi-member panel (`count > 1`), `IsolatedInput(f"stage-{k}/panel-union.json", ..., kind="input")` containing the serialized `PanelFacts` from `findings_union`.
      - Only these declared `"document"` (+ `render_artifacts`) and current-run `"stage.<k>"` entries are staged; no conduct files and no prior-run review reports (such as a doc set's `reviews/` files) are ever placed in `isolated_inputs`.
    - Combines multi-member panel stages with `clutch/panel.py::findings_union` (mapping `DocFinding` to `Finding` and preserving `scope`/`root_path`/`affected_count`, building `PanelMember(provider=..., model=..., verdict=reply.verdict)` with `verdict=None` for a verdictless member, and passing `verdict_order=facet.verdicts`) to record `PanelFacts` (including provider/model identity, `agreement_kind`, `verdict_counts`, dropped members, and systemic rollup).
    - Supports both panel-then-synthesis lenses (final stage sees a prior stage and emits `SynthesisReply` gated by `check_locations`, `check_verdict(required=True)`, and `check_accounting`, with clusters ranked blocking-first then descending agreement count) and direct `findings_union` panel lenses (no synthesis stage; combines panelist replies directly with safest-first `verdict_order=facet.verdicts`, each member gated by `check_verdict(required=True)`).
    - Raises `DocReviewError` with a paved road if a stage fails (`outcome != "ok"`) or all panel members are dropped.
  - `render_report_markdown(report: DocReviewReport) -> str`: pure deterministic Markdown renderer including lens, document, verdict, summary, panel member provider/model table (with each member's verdict, rendered as `-` when `None`) and `agreement_kind`, ranked clusters (with agreement, location, systemic `root_path`/`affected_count` when present), findability list, low-confidence tail, dropped findings with reasons, and disagreements.
- `docs/how-clutch-works.md`: update `## 15. Documents` to document `doc_review`, `clutch/specs/doc/lens.md`, `clutch/docs_agent/review.py` on `clutch/panel.py`, the location/verdict/accounting gates (verdict required only from the final stage; verdictless intermediate members recorded as `verdict=None` and skipped in `verdict_counts`), and systemic root-cause finding rollup in `findings_union`.
- `tests/integration/test_closed_sets.py`: add `"doc_review"` to the expected `specs.ENGINE_LLM_SURFACES` set. The other existing tests run in `## Verification` (`tests/unit/test_step_names_cover_surfaces.py`, `tests/unit/test_help.py`, `tests/unit/test_specs.py`, `tests/unit/test_panel_combiners.py`, `tests/unit/test_review_panel_use.py`, `tests/integration/test_step_icons.py`, `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_help.py`) are regression-run only (not edited or fenced) and pass unchanged because they derive their expected sets dynamically from `ENGINE_LLM_SURFACES`, `STEP_NAMES`, `STEP_KINDS`, and `TOPICS` or test backward-compatible behavior.
- `tests/unit/test_doc_review_runner.py` and `tests/integration/test_doc_review_runner.py`: new unit and integration test modules.
- Retry note: attempt 1 already passed all its own verification tests and ruff; the retry branch keeps the existing implementation and fixes only `Finding` JSON serialization (`clutch/artifacts.py`) and the `doc_review` step-kind icon mapping (`clutch/ui/app.js`), plus any unit test assertion covering `Finding` JSON omission/emission.

### Scope out
- Built-in review lens facet files (`scope`, `viability`, `buildability`, `compression`, `rules`, `web-page`, `web-set`) — owned by `doc-lenses-from-owner-prompts` (row 79) and `doc-lens-automatable` (row 80).
- `clutch doc review` CLI subcommand or `clutch_doc_*` MCP tools — deferred to `doc-lenses-from-owner-prompts` / `mcp-doc-tools` (row 245); do not edit `clutch/__main__.py` or `clutch/mcp.py`.
- `documents:` config block in `clutch/config.py` — owned by `doc-render` (row 83).
- `docset.yaml` manifest parsing or Stage 0 render artifact producers — owned by `docset-manifest` (row 76).

## Scope fence
- clutch/artifacts.py
- clutch/panel.py
- clutch/specs/__init__.py
- clutch/specs/doc/lens.md
- clutch/providers.py
- clutch/observe.py
- clutch/help.py
- vscode-clutchwork/extension.js
- clutch/ui/app.js
- clutch/docs_agent/review.py
- docs/how-clutch-works.md
- tests/integration/test_closed_sets.py
- tests/unit/test_doc_review_runner.py
- tests/integration/test_doc_review_runner.py

## Acceptance criteria
1. `clutch/specs/doc/lens.md` exists, declares `llm_surface: doc_review`, `tier: high`, `effort: high`, `version: "1.0"`, and passes `lint_spec` and `load_spec` with `ENGINE_LLM_SURFACES` including `"doc_review"`; `spec_relpath("doc_review") == "doc/lens.md"` and `spec_version("doc_review") == "1.0"` (not raising `FileNotFoundError` for `doc_review.md`), checked by `./dev.py test tests/unit/test_doc_review_runner.py tests/integration/test_doc_review_runner.py tests/integration/test_closed_sets.py`.
2. `"doc_review"` is present in `clutch/observe.py::STEP_NAMES`, `clutch/help.py` step topics (resolving cleanly against `docs/how-clutch-works.md#15-documents`), `vscode-clutchwork/extension.js` `icons` with a distinct icon, and `clutch/ui/app.js` `shapes` (mapping `doc_review_start`, `doc_review_ok`, and `doc_review_failed` in `stepIcons`), checked by `./dev.py test tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/integration/test_step_icons.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_help.py`.
3. `clutch/artifacts.py::Finding` accepts optional `scope` (`"systemic" | "page"`), `root_path`, and `affected_count` (>= 1), and its JSON serialization omits `scope`, `root_path`, and `affected_count` when they are `None` (keeping existing `review.md` JSON output and `tests/unit/test_review_panel_use.py::test_single` byte-identical) while emitting them when non-`None`; unit tests in `tests/unit/test_doc_review_runner.py` verify (a) valid `scope="systemic"` with `root_path` and `affected_count >= 1` emits those fields in `model_dump(mode="json")`, (b) valid `scope="page"` with optional `root_path`, (c) rejection of `root_path` when `scope is None`, (d) rejection of `affected_count` when `scope != "systemic"` (`scope="page"` and `scope=None`), (e) rejection of `affected_count < 1`, and (f) unchanged `Finding(...)` construction and JSON output (omitting `scope`, `root_path`, `affected_count`) when all three fields are omitted, checked by `./dev.py test tests/unit/test_doc_review_runner.py tests/unit/test_review_panel_use.py`.
4. `clutch/panel.py::findings_union` collapses repeated page findings sharing `(code, root_path)` into a single `scope="systemic"` finding; unit tests in `tests/unit/test_doc_review_runner.py` (alongside unchanged `tests/unit/test_panel_combiners.py`) verify (a) 2+ page findings sharing `(code, root_path)` across different `path`/`line` values collapse into one `scope="systemic"` finding with `path == root_path`, `root_path == root_path`, `line is None`, `affected_count == len(distinct_paths)`, `MergedFinding.affected_paths` preserving the distinct per-page paths, per-page messages preserved, and `MergedFinding.members` containing all reporting member indexes (not emitting duplicate per-page findings or dropping member attribution), (b) non-`root_path` findings preserve existing `(code, path)` + `line` grouping unchanged, (c) `verdict_order` selects safest-first over custom verdicts, and (d) `verdict_order` raises `ValueError` when any non-`None` reply verdict is absent from `verdict_order`, checked by `./dev.py test tests/unit/test_doc_review_runner.py tests/unit/test_panel_combiners.py`.
5. `clutch/docs_agent/review.py` pure gates reject findings with nonexistent headings or out-of-range lines (`doc_location`), reject verdicts outside `facet.verdicts` and a `None` verdict when `required=True` while accepting a `None` verdict when `required=False` (`doc_verdict`), and reject synthesis replies that omit, duplicate, or invent any panel finding ID (`doc_accounting`) while accepting replies where every panel finding ID appears exactly once across `clusters`, `findability`, `low_confidence`, and `dropped`, checked by `./dev.py test tests/unit/test_doc_review_runner.py`.
6. `run_doc_review` executes both (a) a multi-panelist -> synthesis lens and (b) a direct `findings_union` panel lens using `Driver.run_panel`/`Driver.run` with `isolated=True`; tests in `tests/unit/test_doc_review_runner.py` and `tests/integration/test_doc_review_runner.py` verify (a) the exact `isolated_inputs` `rel_path` list for each stage (panelist stage receives only `[document_name, *render_artifact_paths]`; synthesis stage receives only `[document_name, *render_artifact_paths, "stage-0/member-0.json", ..., "stage-0/panel-union.json"]`, never conduct files or prior-run review reports), (b) a `Driver` re-prompt fires when synthesis fails `check_accounting` and succeeds on the repaired reply, (c) `PanelFacts` records provider/model identity and `agreement_kind`, (d) `panel_count < 2` and missing `required` params each raise `DocReviewError`, (e) synthesis clusters are ranked blocking-first then descending agreement, and (f) `render_report_markdown` renders the verdict, member table, `agreement_kind`, clusters, findability, low-confidence tail, dropped findings, and disagreements, checked by `./dev.py test tests/unit/test_doc_review_runner.py tests/integration/test_doc_review_runner.py`.
7. `tests/unit/test_doc_review_runner.py` reads and writes disk only under `tmp_path` (no repo-file reads, subprocesses, or network calls) and satisfies `[coverage.files]` / default coverage floors for every edited module, and `docs/how-clutch-works.md` `## 15. Documents` documents `doc_review`, `specs/doc/lens.md`, the stage runner and gates, and systemic rollup in `findings_union`, checked by `./dev.py test tests/unit/test_doc_review_runner.py tests/integration/test_doc_review_runner.py`.
8. A verdictless multi-member panel followed by synthesis runs end to end; a unit test in `tests/unit/test_doc_review_runner.py` verifies (a) every panelist reply with `verdict=None` passes its intermediate-stage gate, (b) the stage's `PanelFacts.members[*].verdict` are all `None` and `PanelFacts.verdict_counts == {}`, (c) the combined `findings_union` reply has `verdict=None`, (d) each staged `stage-0/member-<idx>.json` carries `"verdict": null`, (e) a synthesis reply with a missing verdict or one outside `facet.verdicts` triggers a `doc_verdict` re-prompt and the repaired in-vocabulary verdict becomes the report verdict, and (f) an existing `PanelMember(provider=..., model=..., verdict="approve")` still counts in `verdict_counts`, checked by `./dev.py test tests/unit/test_doc_review_runner.py tests/unit/test_panel_combiners.py`.

## Verification
```
./dev.py test tests/unit/test_doc_review_runner.py tests/unit/test_panel_combiners.py tests/unit/test_review_panel_use.py tests/unit/test_specs.py tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/integration/test_doc_review_runner.py tests/integration/test_closed_sets.py tests/integration/test_step_icons.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_help.py
```

## Definition of rejected
- Any existing `Finding`, `ReviewVerdict`, `PanelMember`, `findings_union`, or `spec_version` caller outside the fence breaks or changes behavior for non-systemic findings or verdict-carrying members.
- A verdictless panel member is recorded with an invented sentinel string or a lens verdict instead of `verdict=None`, or an intermediate stage is forced to emit a verdict.
- `run_doc_review` runs any isolated stage without `isolated=True`, leaks conduct files or prior-run review reports (anything outside the current run's declared `"document"`, `render_artifacts`, and `"stage.<k>"` outputs) into `isolated_inputs`, or bypasses `Driver.run_panel` / `clutch/panel.py` with a duplicate fan-out or combiner.
- Synthesis can pass with a missing, duplicated, or invented panel finding ID, or with a missing or out-of-vocabulary final verdict.
- Any new unit test under `tests/unit/` reads a tracked repository file instead of `tmp_path`/fakes, or any new test is added to one of the 7 hot test files.

## Time budget
- expected: 18m
- stuck: 36m