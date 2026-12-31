---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- cross-project-roadmap-fold

## Context
- docs/document-agent/plan.md#1. Dimensions, triggers, and tag-named files
- docs/document-agent/plan.md#4.2 Lens facet format
- docs/document-agent/plan.md#Where each piece lives
- clutch/fold.py::DEFAULT_DOC_SPECS_DIR
- clutch/fold.py::FACETS
- clutch/fold.py::TRIGGERS
- clutch/fold.py::TRIGGER_ALIASES
- clutch/fold.py::FacetDoc
- clutch/fold.py::load_facet
- clutch/fold.py::load_trigger
- clutch/specs/doc/triggers/revise.md
- clutch/specs/doc/facets/type/plan.md
- clutch/specs/doc/facets/type/roadmap.md
- test-gate.toml
- tests/unit/test_host_running.py::test_verb_table_matches_parser
- tests/unit/test_main_help.py::test_commands_have_description_and_examples
- tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py

## On-demand
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_cross_project_roadmap_fold.py

## Goal / Why
Deliver release `0.9.0` roadmap row 75 (`doc-facet-registry`): ship the complete tag-named Trigger and 6-dimension Facet registry under `clutch/docs_agent/facets.py`, the shipped trigger and facet Markdown files under `clutch/specs/doc/`, single-path delegation from `clutch/fold.py`, and the `clutch doc facets` CLI subcommand.

Today `clutch/fold.py` hardcodes a minimal 2-facet (`type/plan`, `type/roadmap`), 1-trigger (`revise` / `fold`) loader with no validation of `applies_to`, `requires`, or review lens frontmatter (`source`, `params`, `stages`, `verdicts`), and no CLI inspection verb. Shipping the complete closed-vocabulary registry and `clutch doc facets` establishes the single tag-keyed lookup boundary for `doc-review-runner`, `doc-lenses-from-owner-prompts`, `doc-render`, `doc-draft`, and `plans-into-docsets` without duplicating loader logic.

## Boundary contract
### Document-agent trigger and facet registry (`clutch/docs_agent/facets.py`, `clutch/specs/doc/`)
- disposition: create
- owner: clutch/docs_agent/facets.py
- consumers: `clutch/fold.py`, `clutch/__main__.py` (`clutch doc facets`), upcoming `doc-review-runner`, `doc-lenses-from-owner-prompts`, `doc-render`, and `doc-draft` surfaces, and unit/integration tests
- closest existing: `clutch/fold.py` (minimal 2-facet/1-trigger loader for roadmap folding) and `clutch/specs/__init__.py` (driver prompt-spec renderer for `ENGINE_LLM_SURFACES`). Neither owns the 6-dimension facet schema, trigger-to-dimension applicability rules, `requires` dependency validation, review lens frontmatter schema, or `clutch doc facets` listing.
- earning reason: Multiple production consumers (`clutch/fold.py`, `clutch/__main__.py`, and downstream document-agent surfaces) plus an independently testable `specs_dir` seam that keeps unit tests free of repo-disk reads.
- observable change: Create `clutch/docs_agent/__init__.py` and `clutch/docs_agent/facets.py` exporting `DEFAULT_DOC_SPECS_DIR`, `DIMENSIONS`, `TRIGGERS`, `TRIGGER_ALIASES`, `TRIGGER_DIMENSIONS`, `TRIGGER_SURFACES`, `TRIGGER_FILES`, `FACET_TAGS`, `FACETS`, `FacetError`, `TriggerSpec`, `FacetSpec`, `parse_trigger`, `parse_facet`, `load_trigger`, `load_facet`, `resolve_selection`, and `list_facets`. Ship all 5 tag-named trigger files under `clutch/specs/doc/triggers/` (`create`, `derive`, `review`, `revise`, `render`) and all 24 tag-named non-review facet files under `clutch/specs/doc/facets/` (`type` 11, `audience` 6, `tone` 2, `format` 3, `theme` 2). Support the `review` dimension in the registry and lens frontmatter validator (`source`, `params`, `stages`, `verdicts`) with an empty shipped `review` tag tuple until lens facets land.
- compatibility: Purely additive package and spec files; existing `clutch/specs/doc/facets/type/plan.md` and `clutch/specs/doc/facets/type/roadmap.md` remain valid and preserve `tests/integration/test_ask_queue_automation.py::test_roadmap_facet` and `tests/integration/test_cross_project_roadmap_fold_e2e.py`.
- acceptance: Direct key lookup loads only the requested trigger or facet file by `<trigger>` or `<dimension>/<tag>` (and registered aliases), validates frontmatter fail-closed with `FacetError` listing allowed keys or requirements, enforces `applies_to` and `requires` constraints in `resolve_selection`, and validates review lens frontmatter (`source`, `params`, `stages`, `verdicts`).
- tests: `tests/unit/test_doc_facet_registry.py`, `tests/integration/test_doc_facet_registry.py`
- post-merge source of truth: `clutch/docs_agent/facets.py`, `clutch/specs/doc/triggers/`, `clutch/specs/doc/facets/`

