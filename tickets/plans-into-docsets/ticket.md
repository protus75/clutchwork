---
state: confirmed
source: human
priority: P3
kind: chore
---

## Depends on
- doc-facet-registry
- docset-manifest

## Context
- clutch/docs_agent/docset.py::DocsetManifest
- clutch/docs_agent/docset.py::hash_markdown_sections
- clutch/docs_agent/docset.py::write_docset
- clutch/docs_agent/docset.py::docset_status
- clutch/docs_agent/docset.py::discover_docsets
- clutch/docs_agent/facets.py::resolve_selection
- clutch/roadmap.py::plan_path
- docs/roadmap.md#6. Owner decisions (decided 2026-11-13)
- docs/document-agent/plan.md#2. Doc sets: one canonical document and its derived versions
- tests/integration/test_doc_facet_registry.py

## Goal / Why
Deliver the docset-migration slice of release `0.9.0` roadmap row 86 (`plans-into-docsets`, `docs/roadmap.md` decision 14): convert the six plans written on 2026-11-13 (`docs/document-agent/plan.md`, `docs/parallel-tickets-plan.md`, `docs/training-data-plan.md`, `docs/evidence-trail-plan.md`, `docs/upstream-issue-plan.md`, and `docs/gemini-graphics-refactor-plan.md`) into `clutch.docset/1.0` document sets (`docs/<name>/plan.md` + `docs/<name>/docset.yaml`) so `clutch doc status` discovers and validates them in this repository.

Running the `scope` and `buildability` review lenses on each migrated docset cannot execute yet because those lens facets and `clutch doc review` are delivered by row 79 (`doc-lenses-from-owner-prompts`, blocked on row 78 `doc-review-runner`), which has not landed on `main`. This ticket therefore adds follow-up roadmap row 254 (`plans-docsets-lens-reviews`) depending on `plans-into-docsets` and `doc-lenses-from-owner-prompts` to complete the lens-review half once row 79 merges.

## Boundary contract

### Document set manifest contract
- disposition: reuse
- owner: clutch/docs_agent/docset.py
- consumers: `clutch doc status` (`clutch/__main__.py`), `clutch.docs_agent.docset`
- observable change: none to the `clutch.docset/1.0` schema or CLI; adds six checked-in `docs/<name>/docset.yaml` manifests conforming to the existing strict writer and section-hashing contract
- compatibility: existing callers and docsets remain unchanged; `clutch doc status` now discovers and reports the six migrated plan docsets
- acceptance: every migrated `docset.yaml` parses via `load_docset` with `schema == "clutch.docset/1.0"`, valid registered `create` facets, and non-empty `canonical.sections`, and `clutch doc status --json` exits 0
- tests: `tests/integration/test_plans_into_docsets.py`
- post-merge source of truth: clutch/docs_agent/docset.py

### Roadmap plan path resolution
- disposition: reuse
- owner: clutch/roadmap.py
- consumers: `clutch.roadmap.choose`, `clutch.roadmap.plan_path`
- observable change: none to `plan_path` behavior; moving five flat `docs/<name>-plan.md` files to `docs/<name>/plan.md` uses the already-supported nested `docs/<name>/plan.md` form
- compatibility: `plan_path` continues to resolve existing flat `docs/*-plan.md` plans and resolves the migrated nested `docs/<name>/plan.md` plans identically
- acceptance: `docs/roadmap.md` parses cleanly and `plan_path` uniquely resolves `parallel plan`, `evidence plan`, `upstream plan`, `gemini plan`, and `document plan` to their `docs/<name>/plan.md` paths
- tests: `tests/integration/test_plans_into_docsets.py`, `tests/integration/test_roadmap_table.py`
- post-merge source of truth: clutch/roadmap.py

## Scope in / Scope out
**Scope in:**
- Move the five flat 2026-11-13 plan documents into docset directories while preserving their body content (updating internal citations among the five moved plans where helpful):
  - `docs/parallel-tickets-plan.md` -> `docs/parallel-tickets/plan.md`
  - `docs/training-data-plan.md` -> `docs/training-data/plan.md`
  - `docs/evidence-trail-plan.md` -> `docs/evidence-trail/plan.md`
  - `docs/upstream-issue-plan.md` -> `docs/upstream-issue/plan.md`
  - `docs/gemini-graphics-refactor-plan.md` -> `docs/gemini-graphics-refactor/plan.md`
