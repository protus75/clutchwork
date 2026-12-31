---
state: confirmed
source: human
priority: P3
kind: chore
---

## Depends on
- plans-into-docsets
- doc-lenses-from-owner-prompts

## Context
- clutch/docs_agent/review.py::run_doc_review
- clutch/docs_agent/review.py::render_report_markdown
- clutch/docs_agent/review.py::DocReviewReport
- clutch/docs_agent/facets.py::load_facet
- clutch/docs_agent/docset.py::discover_docsets
- clutch/config.py::Route
- clutch/config.py::Candidate
- clutch/config.py::Panel
- clutch/driver.py::Driver.from_config
- clutch/providers.py::ProviderLLM
- clutch/providers.py::ProviderSession
- clutch/providers.py::panel_members
- clutch/__main__.py::_preflighted_llm
- docs/document-agent/plan.md#4. Review lenses
- docs/roadmap.md#6. Owner decisions (decided 2026-11-13)
- tests/integration/test_plans_into_docsets.py
- tests/integration/test_doc_lenses.py

## Goal / Why
Deliver release `0.9.0` roadmap row 254 (`plans-docsets-lens-reviews`, `docs/roadmap.md` decision 14): run the shipped `scope` and `buildability` review lenses through `clutch.docs_agent.review.run_doc_review` on each of the six 2026-11-13 plan docsets migrated by `plans-into-docsets` (`document-agent`, `parallel-tickets`, `training-data`, `evidence-trail`, `upstream-issue`, `gemini-graphics-refactor`) and commit the 12 rendered review reports under `docs/<name>/reviews/{scope,buildability}.md`.

This completes the second half of roadmap decision 14 ("first real use" of the document review lenses on the six November 13 plans) while leaving canonical `plan.md` documents and `docset.yaml` manifests untouched so the owner can review findings and decide dispositions separately.

## Boundary contract

### Document review runner and built-in review lenses
- disposition: reuse
- owner: clutch/docs_agent/review.py, clutch/docs_agent/facets.py
- consumers: `plans-docsets-lens-reviews` review runs, `tests/integration/test_plans_docsets_lens_reviews.py`
- observable change: none to `clutch/docs_agent/review.py`, `clutch/docs_agent/facets.py`, `clutch/docs_agent/docset.py`, or the shipped lens facets; runs the existing `scope` and `buildability` lenses via `run_doc_review` and `render_report_markdown` against each of the six migrated 2026-11-13 `plan.md` docsets and commits the 12 Markdown reports under `docs/<name>/reviews/{scope,buildability}.md`
- compatibility: `clutch/docs_agent/`, `clutch/__main__.py`, all canonical `docs/<name>/plan.md` and `docs/<name>/docset.yaml` files, and `clutch doc status` remain unchanged
- acceptance: all 12 committed review reports exist at `docs/<name>/reviews/{scope,buildability}.md` and match the `render_report_markdown` structure and closed lens verdicts, `run_doc_review` exercises all six `plan.md` documents in isolated fake-driver tests without passing `reviews/` inputs, and `clutch doc status --json` exits 0 with `canonical.section_count > 0` and no `missing` derived or render-artifact state across all six docsets
- tests: `tests/integration/test_plans_docsets_lens_reviews.py`, `tests/integration/test_plans_into_docsets.py`
- post-merge source of truth: clutch/docs_agent/review.py, clutch/specs/doc/facets/review/scope.md, clutch/specs/doc/facets/review/buildability.md

