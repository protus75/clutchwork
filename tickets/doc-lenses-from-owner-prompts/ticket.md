---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- doc-review-runner

## Context
- docs/document-agent/plan.md#4. Review lenses
- docs/CLUTCH_FEEDBACK.md#2. Lens Architecture: Single-Page vs. Set Review
- docs/document-agent/review/CutReview.md
- docs/document-agent/review/KillReview.md
- docs/document-agent/review/BuildItReview.md
- docs/document-agent/review/CompressionReview.md
- docs/document-agent/review/RuleReview.md
- clutch/docs_agent/facets.py
- clutch/docs_agent/review.py
- docs/how-clutch-works.md#15. Documents
- tests/integration/test_doc_facet_registry.py

## Goal / Why
Deliver release `0.9.0` roadmap row 79 (`doc-lenses-from-owner-prompts`): ship the seven built-in document review lens facets (`scope`, `viability`, `buildability`, `compression`, `rules`, `web-page`, and `web-set`) under `clutch/specs/doc/facets/review/` with their aliases (`cut`, `kill`, `build-it`, `ai-rules`), register them in `clutch/docs_agent/facets.py`, and add the engine-side mechanical checks and stage support in `clutch/docs_agent/review.py` that those lenses require (byte-identity verification of verbatim-protected regions and compressor-to-fidelity handoff for `compression`, mechanical budget/annotation pre-check for `rules`, and multi-specialist stage disambiguation with `findings_union` rollup for `web-set`).

Without these built-in lenses and their engine-side mechanical checks, `review` in `clutch/docs_agent/facets.py` ships with zero lenses, `run_doc_review` cannot execute the owner's five review prompts or the two web review workflows from `docs/CLUTCH_FEEDBACK.md`, and downstream `doc-derive-fidelity` (row 81) has no `compression` fidelity lens or protected-region checker to build on.

## Boundary contract
### Document facet registry (`review` dimension and aliases)
- disposition: extend
- owner: clutch/docs_agent/facets.py
- consumers: clutch/docs_agent/review.py, clutch/docs_agent/docset.py, clutch/__main__.py (`clutch doc facets`)
- observable change: populate `FACET_TAGS["review"]` with the seven canonical lens tags `("buildability", "compression", "rules", "scope", "viability", "web-page", "web-set")`; add `FACET_ALIASES = {"review/cut": "review/scope", "review/kill": "review/viability", "review/build-it": "review/buildability", "review/ai-rules": "review/rules"}`; update `load_facet` to resolve `FACETS | FACET_ALIASES | (extra_facets or {})` while keeping `FACETS` canonical-only (`dim/tag -> facets/dim/tag.md`); ship the seven tag-named facet files under `clutch/specs/doc/facets/review/<tag>.md` (with no `clutch:meta` headers).
- compatibility: `FACETS` continues to map only canonical `dim/tag` keys to `facets/<dim>/<tag>.md`; `list_facets` continues to list canonical tags without duplicate alias rows; `extra_facets` overrides and custom aliases continue to work unchanged.
- acceptance: `load_facet` and `resolve_selection("review", {"review": ...})` load all seven canonical lenses and all four aliases (`cut` -> `scope`, `kill` -> `viability`, `build-it` -> `buildability`, `ai-rules` -> `rules`), refuse unknown lens tags with `FacetError`, and `clutch doc facets --json` reports `len(facets["review"]) == 7`.
- tests: unit tests in `tests/unit/test_doc_lenses.py`, integration tests in `tests/integration/test_doc_lenses.py`, and updated count assertion in `tests/integration/test_doc_facet_registry.py`.
- post-merge source of truth: clutch/docs_agent/facets.py, clutch/specs/doc/facets/review/

