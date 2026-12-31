---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- cross-project-roadmap-fold
- doc-facet-registry

## Context
- docs/document-agent/plan.md#2. Doc sets: one canonical document and its derived versions
- docs/document-agent/plan.md#Where each piece lives
- docs/CLUTCH_FEEDBACK.md#4.1 Derived Render Artifacts
- docs/CLUTCH_FEEDBACK.md#4.2 Stratified Sampling
- clutch/docs_agent/facets.py::DIMENSIONS
- clutch/docs_agent/facets.py::FACET_TAGS
- clutch/workspace.py::WorkspaceConfig
- clutch/workspace.py::WorkspaceError
- clutch/workspace.py::atomic_write
- clutch/workspace.py::default_workspace_dir
- clutch/workspace.py::load_workspace
- test-gate.toml
- tests/unit/test_host_running.py::test_verb_table_matches_parser
- tests/unit/test_main_help.py::test_commands_have_description_and_examples
- tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py

## On-demand
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md

## Goal / Why
Deliver release `0.9.0` roadmap row 76 (`docset-manifest`): implement the `clutch.docset/1.0` manifest model (strict writer, tolerant reader), deterministic Markdown heading-slug section hashing, Stage 0 derived render artifact hashing/verification, stratified `100%` mechanical + `full` + bounded deterministic `sample` scope declarations, docset discovery across registered `<project>/docs/` and `<workspace>/docs/`, and the `clutch doc status` CLI subcommand.

Today `clutch/docs_agent/` only ships the trigger and facet registry (`facets.py`) with no manifest schema, no canonical-to-derived provenance or drift tracking, no Stage 0 render artifact manifest contract, no stratified scope sampling, and no `clutch doc status` verb. Landing `clutch/docs_agent/docset.py` and `clutch doc status` establishes the single mechanical state owner that `doc-derive-fidelity`, `doc-fold-apply`, `doc-draft`, `plans-into-docsets`, and web-set review lenses build on.

## Boundary contract
### Docset manifest, section hashing, render artifacts, and stratified scopes (`clutch/docs_agent/docset.py`)
- disposition: create
- owner: clutch/docs_agent/docset.py
- consumers: `clutch/__main__.py` (`clutch doc status`), upcoming `doc-derive-fidelity`, `doc-fold-apply`, `doc-draft`, `plans-into-docsets`, and web-set review lenses, plus unit tests
- closest existing: `clutch/docs_agent/facets.py` (owns closed trigger/facet vocabularies) and `clutch/workspace.py` (owns `workspace.yaml` loading and `atomic_write`). Neither owns `docset.yaml` parsing/serialization, Markdown heading-slug hashing, derived-document staleness/divergence detection, Stage 0 render artifact verification, or stratified sample selection.
- earning reason: Multiple production consumers (`clutch/__main__.py` and downstream document-agent workflows `doc-derive-fidelity`, `doc-fold-apply`, `doc-draft`) plus a dedicated `clutch.docset/1.0` storage boundary that reuses `clutch.docs_agent.facets.FACET_TAGS` and `clutch.workspace` without duplicating atomic writes or workspace config parsing.
- observable change: Create `clutch/docs_agent/docset.py` exporting `DOCSET_SCHEMA = "clutch.docset/1.0"`, `DERIVED_STATES = ("current", "stale", "diverged", "stale+diverged", "missing")`, `ARTIFACT_KINDS = ("built_html", "screenshot", "mechanical_facts")`, `ARTIFACT_STATES = ("current", "drifted", "missing")`, `DocsetError`, strict-writer/tolerant-reader models (`DocsetManifest`, `CanonicalDoc`, `DerivedDoc`, `DerivedRender`, `BuiltFrom`, `FidelityRecord`, `RenderProducer`, `RenderArtifact`, `SampleGroup`, `ModelScope`, `DocsetScopes`), pure helpers (`slugify_heading`, `hash_bytes`, `hash_markdown_sections`, `select_stratified_sample`, `ensure_can_derive`), I/O helpers (`parse_docset`, `load_docset`, `dump_docset`, `write_docset`), and discovery/status functions (`discover_docsets`, `docset_status`, `status_report`).
- compatibility: Purely additive module under `clutch/docs_agent/`; does not alter `clutch/docs_agent/facets.py`, `clutch/fold.py`, or `clutch/workspace.py`.
- acceptance: Strict writer rejects unknown keys, invalid schema versions, unsafe relative paths, unknown facet tags, invalid `sha256:<64 hex>` render artifact hashes, and invalid sample bounds; tolerant reader accepts `clutch.docset/1.<minor>` manifests while ignoring unknown additive fields and refusing unknown major versions (such as `clutch.docset/2.0`); `docset_status` classifies every derived file into `DERIVED_STATES` and every render artifact into `ARTIFACT_STATES`; `ensure_can_derive` refuses `diverged` and `stale+diverged` unless `discard_edits=True`; `select_stratified_sample` deterministically selects up to `max_count` edge-case siblings; `discover_docsets` finds `docset.yaml` across registered active `<project>/docs/` and `<workspace>/docs/` (or single-repo `<cwd>/docs/` / explicit paths).
- tests: `tests/unit/test_docset_manifest.py`
- post-merge source of truth: `clutch/docs_agent/docset.py`

