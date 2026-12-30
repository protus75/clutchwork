---
state: confirmed
source: human
priority: P1
kind: chore
---

## Depends on
- retire-host-core-and-file-intake-hostfiles
- retire-host-core-and-file-intake-commit-lock
- retire-host-core-and-file-intake-intake

## Context
- docs/workspace-mcp-plan.md#2.
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#4.
- clutch/stages.py::Invoice
- clutch/stages.py::ApprovedInvoice
- clutch/stages.py::read_invoice
- clutch/stages.py::read_review
- clutch/stages.py::lift_outbox
- clutch/stages.py::served_review
- clutch/effects.py::Effects.run
- clutch/journal.py::dispatch_of
- tests/integration/test_vocabularies.py

## On-demand
- clutch/triage.py
- clutch/retro.py
- clutch/stats.py
- clutch/scorecard.py

## Goal / Why
Deliver the evidence half of part 3 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`), so the lift retirement can follow without blinding its readers. Today `clutch/triage.py::_passed_surfaces`, `clutch/retro.py::production_evidence`, and `clutch/stats.py` (`collect_stats` and the `ticket-plane/[^/]+/\d+/checks` selections in the stats projection) find Check invoices and the approved review only through `ticket-plane/{stem}/{attempt}/checks|review` lift completions and `git show {commit}:tickets/<stem>/...`. Once the lift commits are deleted, escape attribution matches nothing, the retro scorecard has no invoices, and the stats projections are empty. This ticket journals each admitted Check invoice and each Review record as a signal and moves those three readers to the signals alone. The lift commits are left in place; `retire-host-core-and-file-intake-lift-retire` deletes them.

## Boundary contract
### Journaled Check and Review evidence (`clutch/stages.py`, `clutch/journal.py`, `clutch/triage.py`, `clutch/retro.py`, `clutch/stats.py`, `clutch/scorecard.py`)
- disposition: replace
- owner: clutch/stages.py, clutch/journal.py
- consumers: `clutch/triage.py`, `clutch/retro.py`, `clutch/scorecard.py`, `clutch/stats.py`, unit and integration tests
- observable change: Add `check_invoice` and `review_record` to `clutch/journal.py::SIGNAL_NAMES`. In the Check stage (`clutch/stages.py`, the function that builds `Invoice` and calls `lift_outbox(ctx, stem, "checks", ...)`), append `ctx.driver.journal.append(EventType.SIGNAL, {"signal": "check_invoice", "attempt": attempt, "invoice": invoice.model_dump(mode="json")}, ticket=stem)` only after the `try: await lift_outbox(...) except (ArtifactInvalid, GitError)` block completes without raising. It then runs for both a passing and a non-passing admitted invoice, and never on either refused-by-lift return. In `run_review`, after `await lift_outbox(ctx, stem, "review", attempt=attempt)` returns, append `{"signal": "review_record", "attempt": attempt, "review": artifact.model_dump(mode="json")}` with `ticket=stem`. These are plain signals, not effects, so a rerun of the same attempt appends a fresh body instead of replaying a memoized one. Each reader takes the latest signal per `(stem, attempt)`. `triage._passed_surfaces` reads the latest `check_invoice` and `review_record` signals for the admitted attempt that come before the `merge/{stem}/{attempt}` admission. It keeps the bindings it has today: `invoice.stem == stem`, `invoice.produced_at_sha == reviewed_sha`, `invoice.passed`, passing non-bypassed report codes, an `ApprovedInvoice` with `stem`, `reviewed_sha`, and `produced_at_sha` equal to the candidate's `reviewed_sha`, and the latest `llm/{stem}/[0-9]+/review/{attempt}/[0-9]+` completion before that `review_record` signal returning `verdict == "approve"`. `retro.production_evidence` builds invoices, observations, test timing, coverage, and override spikes from `check_invoice` signals. `clutch/scorecard.py` (the event loop that reads `window.check_durations` and `window.completed_checks` at line 100) consumes the latest `check_invoice` observations and durations at their signal event positions instead of at effect completion keys. `stats` builds its `checks` map (verification minutes, sizing `latest`, incomplete-implement `fast_quit`) from `check_invoice` signals keyed by `(stem, attempt)` and no longer calls `git show`.
- compatibility: Breaking. The readers stop reading `ticket-plane/.../checks|review` completions and their commits, with no fallback path. Evidence journaled before this change no longer feeds triage, retro, scorecard, or stats. `lift_outbox` and its completions are unchanged here.
- acceptance: Check journals exactly one `check_invoice` per admitted Check run and none when the lift refuses. A rerun of the same attempt makes the readers use the newer invoice. Triage, retro, and stats produce their results from signals with no `git show` and no `ticket-plane` completion.
- tests: `tests/integration/test_invoice_journal.py` (new), `tests/integration/test_closed_sets.py`, `tests/integration/test_vocabularies.py` (read-only), plus the fenced triage, retro, scorecard, stats, host-loop, and unit suites
- post-merge source of truth: `clutch/stages.py` (signal writers), `clutch/journal.py::SIGNAL_NAMES`

## Scope in / Scope out
In:
- `clutch/journal.py`: add `check_invoice` and `review_record` to `SIGNAL_NAMES`.
- `clutch/stages.py`: append the `check_invoice` signal after the Check `lift_outbox` try/except succeeds, and the `review_record` signal after the Review `lift_outbox` returns, as described in the Boundary contract. Make no other change.
- `clutch/triage.py`: `_passed_surfaces` reads the signals with the bindings listed in the Boundary contract. Drop the commit `merge_base` and `git show` reads for Check and Review evidence. `attribute_escape`'s `ticket-plane/{stem}/author` read stays as it is.
- `clutch/retro.py`: `production_evidence` reads `check_invoice` signals and update its docstring.
- `clutch/scorecard.py`: consume the latest `check_invoice` observations and durations at their journal signal positions, so both `test_completed_check_durations_and_rendering` cases in `tests/integration/test_scorecard.py` keep their surfaces.
- `clutch/stats.py`: `collect_stats` builds `checks` from `check_invoice` signals in the window, keyed by `(stem, attempt)`. Update the three projection selections (verification commands, sizing `latest`, incomplete `fast_quit`) to iterate those signals.
- `tests/integration/test_closed_sets.py`: add the two names to the exact `SIGNAL_NAMES` assertion.
- Create `tests/integration/test_invoice_journal.py` (uses `tmp_path` and `tests/git_fake.py::GitFake`, with no subprocess or socket):
  - `test_check_journals_admitted_invoice`: an admitted passing Check run and an admitted failing Check run each journal one `check_invoice` whose `invoice.passed` matches the returned artifact.
  - `test_check_lift_refusal_journals_no_invoice`: when `lift_outbox` raises `ArtifactInvalid`, and again when it raises `GitError`, Check returns refused with `passed=False` and journals no `check_invoice`.
  - `test_rerun_same_attempt_uses_latest_invoice`: two Check runs of the same attempt journal two signals, and triage, retro, and stats each use the second invoice.
  - `test_review_journals_record`: `run_review` journals one `review_record` whose `review` matches the written `review.md` record.
  - `test_readers_ignore_ticket_plane_completions`: a journal holding only a fabricated `ticket-plane/{stem}/{attempt}/checks` completion gives triage zero surfaces, an empty retro invoice set, and empty stats verification.
- Update fenced tests and helpers that fabricate `ticket-plane/.../checks|review` completions or `git show` overrides to feed triage, retro, or stats: journal `check_invoice` and `review_record` signals instead, or drive the real Check and Review stages. Keep each shared helper's return shape unchanged, and grep `tests/` for the importers of every helper you edit.
- `tests/unit/test_mcp_tools.py`: rewrite `test_collect_stats_filters_invoices` (line 342) with `check_invoice` signals, `(stem, attempt)` keys, and zero Git reads.
- `tests/unit/test_review_panel_use.py`: the two single-review cases and the panel combination case (line 111) also expect the one `review_record` signal from `run_review` alongside their existing expectations.
- `tests/unit/test_images_gate.py` (`test_check_runs_render_before_gate`, line 93), `tests/unit/test_stages_render_check.py` (`test_check_wiring`, line 67), and `tests/unit/test_meta_drift_check.py` (the three `test_check_outcome` cases, line 92): give each Check driver a writable `FakeJournal` so the `check_invoice` append succeeds.
- `docs/how-clutch-works.md`: describe the two signals and the readers that use them.

Out:
- Deleting or changing `lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `served_review`, `merge.py`, `mergequeue.py`, `runner.py`, or `daemon.py` (delivered by `retire-host-core-and-file-intake-lift-retire`).
- Changing `attribute_escape`'s authored-ticket evidence or `clutch/status.py`.
- Back-filling signals for historical journals.
- Modifying `CLAUDE.md`, `AGENTS.md`, `README.md`, or `clutch/pipeline.py`.
- Fixing a `tests/integration/test_vocabularies.py` failure that already occurs on the base commit (for example `roadmap_gate` missing from the engine signal scan); verify it on base and file it to the Suggestion Box.