### Document review runner (compression, rules pre-check, and multi-specialist synthesis)
- disposition: extend
- owner: clutch/docs_agent/review.py
- consumers: doc-lenses-from-owner-prompts, doc-derive-fidelity (row 81), mcp-doc-tools (row 245)
- observable change: add `CompressorReply`, `check_protected_regions(original_text: str, draft_text: str) -> list[Finding]`, and `check_rule_budget(document_name: str, document_text: str, *, peers: Mapping[str, str] | None = None) -> dict`; extend `DocReviewReport` with optional `draft_text: str | None = None` and `mechanical_findings: list[Finding] = []`; extend `run_doc_review` to handle `optional` and `generated` facet params (`PEER_PATHS` defaulting to `"none"`, `SPEC_PATH` set to `"draft-spec.md"`), run `check_rule_budget` and stage `mechanical-precheck.json` for `rules`, run `compressor` (`CompressorReply`) -> `check_protected_regions` -> `fidelity` (`PanelistReply`) for `compression` (staging `draft-spec.md`, `stage-0/compressor-ledger.json`, and `stage-0/protected-regions-diff.json`), and disambiguate finding IDs as `s{k}:m{idx}:{fid}` plus stage a combined `panel-union.json` via `clutch/panel.py::findings_union` whenever a synthesis stage sees more than one prior `stage.<k>` source (as in `web-set`).
- compatibility: single-prior-stage panel-then-synthesis lenses keep exact `m{idx}:{fid}` IDs and `stage-0/member-*.json` + `stage-0/panel-union.json` paths; direct-panel lenses and all existing `DocReviewReport` fields remain unchanged (`draft_text=None`, `mechanical_findings=[]` by default).
- acceptance: `check_protected_regions` detects altered, missing, or dropped duplicate fenced code blocks and extraction-marker blocks; `check_rule_budget` measures lines, UTF-8 bytes, `clutch:meta` fields, and extraction markers; `run_doc_review` runs `compression`, `rules`, `web-page`, and 4-specialist `web-set` lenses in isolation while existing `tests/unit/test_doc_review_runner.py` and `tests/integration/test_doc_review_runner.py` pass unchanged.
- tests: unit tests in `tests/unit/test_doc_lenses.py`, integration tests in `tests/integration/test_doc_lenses.py`, and regression run of `tests/unit/test_doc_review_runner.py` and `tests/integration/test_doc_review_runner.py`.
- post-merge source of truth: clutch/docs_agent/review.py

## Scope in / Scope out
### Scope in
- `clutch/docs_agent/facets.py`:
  - Update `FACET_TAGS["review"]` to `("buildability", "compression", "rules", "scope", "viability", "web-page", "web-set")`.
  - Add `FACET_ALIASES = {"review/cut": "review/scope", "review/kill": "review/viability", "review/build-it": "review/buildability", "review/ai-rules": "review/rules"}`.
  - Update `load_facet` to look up keys in `FACETS | FACET_ALIASES | (extra_facets or {})` so built-in aliases resolve to their canonical `FacetSpec` while `FACETS` keeps only canonical `dim/tag -> facets/<dim>/<tag>.md` entries.
