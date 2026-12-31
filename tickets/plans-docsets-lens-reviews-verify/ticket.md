---
state: confirmed
source: human
priority: P3
kind: chore
---

## Depends on
- plans-into-docsets
- doc-lenses-from-owner-prompts
- plans-docsets-lens-reviews-agent-tickets
- plans-docsets-lens-reviews-training-evidence
- plans-docsets-lens-reviews-upstream-gemini

## Context
- clutch/docs_agent/review.py::run_doc_review
- clutch/docs_agent/review.py::render_report_markdown
- clutch/docs_agent/review.py::DocReviewReport
- clutch/docs_agent/facets.py::load_facet
- clutch/docs_agent/docset.py::discover_docsets
- clutch/driver.py::Driver.from_config
- docs/document-agent/plan.md#4. Review lenses
- docs/roadmap.md#6. Owner decisions (decided 2026-11-13)
- tests/integration/test_plans_into_docsets.py
- tests/integration/test_doc_lenses.py

## Goal / Why
Close release `0.9.0` roadmap row 254 (`plans-docsets-lens-reviews`, `docs/roadmap.md` decision 14) by adding the standing read-only integration test that checks the 12 `scope` and `buildability` review reports committed by `plans-docsets-lens-reviews-agent-tickets`, `plans-docsets-lens-reviews-training-evidence`, and `plans-docsets-lens-reviews-upstream-gemini` for the six 2026-11-13 plan docsets (`document-agent`, `parallel-tickets`, `training-data`, `evidence-trail`, `upstream-issue`, `gemini-graphics-refactor`).

The original row 254 ticket bundled 12 live panel runs with this verification; dividing it leaves this ticket with no live provider calls, only the shared structural, isolation, and `clutch doc status` checks.

## Boundary contract

### Document review runner and built-in review lenses
- disposition: reuse
- owner: clutch/docs_agent/review.py, clutch/docs_agent/facets.py
- consumers: `tests/integration/test_plans_docsets_lens_reviews.py`
- observable change: none to `clutch/docs_agent/` or the shipped lens facets; adds a read-only test over the 12 committed reports and a fake-driver isolation test over the six `plan.md` documents
- compatibility: `clutch/docs_agent/`, `clutch/__main__.py`, all canonical `docs/<name>/plan.md` and `docs/<name>/docset.yaml` files, the 12 review reports, and `clutch doc status` remain unchanged
- acceptance: all 12 reports match the `render_report_markdown` structure and closed lens verdicts, `run_doc_review` exercises all six `plan.md` documents in isolated fake-driver tests without `reviews/` inputs, and `clutch doc status --json` exits 0 with `canonical.section_count > 0` and no `missing` derived or render-artifact state across all six docsets
- tests: `tests/integration/test_plans_docsets_lens_reviews.py`, `tests/integration/test_plans_into_docsets.py`
- post-merge source of truth: clutch/docs_agent/review.py, clutch/specs/doc/facets/review/scope.md, clutch/specs/doc/facets/review/buildability.md

## Scope in / Scope out
**Scope in:**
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
- Generating or editing any review report (owned by the three report tickets).
- Editing `config.yaml`, any module under `clutch/`, any canonical `docs/<name>/plan.md` or `docs/<name>/docset.yaml`, the roadmap, or engine documentation.
- Adding standing tests that pin exact review prose, specific findings, verdicts, or provider/model names in the committed reports.

## Scope fence
- tests/integration/test_plans_docsets_lens_reviews.py

## Acceptance criteria
1. All 12 review report files exist non-empty at `docs/<name>/reviews/scope.md` and `docs/<name>/reviews/buildability.md` for the six 2026-11-13 plan docsets, checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py` (which fails if any of the 12 files is missing or empty).
2. After stripping any optional leading `<!-- clutch:meta ... -->` comment block, every report starts with `# <lens> review of plan.md`, declares `Verdict: <verdict>` with `<verdict>` in `load_facet(f"review/{lens}").verdicts`, includes `## cut` + `## synthesis` (for `scope`) or `## dry_run` + `## synthesis` (for `buildability`) with `Agreement:` and a `| Provider | Model | Verdict |` table having at least 3 populated member rows in the panel stage and 1 in `synthesis`, and contains `## Ranked clusters`, `## Findability`, `## Low confidence`, `## Dropped findings`, and `## Disagreements`, checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py`.
3. In-memory fake-driver tests verify that `run_doc_review` executes `scope` and `buildability` (`params={"PHASE_SCOPE": "Ticket breakdown"}`) over all six real `docs/<name>/plan.md` texts in isolation (`isolated=True` with only `plan.md` supplied to panelists) and raises `DocReviewError` when a `reviews/` path is supplied as `document_name`, checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py`.
4. `main(["doc", "status", "--json"], cwd=ROOT)` returns `0` with all six docsets present, `canonical.section_count > 0`, and no item in `derived` or `render_artifacts` having `state == "missing"`, while roadmap plan path lookup and help link integrity continue to pass, checked by `./dev.py test tests/integration/test_plans_docsets_lens_reviews.py`, `./dev.py test tests/integration/test_plans_into_docsets.py`, `./dev.py test tests/integration/test_roadmap_table.py`, `./dev.py test tests/integration/test_help.py`, and `uv run clutch doc status --json`.
5. No file outside `## Scope fence` is modified, verified in review of `git diff --name-only main...HEAD`.

## Verification
```
./dev.py test tests/integration/test_plans_docsets_lens_reviews.py
./dev.py test tests/integration/test_plans_into_docsets.py
./dev.py test tests/integration/test_roadmap_table.py
./dev.py test tests/integration/test_help.py
uv run clutch doc status --json
```

## Definition of rejected
- `tests/integration/test_plans_docsets_lens_reviews.py` writes to disk, spawns subprocesses, makes network calls, requires `REAL_IO_TESTS`, or pins exact review prose or specific findings.
- Any review report, canonical `docs/<name>/plan.md`, `docs/<name>/docset.yaml`, or file outside `## Scope fence` is modified.

## Time budget
- expected: 30m
- stuck: 60m
- reason: One new read-only integration test module with structural parsing and fake-driver isolation checks; no live provider calls.