---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- doc-facet-registry

## Context
- docs/document-agent/plan.md#8. Render
- docs/document-agent/plan.md#9. Config
- docs/document-agent/plan.md#Where each piece lives
- docs/document-agent/theme/light.css
- docs/document-agent/theme/dark.css
- clutch/docs_agent/facets.py::FACET_TAGS
- clutch/workspace.py
- clutch/seams.py::ExecutableNotFound
- clutch/seams.py::ProcessExec
- clutch/seams.py::SubprocessExec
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
Deliver release `0.9.0` roadmap row 83 (`doc-render`): implement pure-Python Markdown-to-HTML rendering with embedded light/dark and host themes, Markdown passthrough, PDF rendering through a host-configured argv over the `ProcessExec` seam and optional host-command lock, the `documents` configuration block in `<workspace>/workspace.yaml`, and the `clutch doc render` CLI subcommand.

Today `clutch/docs_agent/` only ships the trigger and facet registry (`facets.py`), `workspace.yaml` has no `documents` block for `facets_dir`, `review`, or `render.pdf`, and there is no shipped theme CSS or `clutch doc render` verb. Implementing pure-Python stdlib rendering in `clutch/docs_agent/render.py` (with zero new external PyPI dependencies so offline worktrees and Check never require package installation) gives operators and downstream `mcp-doc-tools` a deterministic, self-contained rendering pipeline across `markdown`, `html`, and `pdf`.

## Boundary contract
### Workspace `documents` configuration (`clutch/workspace.py`)
- disposition: extend
- owner: clutch/workspace.py
- consumers: `clutch/docs_agent/render.py`, `clutch/__main__.py`, upcoming `doc-review-runner` / `doc-draft` / `mcp-doc-tools`, and `tests/unit/test_workspace_store.py`
- observable change: Add `DocumentsReviewConfig` (`panel: int = 3`, `diverse: bool = False`), `DocumentsRenderConfig` (`pdf: list[str] | None = None`), and `DocumentsConfig` (`facets_dir: str | None = None`, `review: DocumentsReviewConfig`, `render: DocumentsRenderConfig`) with `extra="forbid"` to `clutch/workspace.py`, and add `documents: DocumentsConfig = Field(default_factory=DocumentsConfig)` to `WorkspaceConfig`.
- compatibility: Backward-compatible additive default on `WorkspaceConfig`; existing `workspace.yaml` files without a `documents` key load identically with default `DocumentsConfig()`, and `tests/unit/test_workspace_store.py` continues to pass unchanged.
- acceptance: `load_workspace` parses valid `documents` blocks (including `facets_dir`, `review.panel >= 2`, `review.diverse`, and `render.pdf` argv list), defaults `documents` when omitted, and refuses unknown keys, `panel < 2` or boolean `panel`, blank/NUL `facets_dir`, or empty/bare-string/blank-executable/NUL `render.pdf` with `WorkspaceError`.
- tests: `tests/unit/test_doc_render.py`, `tests/unit/test_workspace_store.py`
- post-merge source of truth: `clutch/workspace.py`