- Create the seven shipped lens facet files under `clutch/specs/doc/facets/review/` (each with `version: "1.0"`, `applies_to: [review]`, valid `source` pointing to its owning review prompt or feedback doc from Context, `params`, `stages`, `verdicts`, `## Role: <role>`, and `## Schema: <role>` sections, and NO `clutch:meta` headers):
  - `clutch/specs/doc/facets/review/scope.md`: `facet: review/scope`, `aliases: [cut]`, `params: {PLAN_PATH: document}`, `stages: [{role: cut, count: 3, isolated: true, sees: [document]}, {role: synthesis, count: 1, isolated: true, sees: [document, stage.0]}]`, `verdicts: [GOLD-PLATED, TRIMMABLE, LEAN, NO-METRIC]`; `## Role: cut` and `## Role: synthesis` carry the verbatim prompt text from `CutReview` (in Context); `## Schema: cut` and `## Schema: synthesis` map traceability/ranking classes, steelman, loss, disposition, NO-METRIC, minimal plan, findability, low-confidence tail, dropped opinions, and disagreements into `PanelistReply` / `SynthesisReply`.
  - `clutch/specs/doc/facets/review/viability.md`: `facet: review/viability`, `aliases: [kill]`, `params: {PLAN_PATH: document}`, `stages: [{role: kill, count: 3, isolated: true, sees: [document]}, {role: synthesis, count: 1, isolated: true, sees: [document, stage.0]}]`, `verdicts: [NOT VIABLE AS WRITTEN, VIABLE-WITH-CHANGES, VIABLE]`; `## Role: kill` and `## Role: synthesis` carry the verbatim prompt text from `KillReview` (in Context); `## Schema: kill` and `## Schema: synthesis` map soundness/gap/assumption/weakest-link findings, concrete failure scenarios, fact/opinion labels, and NOT VIABLE blocking clusters into `PanelistReply` / `SynthesisReply`.
  - `clutch/specs/doc/facets/review/buildability.md`: `facet: review/buildability`, `aliases: [build-it]`, `params: {PLAN_PATH: document, PHASE_SCOPE: required}`, `stages: [{role: dry_run, count: 3, isolated: true, sees: [document]}, {role: synthesis, count: 1, isolated: true, sees: [document, stage.0]}]`, `verdicts: [NOT SELF-CONTAINED, GAPS-FIXABLE, SELF-CONTAINED]`; `## Role: dry_run` and `## Role: synthesis` carry the verbatim prompt text from `BuildItReview` (in Context); `## Schema: dry_run` and `## Schema: synthesis` map invented-decisions classes (`missing`, `ambiguous`, `contradictory`, `deliberate-freedom`) and `BLOCKED` entries into `PanelistReply` / `SynthesisReply`.
  - `clutch/specs/doc/facets/review/compression.md`: `facet: review/compression`, `aliases: []`, `params: {PLAN_PATH: document, SPEC_PATH: generated}`, `stages: [{role: compressor, count: 1, isolated: true, sees: [document]}, {role: fidelity, count: 1, isolated: true, sees: [document, stage.0]}]`, `verdicts: [LOSSY, LOSSY-MINOR, LOSSLESS]`; `## Role: compressor` and `## Role: fidelity` carry the verbatim prompt text from `CompressionReview` (in Context); `## Schema: compressor` and `## Schema: fidelity` map `draft_text`, ledgers, duplicate maps, obligation suggestions, metrics (`CompressorReply`), and the six fidelity classes (`DROPPED`, `ALTERED`, `INVENTED`, `RESOLVED AMBIGUITY`, `VERBATIM VIOLATION`, `BROKEN REFERENCE` in `PanelistReply`).
  - `clutch/specs/doc/facets/review/rules.md`: `facet: review/rules`, `aliases: [ai-rules]`, `params: {RULE_PATH: document, PEER_PATHS: optional}`, `stages: [{role: rule_review, count: 3, isolated: true, sees: [document]}, {role: synthesis, count: 1, isolated: true, sees: [document, stage.0]}]`, `verdicts: [BLOATED-OR-DRIFTED, TRIMMABLE, LEAN]`; `## Role: rule_review` and `## Role: synthesis` carry the verbatim prompt text from `RuleReview` (in Context); `## Schema: rule_review` and `## Schema: synthesis` map the seven rule checks, `0.0`--`1.0` force ratings, `UPSTREAM-TEMPLATE` tags, and dispositions into `PanelistReply` / `SynthesisReply`.
  - `clutch/specs/doc/facets/review/web-page.md`: `facet: review/web-page`, `aliases: []`, `params: {PAGE_PATH: document}`, `stages: [{role: page_review, count: 1, isolated: true, sees: [document]}]`, `verdicts: [REVISE, APPROVE WITH MINOR POLISH, APPROVE]`; `## Role: page_review` and `## Schema: page_review` define the single-page 10-criterion review from the feedback doc (in Context) §2.A and §3 using attached render artifacts and `scope: "systemic" | "page"` / `root_path` / `affected_count` finding metadata.
  - `clutch/specs/doc/facets/review/web-set.md`: `facet: review/web-set`, `aliases: []`, `params: {SET_PATH: document}`, `stages: [{role: web_ia_consistency, count: 1, isolated: true, sees: [document]}, {role: web_editorial_graphics, count: 1, isolated: true, sees: [document]}, {role: web_responsive_ux, count: 1, isolated: true, sees: [document]}, {role: web_seo_protection, count: 1, isolated: true, sees: [document]}, {role: synthesis, count: 1, isolated: true, sees: [document, stage.0, stage.1, stage.2, stage.3]}]`, `verdicts: [REVISE, APPROVE WITH MINOR POLISH, APPROVE]`; each specialist role and `synthesis` carries its `## Role:` and `## Schema:` sections matching the feedback doc (in Context) §2.B and §4.3.