### Fold loader delegation (`clutch/fold.py`)
- disposition: extend
- owner: clutch/fold.py
- consumers: `clutch/fold.py::fold_documents`, `clutch/service.py`, `tests/unit/test_cross_project_roadmap_fold.py`, `tests/integration/test_cross_project_roadmap_fold_e2e.py`
- observable change: Replace the private `_load` helper and hardcoded minimal dictionaries in `clutch/fold.py` with delegation to `clutch/docs_agent/facets.py` (`DEFAULT_DOC_SPECS_DIR`, `FACETS`, `TRIGGERS = TRIGGER_FILES`, `TRIGGER_ALIASES`, `load_facet`, `load_trigger`), converting `FacetError` to `FoldError` and returning `FacetDoc(doc.key, doc.metadata, doc.body)`.
- compatibility: Preserves `FoldError`, `FacetDoc`, `load_facet(key, *, specs_dir=...)`, and `load_trigger(key, *, specs_dir=...)` signatures and error matching (`type/plan.*type/roadmap`, `revise.*fold`, `frontmatter`). Updates the synthetic `specs` fixture in `tests/unit/test_cross_project_roadmap_fold.py` to include required `version`, `summary`, and `applies_to` frontmatter keys.
- acceptance: `clutch/fold.py` has zero duplicate frontmatter parsing logic, and existing unit and E2E fold tests pass.
- tests: `tests/unit/test_cross_project_roadmap_fold.py`, `tests/integration/test_cross_project_roadmap_fold_e2e.py`
- post-merge source of truth: `clutch/docs_agent/facets.py`, `clutch/fold.py`

