---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- doc-facet-registry
- docset-manifest
- context-suggest
- doc-review-runner

## Context
- docs/document-agent/plan.md#3. Surfaces and isolation
- docs/document-agent/plan.md#6. Guided drafting: from chat to a plan
- clutch/docs_agent/facets.py::resolve_selection
- clutch/docs_agent/docset.py::hash_markdown_sections
- clutch/docs_agent/docset.py::write_docset
- clutch/specs/__init__.py::ENGINE_LLM_SURFACES
- clutch/specs/__init__.py::load_spec
- clutch/driver.py::LlmStage
- clutch/driver.py::Driver
- clutch/llm.py::IsolatedInput
- clutch/index.py::query
- clutch/ask.py
- clutch/observe.py::STEP_NAMES
- clutch/help.py
- clutch/ui/app.js
- docs/how-clutch-works.md#15. Documents

## On-demand
- clutch/__main__.py
- clutch/mcp.py
- vscode-clutchwork/extension.js
- README.md
- clutch/docs/host-running.md
- tests/integration/test_closed_sets.py
- tests/integration/test_ask.py
- tests/unit/test_mcp_tools.py

## Goal / Why
Deliver release `0.9.0` roadmap row 84 (`doc-draft`): add headless document drafting over the isolated `doc_draft` LLM surface (`clutch/specs/doc/draft.md`, `clutch/docs_agent/draft.py`, and `clutch doc draft --from <file|glob|topic>... --out <dir>`) that resolves source files, globs, and `--from <topic>` queries through the project index (`clutch/index.py::query`), enforces required Type-facet sections and `## Open decisions` reply gates, writes the canonical Markdown and `clutch.docset/1.0` `docset.yaml`, and add the interactive `clutch prompt doc-plan [files...]` operator prompt (`clutch/specs/ask/doc-plan.md`).

Without this ticket, operators have neither a headless `clutch doc draft` workflow to turn loose notes or indexed repository topics into a validated doc set nor an interactive `clutch prompt doc-plan` session that walks through the Plan Type sections one question at a time and hands off to `clutch doc draft`.

## Boundary contract
### Document draft surface and spec resolution
- disposition: extend
- owner: clutch/specs/__init__.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- consumers: clutch/docs_agent/draft.py, clutch/providers.py, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js
- observable change: add `"doc_draft"` to `ENGINE_LLM_SURFACES` and `"doc_draft": "doc/draft.md"` to `SURFACE_SPEC_PATHS` in `clutch/specs/__init__.py`; add `clutch/specs/doc/draft.md` (`llm_surface: doc_draft`, `tier: high`, `effort: high`, `version: "1.0"`); add `"doc_draft": "Doc draft"` to `clutch/observe.py::STEP_NAMES`; add `_add("step", {"doc_draft": "Drafts a canonical Markdown document from declared sources."}, "15. Documents")` to `clutch/help.py`; add `doc_draft_start`, `doc_draft_ok`, and `doc_draft_failed` to `vscode-clutchwork/extension.js` `icons` using codicon `new-file`; add `doc_draft` SVG path to the `shapes` map in `clutch/ui/app.js` alongside `doc_review` so `stepIcons` populates `doc_draft_start`, `doc_draft_ok`, and `doc_draft_failed`.
- compatibility: existing surfaces keep their spec resolution, step names, help topics, and icons unchanged; `clutch/providers.py::spec_version("doc_draft")` works automatically via `spec_relpath` from `doc-review-runner`.
- acceptance: `lint_spec` accepts `clutch/specs/doc/draft.md`, `spec_relpath("doc_draft") == "doc/draft.md"`, `spec_version("doc_draft") == "1.0"`, and `test_step_names_cover_surfaces.py`, `test_step_icons.py`, `test_mcp_app_dashboard.py`, `test_help.py`, and `test_closed_sets.py` pass.
- tests: new unit and integration tests in `tests/unit/test_doc_draft.py` and `tests/integration/test_doc_draft.py`, updated closed-set pin in `tests/integration/test_closed_sets.py`, and existing parity tests passing unchanged (`tests/unit/test_step_names_cover_surfaces.py` checks `ENGINE_LLM_SURFACES <= STEP_NAMES.keys()`, `tests/unit/test_help.py` and `tests/integration/test_help.py` derive expected steps from `STEP_KINDS` and `TOPICS`, `tests/integration/test_step_icons.py` and `tests/integration/test_mcp_app_dashboard.py` derive icons from `STEP_KINDS`, and `tests/unit/test_specs.py` checks only its named core specs).
- post-merge source of truth: clutch/specs/__init__.py, clutch/specs/doc/draft.md, clutch/observe.py, clutch/help.py, vscode-clutchwork/extension.js, clutch/ui/app.js