## Scope fence
- clutch/journal.py
- clutch/stages.py
- clutch/triage.py
- clutch/retro.py
- clutch/scorecard.py
- clutch/stats.py
- docs/how-clutch-works.md
- tests/integration/test_invoice_journal.py
- tests/integration/test_closed_sets.py
- tests/loop_helpers.py
- tests/harness/host_loop.py
- tests/integration/test_host_loop.py
- tests/integration/test_triage.py
- tests/integration/test_scorecard.py
- tests/integration/test_retro.py
- tests/integration/test_stats.py
- tests/unit/test_stats_sizing.py
- tests/unit/test_retro_due_owner.py
- tests/unit/test_retro_measurements.py
- tests/unit/test_gate_report_duration.py
- tests/unit/test_invoice_tolerant_reader.py
- tests/unit/repro_invoice_tolerant_reader.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_review_panel_use.py
- tests/unit/test_images_gate.py
- tests/unit/test_stages_render_check.py
- tests/unit/test_meta_drift_check.py

## Acceptance criteria
1. Check journals one `check_invoice` signal per admitted run, passing or failing, and none when `lift_outbox` raises `ArtifactInvalid` or `GitError`. Review journals one `review_record` signal. Checked by `./dev.py test tests/integration/test_invoice_journal.py::test_check_journals_admitted_invoice tests/integration/test_invoice_journal.py::test_check_lift_refusal_journals_no_invoice tests/integration/test_invoice_journal.py::test_review_journals_record`.
2. Triage, retro, and stats read only the latest signal per `(stem, attempt)` and ignore `ticket-plane` completions. Checked by `./dev.py test tests/integration/test_invoice_journal.py::test_rerun_same_attempt_uses_latest_invoice tests/integration/test_invoice_journal.py::test_readers_ignore_ticket_plane_completions`.
3. The closed signal set and the engine signal scan include both names, and the fenced triage, retro, scorecard, stats, and host-loop suites pass without fabricated `ticket-plane` completions. Checked by `./dev.py test tests/integration/test_closed_sets.py tests/integration/test_vocabularies.py` and the suites in `## Verification`.

