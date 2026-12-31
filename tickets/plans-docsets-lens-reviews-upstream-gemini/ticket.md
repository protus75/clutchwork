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

## Goal / Why
Deliver the final third of release `0.9.0` roadmap row 254 (`plans-docsets-lens-reviews`, `docs/roadmap.md` decision 14): run the shipped `scope` and `buildability` review lenses through `clutch.docs_agent.review.run_doc_review` on the `upstream-issue` and `gemini-graphics-refactor` plan docsets migrated by `plans-into-docsets`, and commit the 4 rendered review reports under `docs/<name>/reviews/{scope,buildability}.md`.

The original row 254 ticket ran 12 live 3-member panels as one atomic deliverable; dividing it into three two-docset report runs plus a shared verification ticket keeps each live run inside its time budget. Canonical `plan.md` documents and `docset.yaml` manifests stay untouched so the owner can review findings and decide dispositions separately.

## Boundary contract

### Document review runner and built-in review lenses
- disposition: reuse
- owner: clutch/docs_agent/review.py, clutch/docs_agent/facets.py
- consumers: `plans-docsets-lens-reviews-upstream-gemini` review runs, `plans-docsets-lens-reviews-verify`
- observable change: none to `clutch/docs_agent/`, or the shipped lens facets; runs the existing `scope` and `buildability` lenses via `run_doc_review` and `render_report_markdown` against `docs/upstream-issue/plan.md` and `docs/gemini-graphics-refactor/plan.md` and commits 4 Markdown reports
- compatibility: `clutch/docs_agent/`, `clutch/__main__.py`, all canonical `docs/<name>/plan.md` and `docs/<name>/docset.yaml` files, and `clutch doc status` remain unchanged
- acceptance: the 4 reports exist, are produced by `render_report_markdown`, and `clutch doc status --json` exits 0
- tests: `tests/integration/test_plans_into_docsets.py`
- post-merge source of truth: clutch/docs_agent/review.py, clutch/specs/doc/facets/review/scope.md, clutch/specs/doc/facets/review/buildability.md

## Scope in / Scope out
**Scope in:**
- Generate the 4 review reports by running a throwaway Python script (via `uv run python -` on stdin, leaving no script or temporary files in the worktree) wired to the production seams:
  - Create `tmp_state` via `(repo / ".clutch").mkdir(exist_ok=True)` followed by `with tempfile.TemporaryDirectory(dir=repo / ".clutch", prefix="doc-review-state-") as tmp_dir:` (`tmp_state = Path(tmp_dir)`) and load config via `clutch.config.load_config(None, cwd=repo).model_copy(update={"state_dir": tmp_state})`. `.clutch/` is gitignored and inside the trusted Git repository so `codex` isolated calls (`state_dir / "doc-scratch" / <uuid>`) pass Codex's trusted-directory check, while the context manager removes `tmp_state` on exit and `repo/.clutch/state` is never mutated.
  - Because `config.yaml` has no `doc_review` panel route (and `config.yaml` is operator-owned and out of scope), check `len(clutch.providers.panel_members(config, "high", "doc_review"))`: if `< 3`, build an in-memory copy via `config = config.model_copy(update={"routing": [doc_review_route, *config.routing]})` with `doc_review_route = Route(tier="high", surface="doc_review", candidates=[Candidate(provider="claude", model="claude-opus-5-5"), Candidate(provider="codex", model="gpt-6.3-astra"), Candidate(provider="codex", model="gpt-6.2-sol")], panel=Panel(size=3, combine="findings-union"))`, then `assert len(panel_members(config, "high", "doc_review")) == 3` before constructing `ProviderSession`, `ProviderLLM`, and `Driver` and invoking `run_doc_review`.
  - Wire `clock = lambda: datetime.now(UTC)`, `journal = Journal(config.state_dir, clock)`, `timers = Timers(journal=journal, clock=clock, sleep=asyncio.sleep)`, `session = ProviderSession(config, journal=journal, clock=clock, sleep=asyncio.sleep, timers=timers)`, `fs = LocalFileSystem()`, `llm = ProviderLLM(config, exec_=SubprocessExec(), fs=fs, env=os.environ, cwd=repo, timeout=call_timeout(config), session=session)`, and `driver = Driver.from_config(config, journal=journal, llm=llm, env=os.environ, clock=clock, sleep=asyncio.sleep, fs=fs)` (preflighting via `session.preflight_once(config, llm, llm.preflight)` and closing `session` in a `finally:` block).
  - After each `run_doc_review` call, assert `len(report.stages[0].members) == 3` and `not (report.stages[0].panel and report.stages[0].panel.dropped)` before writing `render_report_markdown(report)`. If live provider preflight fails (`ProviderSetupError` or missing provider auth/network), stop immediately and fail the Implement attempt with that error. If an individual `run_doc_review` call raises a transient `DocReviewError` (such as `invalid_artifact` or `timeout`) or drops a panelist, the script may retry that `(docset, lens)` call up to 2 additional times (3 total attempts) and must stop and fail the Implement attempt if it still fails, never fabricating or hand-writing reports.