- Keep `docs/document-agent/plan.md` in place and update its markdown body relative links (`../evidence-trail-plan.md` -> `../evidence-trail/plan.md`, `../training-data-plan.md` -> `../training-data/plan.md`) and `docs/<name>-plan.md` citations for the five moved plans (markdown body text only; never edit engine-managed `<!-- clutch:meta ... -->` headers).
- Write a `clutch.docset/1.0` manifest (`docset.yaml`) in each of the six directories using `clutch.docs_agent.docset.write_docset` and `hash_markdown_sections` over each directory's final `plan.md`:
  - `docs/document-agent/docset.yaml`
  - `docs/parallel-tickets/docset.yaml`
  - `docs/training-data/docset.yaml`
  - `docs/evidence-trail/docset.yaml`
  - `docs/upstream-issue/docset.yaml`
  - `docs/gemini-graphics-refactor/docset.yaml`
  Each manifest sets `schema: clutch.docset/1.0`, `canonical: {path: plan.md, facets: {type: plan, audience: developer, tone: default}, sections: <hash_markdown_sections(plan.md)>}`, and `derived: []`.
- Update markdown body path citations to the five moved plan files in `docs/roadmap.md`, `CLAUDE.md` (the `Keep new tests out of the hot test files` rationale line), and `AGENTS.md` (matching edit in both conduct files per `AGENTS.md`), never touching engine-managed `<!-- clutch:meta ... -->` headers.
- Note for retries: the existing branch already completed all six docset migrations, `docset.yaml` manifests, roadmap row 254, `CLAUDE.md`/`AGENTS.md` updates, and passed all four verification commands; a retry only verifies that everything passes cleanly without hand-editing any `<!-- clutch:meta ... -->` header.
- In `docs/roadmap.md` under `### 0.9.0`, add follow-up row `254`:
  - Stem: `` `plans-docsets-lens-reviews` ``
  - Owner: `document plan (decision 14)`
  - Kind: `chore`
  - Priority: `P3`
  - Depends on: `` `plans-into-docsets`, `doc-lenses-from-owner-prompts` ``
  - Content: run the `scope` and `buildability` review lenses on each of the six migrated 2026-11-13 plan docsets (`document-agent`, `parallel-tickets`, `training-data`, `evidence-trail`, `upstream-issue`, `gemini-graphics-refactor`) once row 79 lands.
- Add read-only integration tests in `tests/integration/test_plans_into_docsets.py` anchored on `Path(__file__).resolve().parents[2]` (no disk writes, no process spawning, no `REAL_IO_TESTS` entry) verifying docset discovery, manifest/facet validation, `clutch doc status --json`, `docs/roadmap.md` parsing, and `plan_path` resolution for the migrated plans.

**Scope out:**
- Running the `scope` and `buildability` review lenses on the migrated docsets (tracked by new follow-up roadmap row 254 `plans-docsets-lens-reviews`, depending on `doc-lenses-from-owner-prompts`).
- Migrating plans written outside the 2026-11-13 batch (all other flat plan files under `docs/` remain untouched).
- Editing `clutch/` engine code, historical changelog entries, or prose references inside unmigrated plan documents.
- Hand-editing `<!-- clutch:meta ... -->` comment headers (including their `relates:`, `verified:`, and `hash:` fields in `docs/document-agent/plan.md` and the moved plan files); these headers are engine-owned by Check's metadata refresh (`clutch/meta.py`) and must not be hand-edited by Implement or flagged by Review.
- Adding any standing test that pins exact plan prose, exact `canonical.sections` hashes (which change when plans are revised), or exact roadmap row text.