## Scope in / Scope out
**Scope in:**
- Generate the 12 review reports by running a throwaway Python script (via `uv run python -` on stdin, leaving no script or temporary files in the worktree) wired to the production seams:
  - Create `tmp_state` via `(repo / ".clutch").mkdir(exist_ok=True)` followed by `with tempfile.TemporaryDirectory(dir=repo / ".clutch", prefix="doc-review-state-") as tmp_dir:` (`tmp_state = Path(tmp_dir)`) and load config via `clutch.config.load_config(None, cwd=repo).model_copy(update={"state_dir": tmp_state})`. `.clutch/` is gitignored and inside the trusted Git repository so `codex` isolated calls (`state_dir / "doc-scratch" / <uuid>`) pass Codex's trusted-directory check, while the `with tempfile.TemporaryDirectory(...)` context manager removes `tmp_state` on exit and `repo/.clutch/state` is never mutated.
  - Because `config.yaml` has no `doc_review` panel route (and `config.yaml` is operator-owned and out of scope), check `len(clutch.providers.panel_members(config, "high", "doc_review"))`: if `< 3`, build an in-memory copy via `config = config.model_copy(update={"routing": [doc_review_route, *config.routing]})` with `doc_review_route = Route(tier="high", surface="doc_review", candidates=[Candidate(provider="claude", model="claude-opus-5-5"), Candidate(provider="codex", model="gpt-6.3-astra"), Candidate(provider="codex", model="gpt-6.2-sol")], panel=Panel(size=3, combine="findings-union"))` (all three are configured models from `config.yaml` across `claude` and `codex` that run reliably within `stuck_budget=1800.0` at `effort="medium"` without `antigravity`), then `assert len(panel_members(config, "high", "doc_review")) == 3` before constructing `ProviderSession`, `ProviderLLM`, and `Driver` and invoking `run_doc_review`.
  - Wire `clock = lambda: datetime.now(UTC)`, `journal = Journal(config.state_dir, clock)`, `timers = Timers(journal=journal, clock=clock, sleep=asyncio.sleep)`, `session = ProviderSession(config, journal=journal, clock=clock, sleep=asyncio.sleep, timers=timers)`, `fs = LocalFileSystem()`, `llm = ProviderLLM(config, exec_=SubprocessExec(), fs=fs, env=os.environ, cwd=repo, timeout=call_timeout(config), session=session)`, and `driver = Driver.from_config(config, journal=journal, llm=llm, env=os.environ, clock=clock, sleep=asyncio.sleep, fs=fs)` (preflighting via `session.preflight_once(config, llm, llm.preflight)` and closing `session` in a `finally:` block).
  - After each `run_doc_review` call, explicitly assert `len(report.stages[0].members) == 3` and `not (report.stages[0].panel and report.stages[0].panel.dropped)` (no dropped panelists) before writing `render_report_markdown(report)`. If live provider preflight fails (`ProviderSetupError` or missing provider auth/network), stop immediately and fail the Implement attempt with that error. If an individual `run_doc_review` call raises a transient `DocReviewError` (such as `invalid_artifact` or `timeout`) or drops a panelist, the script may retry that `(docset, lens)` call up to 2 additional times (3 total attempts) and must stop and fail the Implement attempt if it still fails—never fabricating or hand-writing reports.
- For each of the six migrated 2026-11-13 plan docsets (`document-agent`, `parallel-tickets`, `training-data`, `evidence-trail`, `upstream-issue`, `gemini-graphics-refactor`):
  - Run `clutch.docs_agent.review.run_doc_review` against `docs/<name>/plan.md` (passing `document_name="plan.md"`, `effort="medium"`, and `stuck_budget=1800.0` to every `run_doc_review(...)` call instead of relying on the default `effort="high"` and `stuck_budget=600.0`, with the default 3-member isolated panel):
    - `lens="scope"` (`params=None`), writing `render_report_markdown(report)` to `docs/<name>/reviews/scope.md`.
    - `lens="buildability"` (`params={"PHASE_SCOPE": "Ticket breakdown"}`), writing `render_report_markdown(report)` to `docs/<name>/reviews/buildability.md`.
  - Pass only `plan.md` as the document input for every run; never pass any `reviews/` report into `run_doc_review` (preventing anchoring).
  - Do not hand-write or hand-edit any `<!-- clutch:meta ... -->` header in the generated review reports; Check's engine-managed metadata refresh owns those headers.
- Add a read-only integration test module `tests/integration/test_plans_docsets_lens_reviews.py` (anchored on `Path(__file__).resolve().parents[2]`, no disk writes, no subprocesses, no network calls, no `REAL_IO_TESTS` entry) that:
  - Verifies all 12 report files exist at `docs/<name>/reviews/scope.md` and `docs/<name>/reviews/buildability.md` for all six docsets by file existence (`is_file()` and non-empty).
  - Parses each report structurally (stripping any optional leading `<!-- clutch:meta ... -->` HTML comment block without pinning report prose, finding text, or provider/model names) and asserts:
    - Leading `# <lens> review of plan.md` heading (`scope` or `buildability`).
    - `Verdict: <verdict>` where `<verdict>` is in `load_facet(f"review/{lens}").verdicts` (failing on an unknown or missing verdict).
    - Expected stage sections (`## cut` + `## synthesis` for `scope`; `## dry_run` + `## synthesis` for `buildability`), each containing a Markdown `| Provider | Model | Verdict |` table with at least 3 non-empty member rows in the panel stage (`cut` / `dry_run`) and 1 non-empty member row in `synthesis`, plus `Agreement: ` in the panel stage.
    - All five standard report sections (`## Ranked clusters`, `## Findability`, `## Low confidence`, `## Dropped findings`, `## Disagreements`).
  - Verifies with an in-memory fake `Driver` (no disk/network) that `run_doc_review` runs `scope` and `buildability` (`params={"PHASE_SCOPE": "Ticket breakdown"}`) over each of the six real `docs/<name>/plan.md` texts in isolation (`isolated=True`, `isolated_inputs` containing only `plan.md` for panelists) and raises `DocReviewError` if a `reviews/` path is supplied as `document_name`.
  - Verifies `main(["doc", "status", "--json"], cwd=ROOT)` returns `0`, lists all six docsets with `canonical.section_count > 0`, and reports no item in `derived` or `render_artifacts` with `state == "missing"`.