### Document rendering and theme CSS (`clutch/docs_agent/render.py`, `clutch/specs/doc/themes/`)
- disposition: create
- owner: clutch/docs_agent/render.py
- consumers: `clutch/__main__.py` (`clutch doc render`), upcoming `mcp-doc-tools`, and unit/integration tests
- closest existing: `clutch/docs_agent/facets.py` (owns closed trigger/facet vocabularies including `FACET_TAGS["format"]` and `FACET_TAGS["theme"]`) and `clutch/seams.py` (owns `ProcessExec` / `SubprocessExec`). Neither owns Markdown-to-HTML rendering, theme CSS loading, or PDF argv execution.
- earning reason: Dedicated mechanical render boundary reused by `clutch doc render` and upcoming `mcp-doc-tools`, plus shipped static CSS token assets under `clutch/specs/doc/themes/`.
- observable change: Ship `clutch/specs/doc/themes/light.css` and `clutch/specs/doc/themes/dark.css` (custom-property tokens `--doc-page`, `--doc-text`, `--doc-secondary-surface`, `--doc-border`, `--doc-link`). Create `clutch/docs_agent/render.py` exporting `DEFAULT_THEMES_DIR`, `DEFAULT_THEME = "light"`, `SHARED_STYLESHEET`, `RenderError`, `slugify_heading`, `load_theme_css`, `markdown_to_html`, `render_html`, `render_pdf`, and `render_document`.
- compatibility: Purely additive module and static theme CSS files; does not alter `clutch/docs_agent/facets.py`, `clutch/specs/__init__.py`, or `clutch/specs/doc/triggers/` / `facets/`.
- acceptance: `markdown_to_html` and `render_html` render ATX headings with deterministic disambiguated anchor `id`s, internal/relative links, GFM tables, footnotes with backlinks, nested ordered/unordered lists, blockquotes, horizontal rules, inline emphasis/code/links with HTML escaping, and literal fenced code blocks (including `mermaid`), embedding theme CSS and `SHARED_STYLESHEET` inline with zero external asset links; host themes resolve from `<facets_dir>/theme/<name>.css` with traversal protection before built-in themes; `markdown` format refuses any theme and returns exact source bytes unchanged; `pdf` format refuses unconfigured `documents.render.pdf` with a paved road naming `documents.render.pdf`, executes configured argv through `ProcessExec` under `host_command_lock` when supplied, cleans up its temporary HTML file in `output_path.parent`, and refuses non-zero exits, `ExecutableNotFound`, `TimeoutError`, or missing/empty PDF output.
- tests: `tests/unit/test_doc_render.py`, `tests/integration/test_doc_render.py`
- post-merge source of truth: `clutch/docs_agent/render.py`, `clutch/specs/doc/themes/light.css`, `clutch/specs/doc/themes/dark.css`