- `clutch/docs_agent/review.py`:
  - Add `CompressorReply(FrozenModel)` with `summary: NonBlank`, `verdict: NonBlank | None = None`, `draft_text: NonBlank`, `judgment_ledger: list[dict] = []`, `flagged_ambiguities: list[str] = []`, `duplicate_map: list[dict] = []`, `divergent_duplicates: list[dict] = []`, `obligation_suggestions: list[dict] = []`, `metrics: dict = {}`, and `findings: list[DocFinding] = []`.
  - Add pure `check_protected_regions(original_text: str, draft_text: str) -> list[Finding]`: extracts all fenced code blocks (`` ``` `` / `~~~`, matching fence character and length, including fence lines) and extraction-marker blocks (paired `BEGIN_<TAG>` / `END_<TAG>` lines or paired `<!-- <prefix> begin -->` / `<!-- <prefix> end -->` lines, including marker lines) from `original_text` and `draft_text`, verifies byte-for-byte preservation respecting multiplicity, and returns a `Finding(code="verbatim_violation", ...)` for each missing or altered protected block citing its original line range.
  - Add pure `check_rule_budget(document_name: str, document_text: str, *, peers: Mapping[str, str] | None = None) -> dict`: computes line count, UTF-8 byte size, `over_line_budget` (`>= 200`), `over_byte_budget` (`>= 8192`), parsed `clutch:meta` fields (`kind`, `purpose`, `relates`, `owner`) when present, and extraction-marker line ranges for the primary rule file and any supplied peers.
  - Extend `DocReviewReport` with optional `draft_text: str | None = None` and `mechanical_findings: list[Finding] = []`.
  - Extend `run_doc_review`:
    - Handle `params` values `"optional"` (default to `"none"` when omitted) and `"generated"` (substitute `"draft-spec.md"`).
    - When `facet.tag == "rules"`, run `check_rule_budget(document_name, document_text)` and include `IsolatedInput("mechanical-precheck.json", ...)` in `document` inputs so every isolated stage receives those facts.
    - For a `compressor` stage (`role == "compressor"` and `count == 1`), run with `emits=CompressorReply`, stage `IsolatedInput("draft-spec.md", reply.draft_text.encode("utf-8"))`, `IsolatedInput("stage-0/compressor-ledger.json", ...)` (structured ledgers/maps/metrics only), and `IsolatedInput("stage-0/protected-regions-diff.json", ...)` (results of `check_protected_regions(document_text, reply.draft_text)`), and expose `draft_text` and `mechanical_findings` on the returned `DocReviewReport`.
    - For a `fidelity` stage (`role == "fidelity"` and `count == 1` following `compressor`), run with `emits=PanelistReply` (requiring `verdict` in `facet.verdicts` and validating locations against `document_text`, without panel synthesis `check_accounting`).
    - When a final synthesis stage declares more than one prior `stage.<k>` in `sees` (e.g., `web-set`), disambiguate each stage's finding IDs as `s{k}:m{idx}:{fid}` (keeping `m{idx}:{fid}` unchanged for single-prior-stage lenses) and stage `IsolatedInput("panel-union.json", ...)` produced by `clutch/panel.py::findings_union` across all specialist replies with `verdict_order=facet.verdicts`.
- `docs/how-clutch-works.md`: update `## 15. Documents` to replace the statement that `review` ships without lenses with the seven built-in lenses, their aliases, and the engine-side mechanical checks for `compression` and `rules`.
- `tests/integration/test_doc_facet_registry.py`: update `test_complete_listing`'s expected `"review"` count from `0` to `7`.
- `tests/unit/test_doc_lenses.py` and `tests/integration/test_doc_lenses.py`: new unit and integration test modules.

### Scope out
- `review/automatable` lens facet and dry-run ticket-lint stage — owned by `doc-lens-automatable` (row 80).
- `doc_derive` surface and derive-class fidelity gating — owned by `doc-derive-fidelity` (row 81).
- `clutch doc review` CLI subcommand or `clutch_doc_*` MCP tools — owned by `mcp-doc-tools` (row 245); do not edit `clutch/__main__.py` or `clutch/mcp.py`.
- Editing the owner review prompt documents or the web-review feedback doc in Context.

## Scope fence
- clutch/docs_agent/facets.py
- clutch/docs_agent/review.py
- clutch/specs/doc/facets/review/scope.md
- clutch/specs/doc/facets/review/viability.md
- clutch/specs/doc/facets/review/buildability.md
- clutch/specs/doc/facets/review/compression.md
- clutch/specs/doc/facets/review/rules.md
- clutch/specs/doc/facets/review/web-page.md
- clutch/specs/doc/facets/review/web-set.md
- docs/how-clutch-works.md
- tests/integration/test_doc_facet_registry.py
- tests/unit/test_doc_lenses.py
- tests/integration/test_doc_lenses.py

## Acceptance criteria
1. `clutch/docs_agent/facets.py` registers all seven review lens tags (`buildability`, `compression`, `rules`, `scope`, `viability`, `web-page`, `web-set`) in `FACET_TAGS["review"]` and all four aliases (`review/cut` -> `review/scope`, `review/kill` -> `review/viability`, `review/build-it` -> `review/buildability`, `review/ai-rules` -> `review/rules`) in `FACET_ALIASES` without polluting `FACETS`; `load_facet` and `resolve_selection("review", {"review": ...})` return the canonical `FacetSpec` for every tag and alias and raise `FacetError` for an unknown tag, and `clutch doc facets --json` reports `len(facets["review"]) == 7` (not `0` and not counting aliases as extra facets), checked by `./dev.py test tests/unit/test_doc_lenses.py tests/integration/test_doc_facet_registry.py tests/integration/test_doc_lenses.py`.
2. All seven shipped files under `clutch/specs/doc/facets/review/` carry no `clutch:meta` headers, pass `load_facet` and `parse_lens_sections` with nonempty `## Role:` and `## Schema:` sections for every declared stage, and preserve the verbatim role prompts from `docs/document-agent/review/{CutReview,KillReview,BuildItReview,CompressionReview,RuleReview}.md` for the five owner-prompt lenses (not paraphrased or truncated), while `web-page` and `web-set` declare verdicts `["REVISE", "APPROVE WITH MINOR POLISH", "APPROVE"]` and `web-set` declares the four orthogonal specialist roles (`web_ia_consistency`, `web_editorial_graphics`, `web_responsive_ux`, `web_seo_protection`) plus `synthesis`, checked by `./dev.py test tests/integration/test_doc_lenses.py tests/integration/test_doc_facet_registry.py`.
3. `clutch/docs_agent/review.py::check_protected_regions` verifies byte-for-byte preservation of fenced code blocks (`` ``` `` and `~~~`) and extraction-marker blocks (`BEGIN_<TAG>`/`END_<TAG>` and `<!-- ... begin/end -->`) including multiplicity: unit tests in `tests/unit/test_doc_lenses.py` verify (a) byte-identical protected blocks return `[]`, (b) a single-byte edit inside a fenced code block returns a `verbatim_violation` finding citing its original line range, (c) a missing or altered extraction-marker block returns a `verbatim_violation` finding, and (d) collapsing two identical protected blocks into one returns a `verbatim_violation` finding (not passing when multiplicity drops), checked by `./dev.py test tests/unit/test_doc_lenses.py`.
4. `clutch/docs_agent/review.py::check_rule_budget` computes line count, UTF-8 byte size, `over_line_budget` (`>= 200`), `over_byte_budget` (`>= 8192`), `clutch:meta` fields (`kind`, `purpose`, `relates`, `owner`), and extraction-marker spans for `<RULE_PATH>` and optional peers, distinguishing under-budget from over-budget inputs (not returning `False` at exactly 200 lines or 8,192 bytes), checked by `./dev.py test tests/unit/test_doc_lenses.py`.
5. `run_doc_review` executes `compression` end to end in isolation: stage 0 (`compressor`) parses `CompressorReply`, writes `draft-spec.md`, `stage-0/compressor-ledger.json`, and `stage-0/protected-regions-diff.json` (with `check_protected_regions` results) into stage 1's `isolated_inputs`, stage 1 (`fidelity`) validates its verdict against `["LOSSY", "LOSSY-MINOR", "LOSSLESS"]` and finding locations against the original document without failing on panel `check_accounting`, and the returned `DocReviewReport` exposes `draft_text` and `mechanical_findings` (nonempty when a protected region was altered, empty when byte-identical), checked by `./dev.py test tests/unit/test_doc_lenses.py tests/integration/test_doc_lenses.py`.
6. `run_doc_review` executes `rules` (attaching `mechanical-precheck.json` to isolated stages and defaulting omitted `PEER_PATHS` to `"none"`), `scope` via alias `cut`, `buildability` (refusing missing `PHASE_SCOPE` and succeeding when supplied), `web-page` (single isolated composite call with `render_artifacts`), and `web-set` (four isolated specialist stages whose finding IDs are disambiguated as `s{k}:m0:{fid}` plus a `panel-union.json` computed by `clutch/panel.py::findings_union` with safest-first verdict and systemic root-cause rollup fed into `synthesis` under `check_accounting`), while single-prior-stage panel-then-synthesis lenses preserve `m{idx}:{fid}` IDs unchanged, checked by `./dev.py test tests/unit/test_doc_lenses.py tests/integration/test_doc_lenses.py tests/unit/test_doc_review_runner.py tests/integration/test_doc_review_runner.py`.
7. `tests/unit/test_doc_lenses.py` reads and writes disk only under `tmp_path` (no repo-file reads, subprocesses, or network calls), and `docs/how-clutch-works.md` `## 15. Documents` documents the seven shipped review lenses, their aliases, and the engine-side mechanical checks for `compression` and `rules`, checked by `./dev.py test tests/unit/test_doc_lenses.py tests/integration/test_doc_lenses.py`.

## Verification
```
./dev.py test tests/unit/test_doc_lenses.py tests/unit/test_doc_facet_registry.py tests/unit/test_doc_review_runner.py tests/integration/test_doc_lenses.py tests/integration/test_doc_facet_registry.py tests/integration/test_doc_review_runner.py
```

## Definition of rejected
- Any of the five owner-prompt lenses (`scope`, `viability`, `buildability`, `compression`, `rules`) paraphrases, truncates, or omits sections of the verbatim role prompts from `docs/document-agent/review/*.md`.
- Any shipped facet file under `clutch/specs/doc/facets/review/` contains a `clutch:meta` header or fails `load_facet` / `parse_lens_sections`.
- `FACET_ALIASES` pollutes `FACETS` or causes `clutch doc facets` to double-count aliases as distinct canonical lenses.
- `check_protected_regions` misses a byte change inside a fenced code block, an extraction-marker block, or a dropped duplicate block, or `run_doc_review` fails to pass the mechanical diff to `fidelity`.
- Multi-specialist `web-set` synthesis collides on duplicate `m0:*` finding IDs across stages, drops systemic rollup from `findings_union`, or breaks `m{idx}:{fid}` IDs for existing single-prior-stage lenses.
- Any new unit test under `tests/unit/` reads a tracked repository file instead of `tmp_path`/fakes, or any new test is added to one of the 7 hot test files.

## Time budget
- expected: 18m
- stuck: 36m