## Verification
```
./dev.py test tests/integration/test_invoice_journal.py tests/integration/test_closed_sets.py tests/integration/test_vocabularies.py
./dev.py test tests/integration/test_triage.py tests/integration/test_scorecard.py tests/integration/test_retro.py tests/integration/test_stats.py tests/integration/test_host_loop.py
./dev.py test tests/unit/test_stats_sizing.py tests/unit/test_retro_due_owner.py tests/unit/test_retro_measurements.py tests/unit/test_gate_report_duration.py tests/unit/test_invoice_tolerant_reader.py
./dev.py test tests/unit/test_mcp_tools.py tests/unit/test_review_panel_use.py tests/unit/test_images_gate.py tests/unit/test_stages_render_check.py tests/unit/test_meta_drift_check.py
```

## Definition of rejected
- A `check_invoice` signal is journaled on a refused-by-lift Check return.
- Triage, retro, scorecard, or stats still read a `ticket-plane/.../checks|review` completion or `git show` for Check or Review evidence, or keeps one as a fallback.
- A test or helper fabricates a `ticket-plane/.../checks|review` completion to feed triage, retro, or stats.
- `tests/harness/host_loop.py` stops requiring a non-empty `matches` in the escape attribution.
- Any file outside the scope fence is modified.

## Time budget
- expected: 30m
- stuck: 60m