### CLI `doc` command group (`clutch/__main__.py`)
- disposition: extend
- owner: clutch/__main__.py
- consumers: Operators and agents running `clutch doc facets`, CLI help and verb-table tests
- observable change: Add top-level command group `doc` with subcommand `facets` (`--dimension`, `--trigger`, `--json`) via `_command` in `_parser()`, dispatched early in `main()` without requiring `config.yaml` or taking any lock. Update `clutch/docs/host-running.md`, `README.md`, and `docs/how-clutch-works.md` (`2.1 Verbs` and a new `## 15. Documents` section).
- compatibility: Purely additive command group; all existing command groups and subcommands remain unchanged.
- acceptance: `clutch doc facets` prints triggers and facets (human-readable or `--json`), filters by `--dimension` and `--trigger` (accepting aliases `draft` and `fold`), exits 0 on success and 2 with a paved road on refusal, and satisfies `test_main_help.py`, `test_host_running.py`, `test_readme.py`, and `test_help.py`.
- tests: `tests/unit/test_doc_facet_registry.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/integration/test_doc_facet_registry.py`, `tests/integration/test_help.py`
- post-merge source of truth: `clutch/__main__.py`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`

## Scope in / Scope out
In:
- `clutch/docs_agent/__init__.py` and `clutch/docs_agent/facets.py`: create the document-agent trigger and facet registry (zero `dev.py` mentions, >= 90% unit branch coverage):
  - Closed vocabularies:
    - `DEFAULT_DOC_SPECS_DIR = Path(__file__).resolve().parent.parent / "specs" / "doc"`
    - `DIMENSIONS = ("type", "audience", "tone", "review", "format", "theme")`
    - `TRIGGERS = ("create", "derive", "review", "revise", "render")`
    - `TRIGGER_ALIASES = {"draft": "create", "fold": "revise"}`
    - `TRIGGER_DIMENSIONS = {"create": ("type", "audience", "tone"), "derive": ("type", "audience", "tone"), "review": ("review",), "revise": (), "render": ("format", "theme")}`
    - `TRIGGER_SURFACES = {"create": ("doc_draft",), "derive": ("doc_derive", "doc_review"), "review": ("doc_review",), "revise": ("doc_fold",), "render": ()}`
    - `TRIGGER_FILES = {key: f"triggers/{key}.md" for key in TRIGGERS}`
    - `FACET_TAGS` (sorted per dimension):
      - `"type"`: `("ai-rule", "api", "architecture", "blog", "overview", "plan", "release-notes", "roadmap", "seed", "spec", "whitepaper")`
      - `"audience"`: `("ai", "developer", "non-technical", "student", "technical", "user")`
      - `"tone"`: `("default", "examples")`
      - `"review"`: `()` (review lens files ship in `doc-lenses-from-owner-prompts` and `doc-lens-automatable`)
      - `"format"`: `("html", "markdown", "pdf")`
      - `"theme"`: `("dark", "light")`
    - `FACETS = {f"{dim}/{tag}": f"facets/{dim}/{tag}.md" for dim, tags in FACET_TAGS.items() for tag in tags}`
  - Data types: `FacetError(ValueError)`, `TriggerSpec` (`key`, `version`, `summary`, `aliases`, `dimensions`, `applies_to`, `metadata`, `body`), `FacetSpec` (`key`, `dimension`, `tag`, `version`, `summary`, `aliases`, `applies_to`, `requires`, `source`, `params`, `stages`, `verdicts`, `metadata`, `body`).
  - `parse_trigger(key, text)` and `load_trigger(key, *, specs_dir=None)`:
    - Resolve `specs_dir = DEFAULT_DOC_SPECS_DIR if specs_dir is None else specs_dir` at call time.
    - Resolve aliases (`draft` -> `create`, `fold` -> `revise`); refuse unknown keys with `FacetError` listing allowed triggers followed by aliases (so `revise` precedes `fold`).
    - Read only `specs_dir / TRIGGER_FILES[canonical]` by direct key lookup (never scan directories).
    - Validate YAML frontmatter (`trigger == canonical`, non-empty `version` str, non-empty `summary` str, `aliases` list of str, `applies_to` list of str, optional `dimensions` list of valid `DIMENSIONS` defaulting to `TRIGGER_DIMENSIONS[canonical]`, no unknown frontmatter keys, non-empty Markdown body). On missing/unreadable file or malformed frontmatter, raise `FacetError` mentioning `frontmatter` and the relative path.
  - `parse_facet(key, text)` and `load_facet(key, *, specs_dir=None, extra_facets=None)`:
    - Resolve `specs_dir = DEFAULT_DOC_SPECS_DIR if specs_dir is None else specs_dir` at call time.
    - Accept canonical `<dimension>/<tag>` from `FACETS` or optional `extra_facets` mapping (`{key: rel_path}` or alias map for host/lens extensions). Refuse unknown keys fail-closed with `FacetError` listing allowed facet keys (with `type/plan` before `type/roadmap`).
    - Read only the single mapped file under `specs_dir` by direct key lookup (never scan directories).
    - Validate YAML frontmatter: required `facet == canonical_key`, non-empty `version` str, non-empty `summary` str, non-empty `applies_to` list of valid `TRIGGERS`; optional `aliases` list of str (default `[]`) and `requires` list of `{dim: [values]}` dicts where each `dim` is in `DIMENSIONS` and values are non-empty strings (default `[]`).
    - For `review/*` lens facets, validate lens fields: optional `source` (non-empty str) and `params` (dict of str -> str), required non-empty `stages` (list of dicts each with non-empty `role` str, `count` int >= 1, `isolated` bool, `sees` list of str) and required non-empty `verdicts` (list of non-empty str). Refuse lens-only keys (`source`, `params`, `stages`, `verdicts`) on non-review facets, refuse unknown frontmatter keys on all facets, and refuse empty bodies.
  - `resolve_selection(trigger_key, selections, *, specs_dir=None, extra_facets=None)`:
    - Resolve `specs_dir = DEFAULT_DOC_SPECS_DIR if specs_dir is None else specs_dir` at call time.
    - Load the trigger via `load_trigger`.
    - For every `(dimension, tag)` in `selections`: refuse unknown dimensions or dimensions not in `trigger.dimensions` with `FacetError` naming the trigger's applicable dimensions; load each selected facet via `load_facet`; verify `trigger.key in facet.applies_to`; verify every `requires` constraint against the selected tags (for example, `theme/light` or `theme/dark` requires `format` in `["html", "pdf"]`, so `render` with `format="markdown"` and `theme="light"` raises `FacetError` naming the requirement).
    - Return `(trigger, loaded_facets)` reading only the active trigger file and the selected facet files.
  - `list_facets(*, specs_dir=None, dimension=None, trigger=None)`:
    - Resolve `specs_dir = DEFAULT_DOC_SPECS_DIR if specs_dir is None else specs_dir` at call time so unit tests can redirect `DEFAULT_DOC_SPECS_DIR` to `tmp_path` without reading repo files.
    - Validate optional `dimension` against `DIMENSIONS` and optional `trigger` against `TRIGGERS` + `TRIGGER_ALIASES`, raising `FacetError` with a paved road on unknown values.
    - Return a structured dict with `"triggers"` (filtered when `trigger` is given) and `"facets"` grouped by dimension (filtered by `dimension` and/or `trigger` applicability).
- Shipped trigger files under `clutch/specs/doc/triggers/` (frontmatter with `version: "1.0"`, `summary`, `aliases`, `dimensions`, `applies_to`, NO `clutch:meta` header, ZERO `dev.py` mentions):
  - `clutch/specs/doc/triggers/create.md` (`aliases: [draft]`, `dimensions: [type, audience, tone]`, `applies_to: [doc_draft]`).
  - `clutch/specs/doc/triggers/derive.md` (`aliases: []`, `dimensions: [type, audience, tone]`, `applies_to: [doc_derive, doc_review]`).
  - `clutch/specs/doc/triggers/review.md` (`aliases: []`, `dimensions: [review]`, `applies_to: [doc_review]`).
  - `clutch/specs/doc/triggers/revise.md`: keep existing `trigger: revise`, `version: "1.0"`, `aliases: [fold]`, `applies_to: [doc_fold]`, and body; add `dimensions: []` to frontmatter so all 5 triggers share one uniform schema.
  - `clutch/specs/doc/triggers/render.md` (`aliases: []`, `dimensions: [format, theme]`, `applies_to: []`).
- Shipped facet files under `clutch/specs/doc/facets/` (adapted from the design examples under `docs/document-agent/`, with `version: "1.0"`, `summary`, `aliases: []`, `applies_to`, `requires`, NO `clutch:meta` header, ZERO `dev.py` mentions — specifically omit any `dev.py` reference when adapting `type/seed`):
  - `clutch/specs/doc/facets/type/`: keep existing `plan.md` and `roadmap.md` untouched; create `ai-rule.md`, `api.md`, `architecture.md`, `blog.md`, `overview.md`, `release-notes.md`, `seed.md`, `spec.md`, `whitepaper.md` (`applies_to: [create, derive]`, `requires: []`).
  - `clutch/specs/doc/facets/audience/`: create `ai.md`, `developer.md`, `non-technical.md`, `student.md`, `technical.md`, `user.md` (`applies_to: [create, derive]`, `requires: []`).
  - `clutch/specs/doc/facets/tone/`: create `default.md`, `examples.md` (`applies_to: [create, derive]`, `requires: []`).
  - `clutch/specs/doc/facets/format/`: create `html.md`, `markdown.md`, `pdf.md` (`applies_to: [render]`, `requires: []`).
  - `clutch/specs/doc/facets/theme/`: create `dark.md`, `light.md` (`applies_to: [render]`, `requires: [{format: [html, pdf]}]`).
- `clutch/fold.py`:
  - Import `DEFAULT_DOC_SPECS_DIR`, `FACETS`, `TRIGGER_ALIASES`, `TRIGGER_FILES as TRIGGERS`, `FacetError`, `load_facet as _load_facet`, `load_trigger as _load_trigger` from `clutch.docs_agent.facets`.
  - Remove the duplicate `_load` helper and rewrite `load_facet(key, *, specs_dir=DEFAULT_DOC_SPECS_DIR)` and `load_trigger(key, *, specs_dir=DEFAULT_DOC_SPECS_DIR)` as thin wrappers that keep their `specs_dir=DEFAULT_DOC_SPECS_DIR` default, pass `specs_dir` through to `_load_facet` / `_load_trigger`, convert `FacetError` to `FoldError(str(exc))`, and return `FacetDoc(doc.key, doc.metadata, doc.body)`.
  - Nothing else changes in `clutch/fold.py`.
- `clutch/__main__.py`:
  - In `_parser()`: add top-level group `doc` (`help="inspect and work with document-agent facets and triggers"`, description listing `Subcommands: facets.`, epilog with parseable examples) and subcommand `facets` via `_command(doc_sub, "facets", ...)` with `--dimension`, `--trigger`, and `--json`, plus parseable `examples=["clutch doc facets", "clutch doc facets --dimension type", "clutch doc facets --trigger render --json"]`.
  - In `main()`: handle `args.verb == "doc"` in the early no-config/no-lock dispatch block: call `list_facets(dimension=args.dimension, trigger=args.trigger)`, print JSON when `--json` else a readable summary of triggers and facets by dimension, return `0`, or `_fail("doc facets", str(exc))` (exit `2`) on `FacetError`.
  - Never name `dev.py` in `clutch/__main__.py`.
- Command documentation updates (do not hand-edit `clutch:meta` headers; Check owns them):
  - `clutch/docs/host-running.md`: add a `| `doc facets` | Yes | ... |` row to the verb table (no `dev.py` mentions).
  - `README.md`: mention `uv run clutch doc facets` above `## Developing clutch`.
  - `docs/how-clutch-works.md`: add a `| `doc facets [--dimension DIM] [--trigger TRIG] [--json]` | no | ... |` row in section `2.1 Verbs`, and add a concise `## 15. Documents` section describing the closed Trigger vocabulary, 6-dimension Facet registry, direct tag-keyed lookup, and `clutch doc facets`.
- `tests/unit/test_cross_project_roadmap_fold.py`:
  - Update only the 3-line synthetic `specs` fixture inside `plans()` so its generated `type/plan`, `type/roadmap`, and `revise` files include valid `version`, `summary`, and `applies_to` frontmatter. Nothing else changes in `tests/unit/test_cross_project_roadmap_fold.py`.
- `tests/unit/test_doc_facet_registry.py` (new unit test file; `tmp_path` and in-memory fakes only; zero repo file reads, zero subprocesses, zero sockets):
  - Tests `parse_trigger`, `load_trigger`, `parse_facet`, `load_facet`, `resolve_selection`, `list_facets`, and `clutch.__main__.main(["doc", "facets", ...], cwd=tmp_path)` against synthetic `tmp_path` specs directories, including a test that redirects `clutch.docs_agent.facets.DEFAULT_DOC_SPECS_DIR` to `tmp_path` via `monkeypatch.setattr` to prove `specs_dir=None` resolves at call time for both the loader functions and `main(["doc", "facets", ...])` without reading repo files.
  - Covers alias resolution (`draft` -> `create`, `fold` -> `revise`), fail-closed refusal on unknown triggers/facets/dimensions, missing/malformed frontmatter, unknown frontmatter keys, empty body, lens facet frontmatter (`review/*` with `source`, `params`, `stages`, `verdicts`, plus refusal when lens fields appear on non-review facets or required lens fields are missing on `review/*`), `applies_to` mismatch refusal, `requires` satisfaction (`render` + `format=html` + `theme=light`) vs. refusal (`render` + `format=markdown` + `theme=light`), minimal-context direct lookup (only the requested trigger and selected facet files are opened, proved without reading unselected files), and `clutch doc facets` human/JSON output and exit-2 refusal on invalid `--dimension` / `--trigger`.
- `tests/integration/test_doc_facet_registry.py` (new read-only integration test; no `REAL_IO_TESTS` entry, no disk writes):
  - Verifies every file on disk under `clutch/specs/doc/triggers/` and `clutch/specs/doc/facets/` matches `TRIGGER_FILES` and `FACETS` 1-to-1 (no missing or unregistered files), asserts no shipped file under `clutch/specs/doc/triggers/` or `clutch/specs/doc/facets/` contains `clutch:meta`, loads every shipped trigger and all 24 shipped facets cleanly through default `load_trigger` / `load_facet`, verifies `resolve_selection` succeeds on valid combinations (`create` with `type/plan`, `audience/developer`, `tone/default`; `render` with `format/html`, `theme/light`) and refuses `render` with `format/markdown`, `theme/light`, and verifies `main(["doc", "facets", "--json"], cwd=tmp_path)` returns exit 0 with all 5 triggers and 24 facets.

Out:
- Review lens facet files under `clutch/specs/doc/facets/review/` (deferred to `doc-lenses-from-owner-prompts` and `doc-lens-automatable`).
- `docset.yaml` manifest, section hashing, and `clutch doc status` (deferred to `docset-manifest`).
- Render themes CSS (`light.css`, `dark.css`), Markdown-to-HTML/PDF rendering, and `documents` config block (deferred to `doc-render`).
- Headless/interactive document drafting and `doc-plan` ask prompt (deferred to `doc-draft`).
- MCP `clutch_doc_*` tools and dashboard controls (deferred to `mcp-doc-tools`).
- Modifying `clutch/index.py`, `clutch/backup.py`, `clutch/config.py`, `clutch/help.py`, `test-gate.toml`, `tests/integration/conftest.py`, or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/docs_agent/__init__.py
- clutch/docs_agent/facets.py
- clutch/fold.py
- clutch/specs/doc/triggers/
- clutch/specs/doc/facets/
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_cross_project_roadmap_fold.py
- tests/unit/test_doc_facet_registry.py
- tests/integration/test_doc_facet_registry.py

## Acceptance criteria
1. `clutch/docs_agent/facets.py` enforces closed vocabularies for all 5 triggers (`create`, `derive`, `review`, `revise`, `render`, with aliases `draft` -> `create` and `fold` -> `revise`) and all 6 dimensions (`type`, `audience`, `tone`, `review`, `format`, `theme`), loads only the requested trigger or facet file by direct key lookup (never scanning directories or returning `None` for unknown keys), validates frontmatter including `applies_to`, `requires`, and review lens fields (`source`, `params`, `stages`, `verdicts`, refusing lens-only keys on non-review facets and missing `stages`/`verdicts` on `review/*`), and refuses inapplicable dimensions or unmet `requires` constraints (`render` with `format=markdown` and `theme=light`) with `FacetError`, checked by `./dev.py test tests/unit/test_doc_facet_registry.py`.
2. `clutch/fold.py` delegates `load_facet`, `load_trigger`, and its registry constants to `clutch/docs_agent/facets.py` (no duplicate frontmatter parser), preserves `FoldError` and `FacetDoc` behavior for all existing fold unit and E2E tests, and unit branch coverage of `clutch/docs_agent/` and `clutch/fold.py` is at least 90% under `tmp_path`/in-memory tests without lowering any threshold in `test-gate.toml`, checked by `./dev.py test tests/unit/test_doc_facet_registry.py tests/unit/test_cross_project_roadmap_fold.py --cov=clutch.docs_agent --cov=clutch.fold --cov-branch --cov-fail-under=90`.
3. Every shipped trigger file under `clutch/specs/doc/triggers/` (5 files) and facet file under `clutch/specs/doc/facets/` (24 files: 11 `type`, 6 `audience`, 2 `tone`, 3 `format`, 2 `theme`) matches `TRIGGER_FILES` and `FACETS` 1-to-1 with zero extra or missing files, contains no `clutch:meta` block, loads cleanly through the default loader, keeps `type/plan`, `type/roadmap`, and `revise` compatible with existing fold and roadmap-facet tests, and contains zero `dev.py` references anywhere under `clutch/`, checked by `./dev.py test tests/integration/test_doc_facet_registry.py tests/integration/test_cross_project_roadmap_fold_e2e.py tests/integration/test_ask_queue_automation.py tests/integration/test_engine_text_verbs.py`.
4. `clutch doc facets [--dimension DIM] [--trigger TRIG] [--json]` is registered under the `doc` command group in `clutch/__main__.py` via `_command`, runs without `config.yaml` or a lock, prints triggers and facets (human-readable or JSON), exits 0 on valid queries and 2 with a paved road on invalid `--dimension` or `--trigger`, and stays synchronized with `clutch/docs/host-running.md`, `README.md`, `docs/how-clutch-works.md`, CLI help, and help-link tests, checked by `./dev.py test tests/unit/test_doc_facet_registry.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_doc_facet_registry.py tests/integration/test_help.py`.

## Verification
```
./dev.py test tests/unit/test_doc_facet_registry.py tests/unit/test_cross_project_roadmap_fold.py --cov=clutch.docs_agent --cov=clutch.fold --cov-branch --cov-fail-under=90
./dev.py test tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py
./dev.py test tests/integration/test_doc_facet_registry.py tests/integration/test_cross_project_roadmap_fold_e2e.py tests/integration/test_ask_queue_automation.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Unknown trigger, dimension, or facet keys, inapplicable facets, or unmet `requires` constraints (such as `theme/light` with `format/markdown`) are silently ignored or return `None` instead of raising `FacetError` with a paved road.
- `load_trigger`, `load_facet`, or `resolve_selection` scans directories or loads unselected facet files into context instead of resolving directly by key.
- `clutch/fold.py` retains a duplicate frontmatter parser instead of delegating to `clutch/docs_agent/facets.py`.
- Any file under `clutch/` (including `clutch/specs/doc/facets/type/seed.md`) mentions `dev.py`, or any shipped file under `clutch/specs/doc/` carries a `clutch:meta` block.
- Unit branch coverage of `clutch/docs_agent/` or `clutch/fold.py` drops below 90%, `tests/unit/test_doc_facet_registry.py` reads repo files or starts a process, or any file outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m