### Headless document drafting engine
- disposition: create
- owner: clutch/docs_agent/draft.py
- consumers: clutch/__main__.py (`clutch doc draft`), upcoming `mcp-doc-tools` (row 245)
- closest existing: `clutch/docs_agent/facets.py` (facet lookup/validation only), `clutch/docs_agent/docset.py` (manifest read/write and section hashing only), `clutch/index.py::query` (read-only index search only), `clutch/docs_agent/review.py` (review lens orchestration only)
- earning reason: owns headless source/topic resolution, isolated `doc_draft` stage execution through `Driver.run`, required-section and `## Open decisions` reply gates, and canonical Markdown + `docset.yaml` emission consumed by CLI and upcoming MCP document tools.
- observable change: add `clutch/docs_agent/draft.py` exporting `DocDraftError`, `TYPE_REQUIRED_SECTIONS`, `DraftReply`, `DraftResult`, `check_required_sections`, `resolve_sources`, and `draft_document`.
- compatibility: additive module in `clutch/docs_agent/`.
- acceptance: `draft_document` resolves trigger `"create"` + `(type, audience, tone)` via `resolve_selection`, stages only declared file/glob/index-topic inputs and optional tone examples as `IsolatedInput` entries (never conduct files), runs `Driver.run` with `isolated=True`, enforces `check_required_sections` and `## Open decisions` via `LlmStage.review` (triggering re-prompts on failure), and writes `<canonical>` and `clutch.docset/1.0` `docset.yaml` via `write_docset` without overwriting existing files unless `overwrite=True`.
- tests: unit tests in `tests/unit/test_doc_draft.py` (using `tmp_path` and fakes) and integration tests in `tests/integration/test_doc_draft.py`.
- post-merge source of truth: clutch/docs_agent/draft.py

### Document draft CLI subcommand
- disposition: extend
- owner: clutch/__main__.py
- consumers: operators, `clutch prompt doc-plan`, CLI help and docs
- observable change: add `clutch doc draft --out DIR --from SOURCE [SOURCE ...] [--type TYPE] [--audience AUDIENCE] [--tone TONE] [--examples PATH ...] [--canonical NAME] [--overwrite] [--json]` under the `doc` command group, keeping `doc facets` and `doc status` config-free while routing `doc draft` through loaded host config, `Driver`, and `IndexCreator` without taking the writer lock; update `doc` group help, `README.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md`.
- compatibility: `clutch doc facets` and `clutch doc status` keep their exact config-free behavior and exit codes.
- acceptance: `clutch doc draft` parses and validates options, exits 0 printing the created docset path (or JSON with `--json`) on success, exits 2 with a paved road on invalid facets, missing sources, unreadable/missing index for a topic query, or existing target without `--overwrite`, and `test_main_help.py` passes.
- tests: unit tests in `tests/unit/test_doc_draft.py`, integration tests in `tests/integration/test_doc_draft.py`, and existing `tests/unit/test_main_help.py`.
- post-merge source of truth: clutch/__main__.py