## Scope fence
- docs/document-agent/docset.yaml
- docs/document-agent/plan.md
- docs/parallel-tickets-plan.md
- docs/parallel-tickets/plan.md
- docs/parallel-tickets/docset.yaml
- docs/training-data-plan.md
- docs/training-data/plan.md
- docs/training-data/docset.yaml
- docs/evidence-trail-plan.md
- docs/evidence-trail/plan.md
- docs/evidence-trail/docset.yaml
- docs/upstream-issue-plan.md
- docs/upstream-issue/plan.md
- docs/upstream-issue/docset.yaml
- docs/gemini-graphics-refactor-plan.md
- docs/gemini-graphics-refactor/plan.md
- docs/gemini-graphics-refactor/docset.yaml
- docs/roadmap.md
- CLAUDE.md
- AGENTS.md
- tests/integration/test_plans_into_docsets.py

## Acceptance criteria
1. All six 2026-11-13 plans exist at `docs/<name>/plan.md` with sibling `docs/<name>/docset.yaml` (`document-agent`, `parallel-tickets`, `training-data`, `evidence-trail`, `upstream-issue`, `gemini-graphics-refactor`) and none of the five legacy flat `docs/<name>-plan.md` files remain, checked by `./dev.py test tests/integration/test_plans_into_docsets.py` (which fails if any expected `plan.md`/`docset.yaml` is missing or any legacy flat file still exists).
2. `discover_docsets(cwd=ROOT)` finds all six migrated docsets, every discovered `docset.yaml` loads via `load_docset` with `schema == "clutch.docset/1.0"`, its `canonical.facets` resolve via `resolve_selection("create", ...)` with `type=plan`, `audience=developer`, `tone=default`, and `canonical.sections` is non-empty, checked by `./dev.py test tests/integration/test_plans_into_docsets.py` (which fails on an invalid schema, unregistered facet, or empty sections map rather than passing silently).
3. `clutch doc status --json` exits 0 and reports all six migrated docsets with `canonical.section_count > 0` and zero missing derived docs or render artifacts, checked by `uv run clutch doc status --json` and `./dev.py test tests/integration/test_plans_into_docsets.py` (which fails if `main(["doc", "status", "--json"], cwd=ROOT)` returns non-zero or omits any of the six docsets).
4. `docs/roadmap.md` parses cleanly and `clutch.roadmap.plan_path` uniquely resolves `parallel plan`, `evidence plan`, `upstream plan`, `gemini plan`, and `document plan` against the repository's `docs/` files to their `docs/<name>/plan.md` paths (not `None` or the removed flat paths), checked by `./dev.py test tests/integration/test_plans_into_docsets.py` and `./dev.py test tests/integration/test_roadmap_table.py`.
5. `docs/roadmap.md` includes follow-up row 254 (`plans-docsets-lens-reviews`, depending on `plans-into-docsets` and `doc-lenses-from-owner-prompts`) under `### 0.9.0`, and markdown body text in `docs/document-agent/plan.md`, `docs/roadmap.md`, `CLAUDE.md`, and `AGENTS.md` points to the moved `docs/<name>/plan.md` paths rather than the removed flat paths (excluding engine-managed `<!-- clutch:meta ... -->` headers, which are owned by Check's `clutch/meta.py` refresh), verified in review of `git diff main...HEAD` (no standing test pins roadmap row text or plan prose).
6. Existing help registry links and roadmap table checks continue to pass, checked by `./dev.py test tests/integration/test_help.py` and `./dev.py test tests/integration/test_roadmap_table.py`.

## Verification
```
./dev.py test tests/integration/test_plans_into_docsets.py
./dev.py test tests/integration/test_roadmap_table.py
./dev.py test tests/integration/test_help.py
uv run clutch doc status --json
```

## Definition of rejected
- Any of the five legacy flat `docs/<name>-plan.md` files is left behind as a duplicate alongside `docs/<name>/plan.md`.
- Any `docset.yaml` is hand-written with placeholder or non-matching initial section hashes instead of being generated via `clutch.docs_agent.docset.hash_markdown_sections` over the final `plan.md`.
- `tests/integration/test_plans_into_docsets.py` writes to disk, requires `REAL_IO_TESTS`, or pins exact plan prose, exact section hashes, or exact roadmap row text.
- Any file outside `## Scope fence` (including `clutch/` code or unmigrated plan documents) is modified.

## Time budget
- expected: 10m
- stuck: 20m