### CLI `doc status` subcommand (`clutch/__main__.py`)
- disposition: extend
- owner: clutch/__main__.py
- consumers: Operators and agents running `clutch doc status`, CLI help and verb-table tests
- observable change: Extend the top-level `doc` command group in `_parser()` with subcommand `status` (`[PATH ...]`, `--workspace DIR`, `--project SLUG`, `--json`) via `_command`, dispatched in the early no-config/no-lock `args.verb == "doc"` block in `main()`. Update `clutch/docs/host-running.md`, `README.md`, and `docs/how-clutch-works.md` (`2.1 Verbs` and `15. Documents`).
- compatibility: Purely additive subcommand under the existing `doc` group; `clutch doc facets` and all other commands remain unchanged.
- acceptance: `clutch doc status` runs without `config.yaml` or any lock, prints human-readable or `--json` status across discovered docsets (or `doc status: none` when none exist), exits `0` on success and `2` with a paved road on invalid manifests, missing canonical files, or unknown workspace/project filters, and satisfies `test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_help.py`, and `test_engine_text_verbs.py`.
- tests: `tests/unit/test_docset_manifest.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/unit/test_help.py`, `tests/integration/test_help.py`, `tests/integration/test_engine_text_verbs.py`
- post-merge source of truth: `clutch/__main__.py`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`

## Scope in / Scope out
In:
- `clutch/docs_agent/docset.py`: create the docset manifest, hashing, render-artifact, stratified-scope, discovery, and status module (zero `dev.py` mentions, >= 90% unit branch coverage):
  - Constants and error:
    - `DOCSET_SCHEMA = "clutch.docset/1.0"`
    - `DERIVED_STATES = ("current", "stale", "diverged", "stale+diverged", "missing")`
    - `ARTIFACT_KINDS = ("built_html", "screenshot", "mechanical_facts")`
    - `ARTIFACT_STATES = ("current", "drifted", "missing")`
    - `class DocsetError(ValueError): pass`
  - Safe relative path validation:
    - Reject empty strings, absolute paths, `..` traversal segments, backslashes, and NUL bytes with `DocsetError` naming a safe relative path.
  - Section identity and hashing (pure Python, no `clutch/index.py` import):
    - `hash_bytes(data: bytes) -> str`: lowercase 64-char SHA-256 hex digest.
    - `slugify_heading(heading: str) -> str`: lowercase, strip leading/trailing whitespace, strip punctuation matching `[^\w\- ]`, collapse whitespace and hyphen runs to single `-`, strip leading/trailing `-` (falling back to `"section"` if empty).
    - `hash_markdown_sections(text: str) -> dict[str, str]`: split Markdown on ATX headings (`^#{1,6}\s+(.+?)\s*#*$`) while ignoring lines inside fenced code blocks (```` ``` ```` or `~~~`). Hash each heading's section text (from its heading line up to the next heading line, normalized with `\n` line endings) via `hash_bytes(section.encode("utf-8"))`. Disambiguate duplicate heading slugs deterministically (`slug`, `slug-2`, `slug-3`, ...) so no section silently overwrites another. Return `{}` when the document has no ATX headings.
  - Manifest schema (`clutch.docset/1.0`, strict writer and tolerant reader):
    - `CanonicalDoc`: `path: str` (safe relative path), `facets: dict[str, str]` (keys in `DIMENSIONS`, tags validated against `FACET_TAGS[dim]` when `FACET_TAGS[dim]` is non-empty), `sections: dict[str, str]` (heading slug -> 64-char lowercase hex hash, default `{}`).
    - `DerivedRender`: `format: str` (in `FACET_TAGS["format"]`), `theme: str | None = None` (when set, in `FACET_TAGS["theme"]` and `format` must be in `("html", "pdf")`), `path: str` (safe relative path).
    - `BuiltFrom`: `commit: str | None = None`, `sections: dict[str, str]` (heading slug -> 64-char lowercase hex hash).
    - `FidelityRecord`: `verdict: str` (non-empty string), `report: str` (safe relative path).
    - `DerivedDoc`: `path: str` (safe relative path), `facets: dict[str, str]` (validated against `DIMENSIONS` / `FACET_TAGS`), `renders: list[DerivedRender] = []`, `built_from: BuiltFrom`, `hash: str` (64-char lowercase hex digest of the derived file when clutch last wrote it), `fidelity: FidelityRecord | None = None`.
    - Stage 0 derived render artifacts:
      - `RenderProducer`: `argv: list[str]` (non-empty list of non-empty strings), `outputs: list[str] = []` (safe relative paths).
      - `RenderArtifact`: `path: str` (safe relative path), `kind: Literal["built_html", "screenshot", "mechanical_facts"]`, `sha256: str` (must match `^sha256:[0-9a-f]{64}$`, matching `isolated-readonly-call`), `url: str | None = None`, `viewport: str | None = None`, `theme: str | None = None`.
    - Stratified sampling scopes:
      - `SampleGroup`: `family: str` (non-empty string), `population_count: int` (`>= 0`), `max_count: int` (`>= 1`), `selected: list[str]` (unique safe relative paths; must satisfy `len(selected) <= max_count` and `len(selected) <= population_count`).
      - `ModelScope`: `full: list[str] = []` (unique safe relative paths/patterns), `sample: list[SampleGroup] = []`.
      - `DocsetScopes`: `mechanical_scope: list[str] = []` (100% deterministic check targets, safe relative paths/patterns), `model_scope: ModelScope = Field(default_factory=ModelScope)`.
    - `DocsetManifest`: `schema: str` (`"clutch.docset/1.0"` on strict write), `canonical: CanonicalDoc`, `derived: list[DerivedDoc] = []` (refuse duplicate `derived[].path` and refuse a derived path equal to `canonical.path`), `render_producer: RenderProducer | None = None`, `render_artifacts: list[RenderArtifact] = []` (refuse duplicate `render_artifacts[].path`), `scopes: DocsetScopes | None = None`.
    - Strict writer (`dump_docset(manifest) -> str`, `write_docset(path, manifest) -> None`): validates with `extra="forbid"`, requires exact `schema == "clutch.docset/1.0"`, emits clean YAML, and writes atomically via `clutch.workspace.atomic_write`.
    - Tolerant reader (`parse_docset(text) -> DocsetManifest`, `load_docset(path) -> DocsetManifest`): requires `schema` matching `^clutch\.docset/1\.\d+$` (refusing missing schema or unknown major versions such as `clutch.docset/2.0` with `DocsetError` naming `clutch.docset/1.0`), ignores unknown additive fields (`extra="ignore"`) on the manifest and nested models, and raises `DocsetError` on YAML/I/O/validation errors with a paved road.
  - Stratified sample selection helper:
    - `select_stratified_sample(candidates: list[str], *, max_count: int, density: dict[str, int | float] | None = None) -> list[str]`: refuses `max_count < 1` with `DocsetError`; deduplicates while sorting deterministically; when `len(unique) <= max_count`, returns all sorted candidates; otherwise deterministically picks edge cases (when `density` is provided: highest density, lowest density, median density, then evenly spaced remaining items with lexical path tie-break; when `density` is `None`: first, last, middle, then evenly spaced remaining items), preserving bounded length `<= max_count`.
  - Mechanical status and overwrite guard:
    - `docset_status(manifest_path: Path, *, scope: str | None = None) -> dict`:
      - Loads `manifest_path` via `load_docset`.
      - Resolves `canonical` relative to `manifest_path.parent`; refuses a missing or unreadable canonical file with `DocsetError` naming the missing path.
      - Computes live canonical section hashes via `hash_markdown_sections`.
      - For each `DerivedDoc`: computes `stale_sections` (sorted slugs where `live_sections.get(slug) != expected_hash`), checks whether the derived file exists on disk and whether `hash_bytes(file.read_bytes()) != entry.hash`, and assigns `state` from `DERIVED_STATES` (`"missing"`, `"stale+diverged"`, `"stale"`, `"diverged"`, or `"current"`).
      - For each `RenderArtifact`: checks whether the file exists on disk and whether `f"sha256:{hash_bytes(file.read_bytes())}" == artifact.sha256`, assigning `state` from `ARTIFACT_STATES` (`"missing"`, `"drifted"`, or `"current"`).
      - Returns a JSON-serializable dict with `scope`, `docset_dir`, `manifest_path`, `canonical` (`path`, `facets`, `section_count`), `derived` (list of `{path, facets, state, stale_sections, fidelity}`), `render_artifacts` (list of `{path, kind, sha256, state, url, viewport, theme}`), and `scopes` (summary when present, `None` otherwise).
    - `ensure_can_derive(derived_status: dict, *, discard_edits: bool = False) -> None`:
      - When `derived_status["state"]` is `"diverged"` or `"stale+diverged"` and `discard_edits` is `False`, raises `DocsetError` naming `clutch doc fold <path>` and `--discard-edits`.
  - Discovery and report:
    - `discover_docsets(*, cwd: Path, paths: list[Path] | None = None, workspace_dir: Path | None = None, project: str | None = None) -> list[tuple[str | None, Path]]`:
      - When `paths` is provided: resolves each path relative to `cwd`; accepts a `docset.yaml` file, a directory containing `docset.yaml`, or a directory searched recursively for `docset.yaml`; refuses a missing path with `DocsetError`.
      - When `paths` is omitted and `workspace_dir` is provided: loads `workspace.yaml` via `clutch.workspace.load_workspace(workspace_dir)`. If `project` is specified, validates it against registered active project slugs (refusing unknown slugs with `DocsetError` listing registered slugs) and searches only that `<project.root_path>/docs/`. Otherwise searches `<project.root_path>/docs/` for every active project plus `<workspace_dir>/docs/` (labeled `"workspace"`).
      - When both `paths` and `workspace_dir` are omitted: refuses `--project` with `DocsetError` naming `--workspace` or `CLUTCH_WORKSPACE`, and searches `<cwd>/docs/` recursively for `docset.yaml`.
      - Returns a deterministically sorted, deduplicated list of `(scope_label, manifest_path)` pairs.
    - `status_report(*, cwd: Path, paths: list[Path] | None = None, workspace_dir: Path | None = None, project: str | None = None) -> dict`:
      - Calls `discover_docsets` and `docset_status` for each manifest and returns `{"docsets": [...]}`.