### Interactive `doc-plan` operator prompt
- disposition: extend
- owner: clutch/ask.py, clutch/specs/ask/doc-plan.md, clutch/mcp.py, clutch/__main__.py
- consumers: `clutch prompt doc-plan [files...]`, `clutch prompt list`, `clutch_prompt` MCP tool, MCP `prompts/list` and `prompts/get`, `clutch/observe.py::prompt_pick`, and `vscode-clutchwork/extension.js` (line 412)
- observable change: add `clutch/specs/ask/doc-plan.md`; add `"doc-plan"` to `clutch/ask.py::KINDS`, `DESCRIPTIONS`, and `TAKES` (`"files"`); update `ask.render` and `ask.resolve_prompt` to accept zero or more file paths for `"doc-plan"` (without ticket-stem validation) and substitute `${facet}` (`clutch/specs/doc/facets/type/plan.md`) and `${files}`; update `clutch/mcp.py` `prompts/list` and `prompts/get` to advertise and accept optional `files` for `TAKES[kind] == "files"`; update `clutch/__main__.py` prompt subcommand example for `takes == "files"`.
- compatibility: all existing prompt kinds (`diagnose`, `running`, `review`, `box`, `drafts`, `drain-loop`, `plan-ticket-drain`, `plan-ticket-serve`, `author`, `roadmap`, `vibe`, `fold`, and `host`) keep their exact arguments and rendering; `clutch/ask.py::_host_file` keeps `takes` restricted to `none | stem` for host-authored prompt files; `clutch/observe.py::prompt_pick` forwards `entry["takes"]` unchanged; `vscode-clutchwork/extension.js` only prompts for `takes === 'stem'` or `'box'` and invokes `choice.argv` directly for `'files'` (no extension picker edit needed).
- acceptance: `clutch prompt doc-plan` and `clutch prompt doc-plan notes.md extra.md` exit 0 embedding the `type/plan` facet, supplied files, one-question-at-a-time open-question guidance, and `clutch doc draft` handoff; MCP `prompts/list` and `prompts/get` expose `"doc-plan"` with optional `files`; `test_mcp_tools.py`, `test_ask.py`, `test_ask_host_prompts.py`, `test_observe_prompt_pick.py`, `test_main_help.py`, and `test_mcp_read_server.py` pass.
- tests: unit tests in `tests/unit/test_doc_draft.py`, integration tests in `tests/integration/test_doc_draft.py`, updated literal catalog/exclusion pins in `tests/unit/test_mcp_tools.py` and `tests/integration/test_ask.py`, and existing dynamic parity tests passing unchanged (`tests/unit/test_ask_host_prompts.py` asserts `set(ask.DESCRIPTIONS) == set(ask.TAKES) == set(ask.KINDS)`, `tests/unit/test_observe_prompt_pick.py` derives labels/details from `ask.KINDS`, `tests/unit/test_main_help.py` derives prompt subcommands from `ask.KINDS`, and `tests/integration/test_mcp_read_server.py` derives prompt names dynamically from `(root / "clutch/specs/ask").glob("*.md")`).
- post-merge source of truth: clutch/ask.py, clutch/specs/ask/doc-plan.md, clutch/mcp.py