**Scope out:**
- Adding the `clutch doc review` CLI subcommand or `clutch_doc_*` MCP tools (owned by `mcp-doc-tools`, row 245); do not edit `config.yaml`, `clutch/__main__.py`, `clutch/mcp.py`, or any module under `clutch/`.
- Applying review recommendations or editing any canonical `docs/<name>/plan.md`, `docs/<name>/docset.yaml`, the roadmap, or engine documentation.
- Running other review lenses (`viability`, `compression`, `rules`, `automatable`, `web-page`, `web-set`) or reviewing plans outside the six 2026-11-13 docsets.
- Hand-editing `<!-- clutch:meta ... -->` headers in any file; these headers are owned by Check's metadata refresh (`clutch/meta.py`).
- Adding standing tests that pin exact review prose, specific findings, verdicts, or provider/model names in the committed reports.

## Scope fence
- docs/document-agent/reviews/scope.md
- docs/document-agent/reviews/buildability.md
- docs/parallel-tickets/reviews/scope.md
- docs/parallel-tickets/reviews/buildability.md
- docs/training-data/reviews/scope.md
- docs/training-data/reviews/buildability.md
- docs/evidence-trail/reviews/scope.md
- docs/evidence-trail/reviews/buildability.md
- docs/upstream-issue/reviews/scope.md
- docs/upstream-issue/reviews/buildability.md
- docs/gemini-graphics-refactor/reviews/scope.md
- docs/gemini-graphics-refactor/reviews/buildability.md
- tests/integration/test_plans_docsets_lens_reviews.py

## Acceptance criteria
1. All 12 review report files exist at `docs/<name>/reviews/scope.md` and `docs/<name>/reviews/buildability.md` for the six 2026-11-13 plan docsets (`document-agent`, `parallel-tickets`, `training-data`, `evidence-trail`, `upstream-issue`, `gemini-graphics-refactor`), checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py` (which fails if any of the 12 files is missing or empty).
2. After stripping any optional leading `<!-- clutch:meta ... -->` comment block, every committed report starts with `# <lens> review of plan.md`, declares `Verdict: <verdict>` with `<verdict>` in `load_facet(f"review/{lens}").verdicts` (failing on an out-of-vocabulary or missing verdict), includes `## cut` + `## synthesis` (for `scope`) or `## dry_run` + `## synthesis` (for `buildability`) with `Agreement:` and a `| Provider | Model | Verdict |` table having at least 3 populated member rows in the panel stage and 1 populated member row in `synthesis`, and contains `## Ranked clusters`, `## Findability`, `## Low confidence`, `## Dropped findings`, and `## Disagreements`, checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py`.
3. In-memory fake-driver integration tests in `tests/integration/test_plans_docsets_lens_reviews.py` verify that `run_doc_review` executes `scope` and `buildability` (`params={"PHASE_SCOPE": "Ticket breakdown"}`) over all six real `docs/<name>/plan.md` texts in isolation (`isolated=True` with only `plan.md` supplied to panelists) and raises `DocReviewError` when a `reviews/` path is supplied as `document_name` (failing if `reviews/` input is accepted), checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py`.
4. Adding the 12 reports under `docs/<name>/reviews/` leaves `main(["doc", "status", "--json"], cwd=ROOT)` returning `0` with all six docsets present, `canonical.section_count > 0`, and no item in `derived` or `render_artifacts` having `state == "missing"`, while roadmap plan path lookup and help link integrity continue to pass, checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py`, `./dev.py test tests/integration/test_plans_into_docsets.py`, `./dev.py test tests/integration/test_roadmap_table.py`, `./dev.py test tests/integration/test_help.py`, and `uv run clutch doc status --json`.
5. No canonical `docs/<name>/plan.md`, `docs/<name>/docset.yaml`, `clutch/` file, or hot test file is modified, and `git diff --name-only main...HEAD` stays strictly within `## Scope fence`, verified in review of `git diff --name-only main...HEAD`.

## Verification
```
./dev.py test tests/integration/test_plans_docsets_lens_reviews.py
./dev.py test tests/integration/test_plans_into_docsets.py
./dev.py test tests/integration/test_roadmap_table.py
./dev.py test tests/integration/test_help.py
uv run clutch doc status --json
```

## Definition of rejected
- Any of the 12 reports is hand-authored or fabricated instead of being produced by `clutch.docs_agent.review.run_doc_review` and `render_report_markdown`.
- Any `buildability` run omits `PHASE_SCOPE` or passes a `reviews/` report into `run_doc_review`.
- Any canonical `docs/<name>/plan.md`, `docs/<name>/docset.yaml`, or file outside `## Scope fence` is modified.
- `tests/integration/test_plans_docsets_lens_reviews.py` writes to disk, spawns subprocesses, makes network calls, requires `REAL_IO_TESTS`, or pins exact review prose or specific findings.

## Time budget
- expected: 45m
- stuck: 90m
- reason: Runs 12 live 3-member `run_doc_review` panels (`scope` and `buildability` across all six 2026-11-13 plans) sequentially under `stuck_budget=1800.0` as one atomic roadmap row 254 deliverable with shared integration verification.