- `clutch/__main__.py`:
  - In `_parser()`: update the `doc` group `description` (`Subcommands: facets, status.`) and `epilog` (adding `clutch doc status`), and add `_command(doc_sub, "status", ...)` with `paths` (`nargs="*"`, `type=Path`), `--workspace` (`type=Path`, `metavar="DIR"`), `--project` (`metavar="SLUG"`), and `--json` (`action="store_true"`), plus parseable examples (`clutch doc status`, `clutch doc status --json`, `clutch doc status --workspace ./workspace --project demo`).
  - In `main()`: extend the early no-config/no-lock `if args.verb == "doc":` branch to handle `args.doc_verb == "status"`: resolve `workspace = args.workspace or default_workspace_dir(env)` (resolved relative to `repo` when relative), call `status_report(...)`, print JSON when `--json` else concise human-readable lines (or `doc status: none` when empty), return `0`, or `_fail("doc status", str(exc))` (exit `2`) on `(DocsetError, WorkspaceError)`.
  - Edits in `clutch/__main__.py` stay confined to the `doc` parser block and the `args.verb == "doc"` dispatch block so concurrent tickets (`service-tailscale-http-viewer`, `training-gdrive-backup`, `index-parquet-vss-sidecar`) merge cleanly in either order.
  - Never name `dev.py` in `clutch/__main__.py`.