### CLI `doc render` subcommand (`clutch/__main__.py`)
- disposition: extend
- owner: clutch/__main__.py
- consumers: Operators and agents running `clutch doc render`, CLI help and verb-table tests
- observable change: Extend the top-level `doc` command group in `_parser()` with subcommand `render` (`input`, `--format`, `--theme`, `--out`, `--workspace`, `--json`) via `_command`, dispatched in the early no-config/no-lock `args.verb == "doc"` block in `main()` using the injectable `exec_` seam. Update `clutch/docs/host-running.md`, `README.md`, and `docs/how-clutch-works.md` (`2.1 Verbs` and `15. Documents`).
- compatibility: Purely additive subcommand under the existing `doc` group; `clutch doc facets` and all other commands remain unchanged.
- acceptance: `clutch doc render` runs without `config.yaml` or a lock, renders `html` (default, default theme `light`), `markdown` (exact passthrough), and `pdf` (via `documents.render.pdf` from `<workspace>/workspace.yaml`), exits `0` on success and `2` with a paved road on invalid format/theme/input/workspace/PDF failures, and passes `test_main_help.py`, `test_host_running.py`, `test_readme.py`, `test_help.py`, and `test_engine_text_verbs.py`.
- tests: `tests/unit/test_doc_render.py`, `tests/unit/test_main_help.py`, `tests/unit/test_host_running.py`, `tests/unit/test_readme.py`, `tests/unit/test_help.py`, `tests/integration/test_help.py`, `tests/integration/test_engine_text_verbs.py`
- post-merge source of truth: `clutch/__main__.py`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`

## Scope in / Scope out
In:
- `clutch/specs/doc/themes/light.css` and `clutch/specs/doc/themes/dark.css`:
  - Ship the CSS custom-property token files matching `docs/document-agent/theme/light.css` and `docs/document-agent/theme/dark.css` (`color-scheme`, `--doc-page`, `--doc-text`, `--doc-secondary-surface`, `--doc-border`, `--doc-link`). No `dev.py` mentions.
- `clutch/workspace.py`:
  - Add `DocumentsReviewConfig`, `DocumentsRenderConfig`, `DocumentsConfig` (all `ConfigDict(extra="forbid")`), and `documents: DocumentsConfig = Field(default_factory=DocumentsConfig)` on `WorkspaceConfig`:
    - `DocumentsReviewConfig`: `panel: int = 3` (refuse `bool` or `< 2`), `diverse: bool = False`.
    - `DocumentsRenderConfig`: `pdf: list[str] | None = None` (when not `None`, require a nonempty list of strings with a nonblank `argv[0]` and no NUL bytes; refuse bare strings, empty lists, blank `argv[0]`, or NUL bytes).
    - `DocumentsConfig`: `facets_dir: str | None = None` (when not `None`, require a nonblank string with no NUL bytes), `review: DocumentsReviewConfig = Field(default_factory=DocumentsReviewConfig)`, `render: DocumentsRenderConfig = Field(default_factory=DocumentsRenderConfig)`.
- `clutch/docs_agent/render.py`: create the pure-Python stdlib rendering module (zero `dev.py` mentions, >= 90% unit branch coverage):
  - Constants and error:
    - `DEFAULT_THEMES_DIR = Path(__file__).resolve().parent.parent / "specs" / "doc" / "themes"`
    - `DEFAULT_THEME = "light"`
    - `SHARED_STYLESHEET`: inline stylesheet consuming `var(--doc-page)`, `var(--doc-text)`, `var(--doc-secondary-surface)`, `var(--doc-border)`, `var(--doc-link)` for body, headings, underlined links, code/pre blocks, tables, blockquotes, horizontal rules, and footnotes.
    - `class RenderError(ValueError): pass`
  - Heading slugs:
    - `slugify_heading(heading: str) -> str`: lowercase, strip leading/trailing whitespace, strip punctuation matching `[^\w\- ]`, collapse whitespace/hyphen runs to single `-`, strip leading/trailing `-`, fallback `"section"` if empty.
  - Theme CSS loader:
    - `load_theme_css(theme: str, *, themes_dir: Path | None = None, facets_dir: Path | None = None) -> str`:
      - Validate `theme` matches `^[a-z0-9][a-z0-9_-]*$` (refusing empty names, `..`, `/`, `\`, or NUL bytes with `RenderError`).
      - When `facets_dir` is provided, check `<facets_dir>/theme/<theme>.css` first, verifying the resolved path stays inside `(<facets_dir> / "theme").resolve()` (refuse escapes/symlinks outside `theme/` with `RenderError`). If that file exists, read it; if it does not exist, fall through to the built-in lookup below.
      - Built-in lookup: if `theme` is in `FACET_TAGS["theme"]`, read `<resolved_themes_dir>/<theme>.css` where `resolved_themes_dir` is `DEFAULT_THEMES_DIR` (resolved at call time, not bound at import time) when `themes_dir is None`, else `themes_dir`.
      - Refuse unknown or unreadable themes only when neither location provides the file, raising `RenderError` naming available themes and `documents.facets_dir` as the paved road for custom host themes.
      - Refuse CSS containing `</style` (case-insensitive) with `RenderError` so embedded `<style>` blocks cannot be broken out of.
  - Pure-Python Markdown-to-HTML converter:
    - `markdown_to_html(markdown_text: str) -> str`:
      - ATX headings (`#` through `######`) rendered as `<hN id="<slug>">...</hN>` with deterministic duplicate-slug disambiguation (`slug`, `slug-2`, `slug-3`, ...); headings inside fenced code blocks are ignored.
      - Fenced code blocks (```` ``` ```` or `~~~`, optional language info string): rendered literally with HTML escaping as `<pre><code class="language-<lang>">...</code></pre>` (or `<pre><code>...</code></pre>` when untagged). Mermaid blocks render literally as `<pre><code class="language-mermaid">...</code></pre>`.
      - GFM pipe tables (header row, separator row, body rows): rendered as `<table><thead><tr><th>...</th></tr></thead><tbody>...</tbody></table>` with inline formatting inside cells.
      - Nested unordered (`-`, `*`, `+`) and ordered (`1.`, `2.`) lists rendered with proper `<ul>` / `<ol>` / `<li>` nesting.
      - Blockquotes (`> ...`) rendered as `<blockquote>...</blockquote>`, horizontal rules (`---`, `***`, `___`) as `<hr>`.
      - Footnotes: definitions `[^id]: text` (with optional indented continuation lines) collected and emitted at the end in `<section class="footnotes"><ol>...</ol></section>` with `<li id="fn-<slug>">... <a href="#fnref-<slug>" class="footnote-backref">↩</a></li>`; references `[^id]` in body text emit `<sup id="fnref-<slug>"><a href="#fn-<slug>">N</a></sup>` when defined and remain literal when undefined.
      - Paragraphs and inline formatting: HTML-escape `&`, `<`, `>` in text; preserve inline code `` `...` `` literally; render images `![alt](src)`, links `[text](href)` (preserving `#anchor`, relative, and `http(s):` URLs while refusing `javascript:` URLs by rendering link text only), strong `**...**`, and emphasis `*...*`.
    - `render_html(markdown_text: str, *, theme: str = DEFAULT_THEME, title: str | None = None, themes_dir: Path | None = None, facets_dir: Path | None = None) -> str`:
      - Validates and loads theme CSS via `load_theme_css`.
      - Derives `<title>` from explicit `title`, else first ATX heading text, else `"Document"`, HTML-escaped.
      - Returns a single self-contained HTML5 document (`<!doctype html>...`) with inline `<style>` containing the theme CSS and `SHARED_STYLESHEET`, `<main>` wrapping `markdown_to_html(markdown_text)`, and zero external `<link>` or `<script>` tags.
  - PDF rendering via host argv:
    - `async def render_pdf(markdown_text: str, *, output_path: Path, pdf_argv: list[str] | None, exec_: ProcessExec, cwd: Path, env: Mapping[str, str], theme: str = DEFAULT_THEME, title: str | None = None, themes_dir: Path | None = None, facets_dir: Path | None = None, host_command_lock=None, timeout: float | None = 120.0) -> Path`:
      - If `pdf_argv` is `None` or empty, raise `RenderError` naming `documents.render.pdf` in `<workspace>/workspace.yaml`.
      - Render the themed HTML via `render_html(...)`.
      - Create `output_path.parent` if needed and write the themed HTML to a temporary `.html` file inside `output_path.parent` (never `/tmp`), removing it in a `finally` block.
      - Build resolved argv: if any token in `pdf_argv` contains `{input}` or `{output}`, substitute `{input}` with `str(temp_html)` and `{output}` with `str(output_path)`; otherwise append `[str(temp_html), str(output_path)]`.
      - Acquire `host_command_lock` (`async with host_command_lock or nullcontext():`) when provided and invoke `await exec_.run(resolved_argv, cwd=cwd, env=env, timeout=timeout)`.
      - On `ExecutableNotFound`, `TimeoutError`, `OSError`, non-zero return code, or missing/empty `output_path`: raise `RenderError` with a clear diagnostic naming `documents.render.pdf`.
      - Return `output_path`.
  - Unified entry point:
    - `async def render_document(input_path: Path, *, fmt: str = "html", theme: str | None = None, output_path: Path | None = None, documents: DocumentsConfig | None = None, workspace_dir: Path | None = None, exec_: ProcessExec | None = None, cwd: Path | None = None, env: Mapping[str, str] | None = None, themes_dir: Path | None = None, host_command_lock=None, timeout: float | None = 120.0) -> dict`:
      - Validate `fmt` in `FACET_TAGS["format"]` (`markdown`, `html`, `pdf`), refusing unknown formats with `RenderError`.
      - Refuse `theme is not None` when `fmt == "markdown"` with `RenderError` naming `html` and `pdf`.
      - Read `input_path` with `raw = input_path.read_bytes()` and decode `text = raw.decode("utf-8")` without universal-newline translation (refusing missing, unreadable, or non-UTF-8 files with `RenderError`).
      - Resolve `facets_dir` from `documents.facets_dir` (relative to `workspace_dir` when relative, else `cwd`).
      - For `fmt == "markdown"`: preserve the exact original bytes `raw` without newline translation; if `output_path` is provided, write `raw` atomically (temp file in `output_path.parent`, `fsync`, `os.replace`) and return `{"format": "markdown", "theme": None, "input": str(input_path), "output": str(output_path), "bytes": len(raw)}`; if `output_path` is `None`, return the same dict with `"output": None` and `"content": text` (decoded from `raw` with CRLF preserved verbatim).
      - For `fmt == "html"`: default `theme` to `DEFAULT_THEME` (`"light"`), default `output_path` to `input_path.with_suffix(".html")` (refusing if `output_path.resolve() == input_path.resolve()`), render via `render_html`, write atomically via `atomic_write`, and return `{"format": "html", "theme": chosen_theme, "input": str(input_path), "output": str(output_path), "bytes": len(html.encode("utf-8"))}`.
      - For `fmt == "pdf"`: default `theme` to `DEFAULT_THEME`, default `output_path` to `input_path.with_suffix(".pdf")`, require `documents.render.pdf` via `render_pdf` using `exec_ or SubprocessExec()`, and return `{"format": "pdf", "theme": chosen_theme, "input": str(input_path), "output": str(output_path), "bytes": output_path.stat().st_size}`.
- `clutch/__main__.py`:
  - In `_parser()`: update the `doc` group `description` (`Subcommands: facets, render.`) and `epilog` (adding `clutch doc render`), and add `_command(doc_sub, "render", ...)` with positional `input` (`type=Path`), `--format` (`default="html"`), `--theme`, `--out` (`type=Path`), `--workspace` (`type=Path`, `metavar="DIR"`), and `--json` (`action="store_true"`), with parseable examples (`clutch doc render docs/plan.md`, `clutch doc render docs/plan.md --format html --theme dark --out plan.html`, `clutch doc render docs/plan.md --format pdf --workspace ./workspace`).
  - In `main()`: extend the early no-config/no-lock `if args.verb == "doc":` block to handle `args.doc_verb == "render"`: resolve `repo` (`Path(cwd) if cwd is not None else Path.cwd()`) and `env` (`dict(os.environ) if env is None else env`), load `WorkspaceConfig` via `load_workspace` when `--workspace` is passed (or when `CLUTCH_WORKSPACE` is set and `<workspace>/workspace.yaml` exists), run `asyncio.run(render_document(...))` passing `exec_=exec_`, print JSON on `--json`, write `result["content"]` directly to `sys.stdout` via `sys.stdout.write(...)` (no extra newline or CRLF translation) when `format == "markdown"` and `--out` is omitted, or print `doc render: <output>` otherwise; return `0`, or `_fail("doc render", str(exc))` (exit `2`) on `(RenderError, WorkspaceError)`.
  - Edits in `clutch/__main__.py` stay confined to the `doc` parser block and the `args.verb == "doc"` dispatch block so concurrent tickets merge cleanly. Never name `dev.py` in `clutch/__main__.py`.
- Command documentation updates (do not hand-edit `clutch:meta` headers):
  - `clutch/docs/host-running.md`: add a `| `doc render` | Yes | ... |` row to the verb table right after `doc facets` (no `dev.py` mentions).
  - `README.md`: mention `uv run clutch doc render` alongside `uv run clutch doc facets` above `## Developing clutch`.
  - `docs/how-clutch-works.md`: add a `| `doc render INPUT [--format FMT] [--theme NAME] [--out PATH] [--workspace DIR] [--json]` | no | ... |` row in section `2.1 Verbs`, and extend section `15. Documents` to document `clutch doc render`, `clutch/docs_agent/render.py`, shipped themes under `clutch/specs/doc/themes/`, host themes via `documents.facets_dir`, and the `documents` config block in `<workspace>/workspace.yaml`.
- `tests/unit/test_doc_render.py` (new unit test file; `tmp_path` and in-memory `ProcessExec` fakes only; zero repo file reads, zero subprocesses, zero sockets):
  - Tests `WorkspaceConfig.documents` parsing, defaults, and fail-closed refusals (`panel < 2`, `panel = True`, unknown keys, blank/NUL `facets_dir`, empty/bare-string/blank-executable/NUL `render.pdf`).
  - Tests `slugify_heading`, `markdown_to_html`, and `render_html` (headings + duplicate anchor disambiguation + internal `#anchor` link targets, GFM tables, footnotes + backlinks + undefined footnotes, nested ordered/unordered lists, blockquotes, horizontal rules, inline emphasis/code/links/images + HTML escaping + `javascript:` URL blocking, literal fenced code blocks including `mermaid`, zero external asset links, inline theme CSS + shared stylesheet).
  - Tests `load_theme_css`: built-in themes from `tmp_path`, host theme override and custom host theme from `facets_dir/theme/`, fallback to built-in `light.css` when `facets_dir` is set but lacks `theme/light.css`, path traversal / invalid theme name refusal, unknown theme refusal with paved road, `</style` injection refusal.
  - Tests `markdown` passthrough (exact byte preservation including a CRLF source round-tripping byte-for-byte through `--out` and through stdout `content`, refusal on non-UTF-8 input, and refusal when `--theme` is supplied).
  - Tests `render_pdf` and `render_document(..., fmt="pdf")`: missing `documents.render.pdf` refusal naming the config key, `{input}`/`{output}` placeholder substitution and default positional append, `host_command_lock` acquisition, temporary HTML cleanup in `output_path.parent`, and failure handling for non-zero exit, `ExecutableNotFound`, `TimeoutError`, and empty/missing output file.
  - Tests CLI `main(["doc", "render", ...], cwd=tmp_path, env=..., exec_=fake_exec)` with `monkeypatch.setattr(clutch.docs_agent.render, "DEFAULT_THEMES_DIR", synthetic_themes_dir)` (under `tmp_path`, so zero repo files are read) for `html`, `markdown`, `pdf`, `--theme`, `--out`, `--workspace`, `CLUTCH_WORKSPACE`, `--json`, and exit-2 refusals.
- `tests/integration/test_doc_render.py` (new integration test file; reads shipped repo files in memory only; zero disk writes, zero subprocesses, zero sockets):
  - Verifies shipped `clutch/specs/doc/themes/light.css` and `dark.css` exist, define all 5 semantic custom properties (`--doc-page`, `--doc-text`, `--doc-secondary-surface`, `--doc-border`, `--doc-link`), and render into self-contained HTML via `load_theme_css` and `render_html` with distinct theme tokens while preserving identical document structure and text.

Out:
- Docset manifest, section hashing, and `clutch doc status` (`docset-manifest`).
- Isolated scratch execution (`isolated-readonly-call`), document review runner (`doc-review-runner`), review lenses (`doc-lenses-from-owner-prompts`, `doc-lens-automatable`), derive/fold (`doc-derive-fidelity`, `doc-fold-apply`), and drafting (`doc-draft`).
- MCP `clutch_doc_*` tools (`mcp-doc-tools`).
- Adding external PyPI dependencies to `pyproject.toml` or `uv.lock`.
- Modifying `clutch/config.py`, `clutch/docs_agent/facets.py`, `clutch/help.py`, `clutch/specs/__init__.py`, `test-gate.toml`, `tests/integration/conftest.py`, or any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/specs/doc/themes/light.css
- clutch/specs/doc/themes/dark.css
- clutch/workspace.py
- clutch/docs_agent/render.py
- clutch/__main__.py
- clutch/docs/host-running.md
- README.md
- docs/how-clutch-works.md
- tests/unit/test_doc_render.py
- tests/integration/test_doc_render.py

## Acceptance criteria
1. `WorkspaceConfig` in `clutch/workspace.py` accepts an optional `documents` block (`facets_dir`, `review.panel`, `review.diverse`, `render.pdf`) with `extra="forbid"`, defaults cleanly when omitted so existing `workspace.yaml` files and `tests/unit/test_workspace_store.py` pass unchanged, and refuses invalid values (`panel < 2`, `panel = True`, unknown keys, blank/NUL `facets_dir`, empty/bare-string/blank-executable/NUL `render.pdf`) with `WorkspaceError` (never silently accepting malformed config), checked by `./dev.py test tests/unit/test_doc_render.py tests/unit/test_workspace_store.py`.
2. `clutch/docs_agent/render.py` renders Markdown to a single self-contained HTML document with inline theme tokens and `SHARED_STYLESHEET` (zero external `<link>`/`<script>` assets), preserving heading order with deterministic disambiguated anchor `id`s, internal link targets, GFM tables, footnotes with backlinks, nested lists, HTML-escaped inline/fenced code, and literal `mermaid` code blocks (never executing raw HTML or `javascript:` links), loads host themes from `<facets_dir>/theme/<name>.css` with traversal and `</style` refusal before built-in themes, and keeps `format=markdown` byte-identical while refusing any `--theme` on `markdown`, checked by `./dev.py test tests/unit/test_doc_render.py`.
3. `render_pdf` and `render_document(..., fmt="pdf")` render themed HTML to a temporary file inside `output_path.parent` (cleaned up on success and error, never writing to `/tmp`), execute `documents.render.pdf` through the injectable `ProcessExec` seam while holding `host_command_lock` when supplied (supporting `{input}`/`{output}` placeholders or positional append), refuse unconfigured `documents.render.pdf` with `RenderError` naming `documents.render.pdf`, and refuse non-zero exit codes, `ExecutableNotFound`, `TimeoutError`, or missing/empty PDF output (never reporting success on failure), with `clutch/docs_agent/render.py` and `clutch/workspace.py` each meeting at least 90% unit branch coverage under `tmp_path` tests alone, checked by `./dev.py test tests/unit/test_doc_render.py tests/unit/test_workspace_store.py --cov=clutch.docs_agent.render --cov=clutch.workspace --cov-branch --cov-fail-under=90`.
4. Shipped `clutch/specs/doc/themes/light.css` and `clutch/specs/doc/themes/dark.css` define all five semantic tokens (`--doc-page`, `--doc-text`, `--doc-secondary-surface`, `--doc-border`, `--doc-link`) and render distinct light and dark HTML documents through `load_theme_css` and `render_html` without altering document text or structure, checked by `./dev.py test tests/integration/test_doc_render.py tests/integration/test_doc_facet_registry.py`.
5. `clutch doc render` is registered under the `doc` group in `clutch/__main__.py` via `_command` with help and parseable examples, runs without `config.yaml` or a lock, supports `html`, `markdown`, and `pdf` with `--theme`, `--out`, `--workspace` / `CLUTCH_WORKSPACE`, and `--json` (exit `0` on success, exit `2` with a paved road on refusal), stays synchronized with `clutch/docs/host-running.md`, `README.md`, `docs/how-clutch-works.md` (`2.1 Verbs` and `15. Documents`), and introduces zero `dev.py` references under `clutch/`, checked by `./dev.py test tests/unit/test_doc_render.py tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_doc_render.py tests/unit/test_workspace_store.py --cov=clutch.docs_agent.render --cov=clutch.workspace --cov-branch --cov-fail-under=90
./dev.py test tests/unit/test_main_help.py tests/unit/test_host_running.py tests/unit/test_readme.py tests/unit/test_help.py
./dev.py test tests/integration/test_doc_render.py tests/integration/test_doc_facet_registry.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- `WorkspaceConfig` breaks existing `workspace.yaml` files without a `documents` block or silently accepts invalid `documents` settings (`panel < 2`, boolean `panel`, unknown keys, blank/empty/non-list `render.pdf`).
- HTML output omits inline theme CSS, references external stylesheets/scripts, fails to render tables/footnotes/heading anchors/nested lists/literal `mermaid` blocks, allows unescaped HTML/`</style`/`javascript:` injection, or `markdown` format mutates bytes or accepts a theme.
- PDF rendering calls `subprocess` directly instead of `ProcessExec`, ignores `host_command_lock`, writes temp files to `/tmp` or leaks temp files, fails to name `documents.render.pdf` when unconfigured, or reports success when the command fails or produces an empty/missing PDF.
- `clutch doc render` requires `config.yaml` or a lock, leaves `clutch/docs/host-running.md`, `README.md`, or `docs/how-clutch-works.md` out of sync, or introduces any `dev.py` reference under `clutch/`.
- Unit branch coverage of `clutch/docs_agent/render.py` or `clutch/workspace.py` drops below 90%, `tests/unit/test_doc_render.py` reads repo files or starts a process, `tests/integration/test_doc_render.py` writes to disk or starts a process, or any file outside `## Scope fence` is modified.

## Time budget
- expected: 15m
- stuck: 30m