- For each of `upstream-issue` and `gemini-graphics-refactor`:
  - Run `run_doc_review` against `docs/<name>/plan.md` (passing `document_name="plan.md"`, `effort="medium"`, and `stuck_budget=1800.0` to every call, with the default 3-member isolated panel):
    - `lens="scope"` (`params=None`), writing `render_report_markdown(report)` to `docs/<name>/reviews/scope.md`.
    - `lens="buildability"` (`params={"PHASE_SCOPE": "Ticket breakdown"}`), writing `render_report_markdown(report)` to `docs/<name>/reviews/buildability.md`.
  - Pass only `plan.md` as the document input; never pass any `reviews/` report into `run_doc_review`.
  - Do not hand-write or hand-edit any `<!-- clutch:meta ... -->` header in the generated reports; Check's engine-managed metadata refresh owns those headers.

**Scope out:**
- The other four docsets (owned by `plans-docsets-lens-reviews-agent-tickets` and `plans-docsets-lens-reviews-training-evidence`).
- The standing structural and fake-driver test module (owned by `plans-docsets-lens-reviews-verify`).
- Adding the `clutch doc review` CLI subcommand or `clutch_doc_*` MCP tools; do not edit `config.yaml` or any module under `clutch/`.
- Applying review recommendations or editing any canonical `docs/<name>/plan.md`, `docs/<name>/docset.yaml`, the roadmap, or engine documentation.
- Running other review lenses or reviewing other plans.

## Scope fence
- docs/upstream-issue/reviews/scope.md
- docs/upstream-issue/reviews/buildability.md
- docs/gemini-graphics-refactor/reviews/scope.md
- docs/gemini-graphics-refactor/reviews/buildability.md

## Acceptance criteria
1. The 4 report files `docs/upstream-issue/reviews/scope.md`, `docs/upstream-issue/reviews/buildability.md`, `docs/gemini-graphics-refactor/reviews/scope.md`, and `docs/gemini-graphics-refactor/reviews/buildability.md` are added non-empty, each starting (after any optional `<!-- clutch:meta ... -->` block) with `# <lens> review of plan.md` and a `Verdict:` line as emitted by `render_report_markdown`, verified in review of `git diff --name-only main...HEAD` and `git diff main...HEAD`.
2. Adding the reports leaves `uv run clutch doc status --json` exiting 0 and `./dev.py test tests/integration/test_plans_into_docsets.py` passing, checked by `./dev.py test tests/integration/test_plans_into_docsets.py` and `uv run clutch doc status --json`.
3. No canonical `docs/<name>/plan.md`, `docs/<name>/docset.yaml`, or `clutch/` file is modified, and the diff stays strictly within `## Scope fence`, verified in review of `git diff --name-only main...HEAD`.

## Verification
```
./dev.py test tests/integration/test_plans_into_docsets.py
uv run clutch doc status --json
```

## Definition of rejected
- Any of the 4 reports is hand-authored or fabricated instead of being produced by `run_doc_review` and `render_report_markdown`.
- Any `buildability` run omits `PHASE_SCOPE` or passes a `reviews/` report into `run_doc_review`.
- Any file outside `## Scope fence` is modified.

## Time budget
- expected: 60m
- stuck: 120m
- reason: Runs 4 live 3-member `run_doc_review` panels sequentially under `stuck_budget=1800.0` (~30m per docset empirically).