## Scope in / Scope out
### Scope in
- Retry note: attempt 1 already passed all 121 verification tests; the retry branch keeps its implementation intact and fixes only `clutch/ui/app.js` and `clutch/docs/host-running.md`.
- `clutch/specs/__init__.py`: add `"doc_draft"` to `ENGINE_LLM_SURFACES` and `"doc_draft": "doc/draft.md"` to `SURFACE_SPEC_PATHS`.
- `clutch/specs/doc/draft.md`: create the `doc_draft` prompt spec (`llm_surface: doc_draft`, `tier: high`, `effort: high`, `version: "1.0"`, sections `Role`, `Task`, `Inputs`, `Output format`, `On-failure`, data blocks `trigger_instructions`, `facets`, `inputs_manifest`, `retry_findings`, and the JSON first-character instruction). Output JSON object has `markdown` (non-blank string), `open_questions` (list of non-blank strings), and `summary` (non-blank string). Instructs the model to follow every required section of the Type facet in order and place anything the sources leave open into `## Open decisions` rather than inventing answers.
- `clutch/observe.py`: add `"doc_draft": "Doc draft"` to `STEP_NAMES`.
- `clutch/help.py`: add `_add("step", {"doc_draft": "Drafts a canonical Markdown document from declared sources."}, "15. Documents")` resolving to `docs/how-clutch-works.md#15-documents`.
- `vscode-clutchwork/extension.js`: add `doc_draft_start`, `doc_draft_ok`, and `doc_draft_failed` to `icons` using codicon `new-file`.
- `clutch/ui/app.js`: add `doc_draft` to the `shapes` map alongside `doc_review` so `stepIcons` populates `doc_draft_start`, `doc_draft_ok`, and `doc_draft_failed`.
- `clutch/docs_agent/draft.py`:
  - `DocDraftError(ValueError)` with actionable paved-road messages.
  - `TYPE_REQUIRED_SECTIONS: dict[str, tuple[str, ...]]` mapping `"plan"` to `("Status", "Current state", "Target design", "Ticket breakdown", "Risks", "Open decisions")` and declaring required sections (or empty tuple for flexible types that still require at least one `#` title and one `##` section) for registered Type tags.
  - `DraftReply(FrozenModel)`: `markdown: NonBlank`, `open_questions: list[NonBlank] = Field(default_factory=list)`, `summary: NonBlank`.
  - `DraftResult(FrozenModel)`: `docset_dir: str`, `canonical_path: str`, `manifest_path: str`, `facets: dict[str, str]`, `sections: dict[str, str]`, `open_questions: list[str]`, `summary: str`, `sources: list[str]`, `topic_hits: list[dict]`.
  - `check_required_sections(markdown: str, type_tag: str, *, open_questions: Sequence[str] = (), required_sections: Sequence[str] | None = None) -> list[Finding]`: extracts ATX `##` headings outside fenced code blocks, matches required headings by `slugify_heading` in exact relative order (failing with code `"doc_sections"` when any required section is missing or out of order, or when a flexible type lacks a `#` title or any `##` section), and requires `## Open decisions` (slug `open-decisions`) whenever `open_questions` is non-empty (failing with code `"doc_open_decisions"`).
  - `resolve_sources(...)`: async helper taking `from_items: Sequence[str]`, `cwd: Path`, `fs`, plus optional `config`, `root`, `exec_`, `env`, `creator`, `connect`, `query_fn` (injectable seam defaulting to `clutch.index.query`), `topic_limit: int = 10`, and `example_paths: Sequence[Path] = ()`.
    - Refuses empty `from_items` with `DocDraftError`.
    - For each item in `from_items`:
      - If the item contains glob metacharacters (`*`, `?`, `[`), expands matches relative to `cwd` (deterministic sorted order), refusing empty globs with `DocDraftError`.
      - Else if `(cwd / item)` exists as a file, includes that file.
      - Else treats the item as a topic query:
        - If `config is None` or `root is None`, raises `DocDraftError` with a clear paved road (telling the caller to supply loaded host `config` and repository `root` for topic queries, or pass an existing file path or glob instead).
        - Calls `query_fn(config, root, item, fs=fs, exec_=exec_, env=env, creator=creator, limit=topic_limit)` and passes `connect=connect` only when `connect is not None` (omitting `connect` when `connect is None` so `clutch/index.py::query`'s default `connect=duckdb.connect` applies).
        - Refuses `"no_index"`, `"index_unreadable"`, `"fulltext_unavailable"`, `"invalid_input"`, or `"no_match"` with `DocDraftError` carrying a paved road (naming `clutch index build` when the index is missing/unreadable); on `"found"`, collects unique hit paths from `result.hits` (skipping conduct files matching `CONDUCT_FILE_BASENAMES` and missing files) and records `topic_hits` metadata (`topic`, `selector`, `path`, `kind`, `purpose`, `score`).
    - Rejects conduct files (basenames in `CONDUCT_FILE_BASENAMES`) passed explicitly as `--from` or `--examples` with `DocDraftError`, reads all resolved files via `fs.read_bytes` (refusing unreadable or non-UTF-8 files with `DocDraftError`), and builds `IsolatedInput` entries under `sources/<rel_path>` (and `sources/topic-hits.json` when topic hits were resolved) plus `examples/<rel_path>` for tone examples.
  - `draft_document(...)`: async orchestrator taking `driver: Driver`, `out_dir: Path`, `from_items: Sequence[str]`, `cwd: Path`, `fs`, plus `type_tag: str = "plan"`, `audience_tag: str = "developer"`, `tone_tag: str = "default"`, `example_paths: Sequence[Path] = ()`, `canonical_name: str | None = None`, `overwrite: bool = False`, `config=None`, `root: Path | None = None`, `exec_=None`, `env=None`, `creator=None`, `connect=None`, `query_fn=None`, `specs_dir: Path | None = None`, `doc_specs_dir: Path | None = None`, `tier: AgentTier = "high"`, `effort: AgentEffort = "high"`, `stuck_budget: float = 600.0`, `subject: str | None = None`.
    - Validates `out_dir` overwrite safety before calling the model: refuses if `out_dir / "docset.yaml"` or `out_dir / canonical_name` already exists and `overwrite=False`.
    - Resolves trigger `"create"` and `{"type": type_tag, "audience": audience_tag, "tone": tone_tag}` via `resolve_selection("create", ..., specs_dir=doc_specs_dir)` (converting `FacetError` to `DocDraftError`).
    - Resolves `sources`, `topic_hits`, and `isolated_inputs` via `resolve_sources`.
    - Loads `clutch/specs/doc/draft.md` (via `specs_dir` when provided, else `SPECS_DIR / "doc" / "draft.md"`), builds `LlmStage(surface="doc_draft", emits=DraftReply, isolated=True, gates=[], render=..., review=...)` whose `review` runs `check_required_sections`, and invokes `driver.run(..., isolated_inputs=isolated_inputs)`.
    - Raises `DocDraftError` with a paved road if `result.outcome != "ok"` or `result.artifact is None`.
    - Writes `out_dir / canonical_name` (default `f"{type_tag}.md"`) and `out_dir / "docset.yaml"` (`schema: clutch.docset/1.0`, `canonical: {path, facets, sections}`, `derived: []`) via `atomic_write` / `write_docset` and `hash_markdown_sections`, and returns `DraftResult`.
- `clutch/specs/ask/doc-plan.md`: create the interactive plan-drafting prompt template using `${facet}` and `${files}`, instructing the chat agent to read any supplied source files, walk the operator through the Plan Type's sections one question at a time for anything left open, never invent answers (recording unresolved items in `## Open decisions`), and finish by writing the doc set via `clutch doc draft`.
- `clutch/ask.py`: add `"doc-plan"` to `KINDS`, `DESCRIPTIONS`, and `TAKES` (`"files"`); in `render`, handle `kind == "doc-plan"` (reading `type/plan.md` and `ask/doc-plan.md` through an optional `specs_dir` or `SPECS_DIR` seam, formatting `files` as bullet lines or `"(none supplied)"`); in `resolve_prompt`, handle `TAKES[kind] == "files"` by passing `stems` directly to `render` with zero or more paths and no ticket-stem check.
- `clutch/mcp.py`: in `prompts/list`, emit `{"name": "files", "required": False}` when `ask.TAKES[kind] == "files"`; in `prompts/get`, allow optional `files` argument (string split on whitespace/commas or list of strings, defaulting to `[]`) when `takes == "files"`.
- `clutch/__main__.py`:
  - Update the `doc` group description and epilog to list `draft` alongside `facets` and `status`.
  - Add `doc draft` via `_command` with `--out` (required `Path`), `--from` (`dest="sources"`, `nargs="+"`, required), `--type` (default `"plan"`), `--audience` (default `"developer"`), `--tone` (default `"default"`), `--examples` (`nargs="*"`, `type=Path`, default `()`), `--canonical` (default `None`), `--overwrite` (`action="store_true"`), and `--json` (`action="store_true"`).
  - Keep `doc facets` and `doc status` before config load; route `doc draft` through `handlers["doc"]` after config load, constructing `Driver` from `build_control(checkout).providers` + `_preflighted_llm` (closing `session` in `finally`), calling `draft_document` without taking the writer lock, printing JSON when `--json` else `doc draft: <docset_dir>/<canonical_path>` and open questions count, returning 0 on success and 2 via `_fail("doc draft", ...)` on `DocDraftError`.
  - Update the `prompt` subcommand loop so `ask.TAKES[kind] == "files"` builds a valid example (`clutch prompt doc-plan`).
- `README.md`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`: document `clutch doc draft` and `clutch prompt doc-plan [files...]` in `README.md` and `docs/how-clutch-works.md` (`## 2.1 Verbs` and `## 15. Documents`). In `clutch/docs/host-running.md`, add only `doc draft` as a verb-table row key and mention `doc-plan [files...]` inside the existing `prompt` row's description (never as a separate row key, because `tests/unit/test_host_running.py::test_verb_table_matches_parser` requires each row key to be 1–2 tokens matching parser choices).
- `tests/integration/test_closed_sets.py`: add `"doc_draft"` to the expected `specs.ENGINE_LLM_SURFACES` set.
- `tests/integration/test_ask.py`: add `"doc-plan"` to the non-stem exclusion set in `test_each_kind_renders_stem_ticket_and_state_dir`.
- `tests/unit/test_mcp_tools.py`: add `"doc-plan"` (with `[{"name": "repo", "required": False}, {"name": "files", "required": False}]`) to `test_prompt_argument_catalog`.
- The other existing tests in `## Verification` (`tests/unit/test_specs.py`, `tests/unit/test_step_names_cover_surfaces.py`, `tests/unit/test_help.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_ask_host_prompts.py`, `tests/unit/test_observe_prompt_pick.py`, `tests/integration/test_step_icons.py`, `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_help.py`, `tests/integration/test_mcp_read_server.py`) are not edited and pass unchanged because they derive expected sets dynamically from `ENGINE_LLM_SURFACES`, `STEP_NAMES`, `STEP_KINDS`, `TOPICS`, `ask.KINDS`, parser choices, and `clutch/specs/ask/*.md`.
- `tests/unit/test_doc_draft.py` and `tests/integration/test_doc_draft.py`: new unit and integration test modules. `tests/unit/test_doc_draft.py` includes `test_resolve_sources_omits_connect_when_none` (fake `query_fn` asserting `connect` is omitted from kwargs when `connect=None` and forwarded when supplied) and `test_resolve_sources_topic_requires_config_and_root` (asserting `DocDraftError` with a paved road when a topic item is resolved with `config=None` or `root=None`).

### Scope out
- `doc_derive` and fidelity gating — owned by `doc-derive-fidelity` (row 81).
- `doc_fold`, `clutch doc apply`, and `derive --stale` — owned by `doc-fold-apply` (row 82).
- `clutch doc render` and `documents:` workspace config — owned by `doc-render` (row 83).
- `clutch_doc_*` MCP tools and dashboard UI controls — owned by `mcp-doc-tools` (row 245); do not add new MCP tools or VS Code menu items here.
- Moving existing `docs/*-plan.md` files into doc sets — owned by `plans-into-docsets` (row 86).
- Parquet/VSS sidecar index refactor — owned by `index-parquet-vss-sidecar` (row 228).

## Scope fence
- clutch/specs/__init__.py
- clutch/specs/doc/draft.md
- clutch/specs/ask/doc-plan.md
- clutch/docs_agent/draft.py
- clutch/ask.py
- clutch/observe.py
- clutch/help.py
- clutch/mcp.py
- clutch/__main__.py
- vscode-clutchwork/extension.js
- clutch/ui/app.js
- README.md
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- tests/integration/test_closed_sets.py
- tests/integration/test_ask.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_doc_draft.py
- tests/integration/test_doc_draft.py

## Acceptance criteria
1. `clutch/specs/doc/draft.md` exists, declares `llm_surface: doc_draft`, `tier: high`, `effort: high`, `version: "1.0"`, and passes `lint_spec` and `load_spec` with `ENGINE_LLM_SURFACES` containing `"doc_draft"`, `spec_relpath("doc_draft") == "doc/draft.md"`, and `spec_version("doc_draft") == "1.0"` (not raising `FileNotFoundError` for `doc_draft.md`), checked by `./dev.py test tests/unit/test_doc_draft.py tests/integration/test_doc_draft.py tests/integration/test_closed_sets.py`.
2. `"doc_draft"` is present in `clutch/observe.py::STEP_NAMES`, `clutch/help.py` step topics (resolving cleanly against `docs/how-clutch-works.md#15-documents`), `vscode-clutchwork/extension.js` `icons` with a distinct codicon, and `clutch/ui/app.js` `shapes` alongside `doc_review` so `stepIcons` populates `doc_draft_start`, `doc_draft_ok`, and `doc_draft_failed`, checked by `./dev.py test tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/integration/test_step_icons.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_help.py`.
3. `clutch/docs_agent/draft.py::check_required_sections` rejects a `"plan"` draft missing a required heading or presenting required headings out of order (`doc_sections`), rejects a draft with non-empty `open_questions` lacking `## Open decisions` (`doc_open_decisions`), ignores headings inside fenced code blocks, and returns `[]` for a valid ordered draft (not passing on missing/swapped headings), checked by `./dev.py test tests/unit/test_doc_draft.py`.
4. `clutch/docs_agent/draft.py::resolve_sources` and `draft_document` support (a) explicit files and globs under `cwd`, (b) `--from <topic>` querying the project index via `query_fn` / `clutch/index.py::query` — omitting `connect` from `query_fn` kwargs when `connect is None` (so `clutch/index.py::query`'s default `duckdb.connect` applies), raising `DocDraftError` with a paved road when `config is None` or `root is None` for a topic item, staging matched files plus `sources/topic-hits.json`, and refusing `no_index`, `index_unreadable`, and `no_match` with a paved road — (c) rejecting conduct files (`CLAUDE.md`, `AGENTS.md`) and empty `--from`, (d) executing `Driver.run` with `isolated=True` and re-prompting when `check_required_sections` fails before accepting the repaired reply, and (e) writing `<canonical>` and a valid `clutch.docset/1.0` `docset.yaml` (refusing to overwrite existing files unless `overwrite=True`), checked by `./dev.py test tests/unit/test_doc_draft.py tests/integration/test_doc_draft.py` (including `test_resolve_sources_omits_connect_when_none` and `test_resolve_sources_topic_requires_config_and_root`).
5. `clutch doc draft` CLI parses `--out`, `--from`, `--type`, `--audience`, `--tone`, `--examples`, `--canonical`, `--overwrite`, and `--json`, returns 0 printing the created path (or valid JSON with `--json`) when `draft_document` succeeds, returns 2 with an actionable message on `DocDraftError` (invalid facet, missing source, existing target without `--overwrite`, or missing index for topic), leaves `clutch doc facets` and `clutch doc status` working without `config.yaml`, and passes CLI help validation, checked by `./dev.py test tests/unit/test_doc_draft.py tests/unit/test_main_help.py tests/integration/test_doc_draft.py`.
6. `clutch prompt doc-plan` renders `clutch/specs/ask/doc-plan.md` embedding `clutch/specs/doc/facets/type/plan.md`, accepts zero or more file path operands (without rejecting non-kebab file paths as invalid ticket stems), instructs one-question-at-a-time drafting into `## Open decisions` and handoff via `clutch doc draft`, and is exposed by MCP `prompts/list` and `prompts/get` with optional `files` argument, checked by `./dev.py test tests/unit/test_doc_draft.py tests/unit/test_mcp_tools.py tests/unit/test_ask_host_prompts.py tests/unit/test_observe_prompt_pick.py tests/integration/test_doc_draft.py tests/integration/test_ask.py tests/integration/test_mcp_read_server.py`.
7. `tests/unit/test_doc_draft.py` reads and writes disk only under `tmp_path` (no repo-file reads, subprocesses, or network calls) and exercises all added lines in `clutch/docs_agent/draft.py`, `clutch/ask.py`, `clutch/mcp.py`, `clutch/__main__.py`, and `clutch/specs/__init__.py` through injected seams (`specs_dir`, `doc_specs_dir`, `fs`, `query_fn`, `driver`) so existing coverage floors pass without editing `test-gate.toml`; `README.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md` (`## 2.1 Verbs` and `## 15. Documents`) document `clutch doc draft` and `clutch prompt doc-plan`, with `clutch/docs/host-running.md` adding only `doc draft` as a verb-table row key and mentioning `doc-plan [files...]` inside the existing `prompt` row's description (never as a separate row key), checked by `./dev.py test tests/unit/test_doc_draft.py tests/unit/test_host_running.py tests/integration/test_doc_draft.py`.

## Verification
```
./dev.py test tests/unit/test_doc_draft.py tests/unit/test_specs.py tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_mcp_tools.py tests/unit/test_ask_host_prompts.py tests/unit/test_observe_prompt_pick.py tests/integration/test_doc_draft.py tests/integration/test_closed_sets.py tests/integration/test_step_icons.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_help.py tests/integration/test_ask.py tests/integration/test_mcp_read_server.py
```

## Definition of rejected
- `draft_document` runs `doc_draft` without `isolated=True`, stages conduct files (`CLAUDE.md` / `AGENTS.md`) into `isolated_inputs`, or overwrites an existing canonical file or `docset.yaml` when `overwrite=False`.
- `doc_draft` accepts a draft missing required Type-facet sections, ordering them wrongly, or omitting `## Open decisions` when `open_questions` is non-empty.
- `--from <topic>` silently produces an empty draft when the index is missing, unreadable, or has no matches instead of refusing with a paved road.
- `clutch doc facets` or `clutch doc status` begins requiring `config.yaml`, or `clutch prompt doc-plan` rejects valid file paths with ticket-stem validation.
- Any new unit test under `tests/unit/` reads a tracked repository file instead of `tmp_path`/fakes, or any new test is added to one of the 7 hot test files.

## Time budget
- expected: 18m
- stuck: 36m