- Command documentation updates (strictly additive so concurrent tickets touching these docs merge cleanly in either order; do not hand-edit `clutch:meta` headers):
  - `clutch/docs/host-running.md`: add a `| `doc status` | Yes | ... |` row to the verb table right after `doc facets` (no `dev.py` mentions).
  - `README.md`: mention `uv run clutch doc status` alongside `uv run clutch doc facets` above `## Developing clutch`.
  - `docs/how-clutch-works.md`: add a `| `doc status [PATH ...] [--workspace DIR] [--project SLUG] [--json]` | no | ... |` row in section `2.1 Verbs`, and extend section `15. Documents` to describe `clutch.docset/1.0`, `clutch/docs_agent/docset.py`, heading-slug section hashing, derived states (`current`, `stale`, `diverged`, `stale+diverged`, `missing`), Stage 0 render artifacts, stratified scopes, and `clutch doc status`.
- `tests/unit/test_docset_manifest.py` (new unit test file; `tmp_path` and in-memory fakes only; zero repo file reads, zero subprocesses, zero sockets):
  - Tests `slugify_heading` and `hash_markdown_sections` (ATX headings, ignored fenced code blocks with ` ``` ` and `~~~`, duplicate heading disambiguation, headingless Markdown returning `{}`).
  - Tests strict writer (`dump_docset` / `write_docset`) vs. tolerant reader (`parse_docset` / `load_docset`): exact `clutch.docset/1.0` round-trip, tolerant reader accepting `clutch.docset/1.1` with extra additive keys, refusal on unknown major `clutch.docset/2.0`, strict writer refusing unknown keys, invalid facet tags, invalid theme+markdown render, unsafe paths (`..`, absolute, backslash, NUL), duplicate derived/artifact paths, invalid `sha256` format, and invalid sample bounds (`len(selected) > max_count` or `len(selected) > population_count`).
  - Tests `docset_status` across all 5 derived states (`current`, `stale`, `diverged`, `stale+diverged`, `missing`), stale section reporting (changed and removed sections), `ensure_can_derive` refusing `diverged` and `stale+diverged` with paved road unless `discard_edits=True`, missing canonical file refusal, and Stage 0 `render_artifacts` states (`current`, `drifted`, `missing`).
  - Tests `select_stratified_sample` deterministic edge-case selection (max density, min density, median, bounded `max_count`, lexical tie-break, `max_count < 1` refusal).
  - Tests `discover_docsets` and `clutch.__main__.main(["doc", "status", ...], cwd=tmp_path, env=...)` across single-repo `<cwd>/docs/`, explicit docset paths, and multi-project `<workspace>/workspace.yaml` with registered `<project>/docs/` + `<workspace>/docs/`, `--project` filtering, `CLUTCH_WORKSPACE` fallback, empty `doc status: none` output, `--json` output, and exit-2 refusals on invalid manifest / unknown `--project` / `--project` without workspace.

Out:
- Isolated scratch execution and evidence recording (`isolated-readonly-call`).
- Document review runner, panel combiners, and systemic finding rollup (`doc-review-runner`).
- Document derive, fold-back, and apply surfaces (`doc-derive-fidelity`, `doc-fold-apply`).
- Markdown-to-HTML/PDF rendering and `documents` workspace config (`doc-render`).
- Headless/interactive drafting (`doc-draft`) and moving repo plans into docsets (`plans-into-docsets`).
- MCP `clutch_doc_*` tools (`mcp-doc-tools`).
- Modifying `clutch/index.py`, `clutch/backup.py`, `clutch/driver.py`, `clutch/service.py`, `clutch/httpviewer.py`, `clutch/box.py`, `clutch/workspace.py`, `clutch/docs_agent/facets.py`, `clutch/help.py`, `test-gate.toml`, `tests/integration/conftest.py`, or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/docs_agent/docset.py
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_docset_manifest.py

## Acceptance criteria
1. `clutch/docs_agent/docset.py` implements `clutch.docset/1.0` with a strict writer (`dump_docset`/`write_docset` refusing unknown keys, invalid schema versions, unsafe paths, unknown facet tags, invalid `sha256:<64 hex>` render artifact hashes, and out-of-bounds sample groups rather than silently accepting them) and a tolerant reader (`parse_docset`/`load_docset` accepting `clutch.docset/1.x` with additive extra keys while refusing `clutch.docset/2.0` or malformed YAML with `DocsetError`), and `hash_markdown_sections` hashes ATX heading sections while ignoring fenced code blocks and disambiguating duplicate slugs (never dropping or overwriting duplicate headings), checked by `./dev.py test tests/unit/test_docset_manifest.py`.
2. `docset_status` mechanically classifies every derived document into `DERIVED_STATES` (`current`, `stale`, `diverged`, `stale+diverged`, `missing`) with exact `stale_sections`, classifies Stage 0 `render_artifacts` into `ARTIFACT_STATES` (`current`, `drifted`, `missing`), refuses a missing canonical document with `DocsetError`, `ensure_can_derive` refuses `diverged` and `stale+diverged` with a paved road naming `clutch doc fold` and `--discard-edits` unless `discard_edits=True`, and `select_stratified_sample` deterministically selects bounded edge-case siblings (`len(selected) <= max_count`, refusing `max_count < 1`), checked by `./dev.py test tests/unit/test_docset_manifest.py`.
3. `discover_docsets` and `clutch doc status [PATH ...] [--workspace DIR] [--project SLUG] [--json]` discover `docset.yaml` manifests across registered active `<project>/docs/` and `<workspace>/docs/` (via `--workspace` or `CLUTCH_WORKSPACE`) as well as single-repo `<cwd>/docs/` and explicit paths without requiring `config.yaml` or a lock, exit `0` on success (including `doc status: none` when none exist) and `2` with a paved road on invalid manifests or unknown workspace/project filters, and unit branch coverage of `clutch/docs_agent/docset.py` is at least 90% under `tmp_path` tests alone without lowering any threshold in `test-gate.toml`, checked by `./dev.py test tests/unit/test_docset_manifest.py --cov=clutch.docs_agent.docset --cov-branch --cov-fail-under=90`.
4. `clutch doc status` is registered under the `doc` command group in `clutch/__main__.py` via `_command` with help and parseable examples, stays synchronized with `clutch/docs/host-running.md`, `README.md`, `docs/how-clutch-works.md` (`2.1 Verbs` and `15. Documents`), and help-link tests, and introduces zero `dev.py` references under `clutch/`, checked by `./dev.py test tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_docset_manifest.py --cov=clutch.docs_agent.docset --cov-branch --cov-fail-under=90
./dev.py test tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py
./dev.py test tests/integration/test_help.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Strict writer accepts unknown fields, unsafe paths (`..`, absolute, backslash, NUL), invalid `sha256` format, unknown facet tags, or out-of-bounds sample groups, or tolerant reader rejects `clutch.docset/1.x` additive fields or accepts `clutch.docset/2.0`.
- `hash_markdown_sections` parses headings inside fenced code blocks or silently drops duplicate heading slugs.
- `docset_status` misclassifies any of `current`, `stale`, `diverged`, `stale+diverged`, `missing` (or render artifact `current`, `drifted`, `missing`), or `ensure_can_derive` allows overwriting a diverged file without `discard_edits=True`.
- `clutch doc status` requires `config.yaml` or a lock, fails to discover `<project>/docs/` and `<workspace>/docs/` from `workspace.yaml`, or leaves `clutch/docs/host-running.md`, `README.md`, or `docs/how-clutch-works.md` out of sync.
- Unit branch coverage of `clutch/docs_agent/docset.py` drops below 90%, `tests/unit/test_docset_manifest.py` reads repo files or starts a process, any file under `clutch/` mentions `dev.py`, or any file outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m
