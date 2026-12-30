---
state: confirmed
source: human
priority: P1
kind: chore
---

## Depends on
- retire-host-core-and-file-intake-hostfiles
- retire-host-core-and-file-intake-commit-lock

## Context
- docs/workspace-mcp-plan.md#2.
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#4.
- clutch/tickets.py::lint_tickets
- clutch/stages.py::KNOWN_ARTIFACTS
- clutch/stages.py::ArtifactInvalid
- clutch/stages.py::_registered_files
- clutch/stages.py::_validate_reports
- clutch/stages.py::dirty_code
- clutch/stages.py::Evidence
- clutch/stages.py::gather_safety_evidence
- clutch/stages.py::served_review
- clutch/merge.py::read_candidate
- clutch/merge.py::write_squash
- clutch/mergequeue.py::MergeQueue.retained_ticket
- clutch/status.py::run_admission
- clutch/status.py::review_admission
- clutch/pipeline.py::run_fileless_ticket
- tests/integration/test_fileless_pipeline_e2e.py::test_fileless_retry

## On-demand
- clutch/drain.py
- clutch/serve.py
- clutch/runner.py
- clutch/daemon.py
- clutch/observe.py
- clutch/__main__.py

## Goal / Why
Deliver part 3 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`, building on the already-merged `retire-host-core-and-file-intake-hostfiles` and `retire-host-core-and-file-intake-commit-lock`): delete `tickets.intake` and cross-branch `lift` commits (`lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, `_lift_decision`) from the engine, remove all file-intake and lift-commit callers across `drain`, `serve`, `runner`, `daemon`, `stages`, `merge`, `mergequeue`, `observe`, `status`, `__main__`, and `mcp`, read worktree outbox artifacts (`run.md`, `review.md`, registered reports, `harvest.json`) directly from the worktree instead of expecting them to be lifted onto `main`, and verify that target repositories with zero Clutch files or conduct-file markers pass all Check and Merge gates cleanly.

## Boundary contract
### File intake and cross-branch lift retirement (`clutch/tickets.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/drain.py`, `clutch/serve.py`, `clutch/observe.py`, `clutch/status.py`, `clutch/__main__.py`, `clutch/mcp.py`)
- disposition: replace
- owner: clutch/tickets.py, clutch/stages.py, clutch/merge.py, clutch/mergequeue.py, clutch/status.py
- consumers: `clutch/drain.py`, `clutch/serve.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/observe.py`, `clutch/__main__.py`, `clutch/mcp.py`, unit and integration tests
- observable change: Delete `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` from `clutch/tickets.py` (retaining `INTAKE_SIGNAL` solely for folding historical journal events and `_porcelain` for `drain.py`/`observe.py` porcelain parsing), and remove `pending_fn`, `porcelain_fn`, and `intake_claims_fn` from `tickets.lint_tickets`. Delete `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` from `clutch/stages.py`, and delete `lifted_report_paths` from `clutch/merge.py` (keeping `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged because `attempt` is still used by callers and effect keys). Update `stages.gather_safety_evidence`, `stages.gather_evidence`, `stages.served_review`, `merge.read_candidate`, `merge.write_squash`, `mergequeue.MergeQueue.retained_ticket`, and `runner.drive` to read worktree outbox artifacts (`run.md`, `review.md`, registered `KNOWN_ARTIFACTS` reports, `harvest.json`) directly from `ctx.worktree(stem)` instead of lifted copies on `main`, while preserving `served_review`'s binding of `review.md` to the journaled approving `llm/{stem}/{attempt}/review/...` call. Remove all `intake(...)` and `lift_outbox(...)` / `lift_prior_diff(...)` calls across `clutch/drain.py`, `clutch/serve.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/__main__.py`, `clutch/mcp.py`, and `clutch/observe.py`; delete `intake_stray_admission` and drop `intake_decision` and `stray` from `clutch/status.py::run_admission` and `intake_decision`, `stray`, and `pending` from `clutch/status.py::review_admission`. `clutch/pipeline.py` is read-only here and already delivers the fileless execution and single-squash-merge path (`run_fileless_ticket` / `merge_squash`).
- compatibility: Breaking removal of file-based `tickets.intake` and cross-branch `lift` commits onto `main` as planned in `docs/workspace-mcp-plan.md` Phase 3; all in-repo callers, CLI help, docs, and tests are updated in this change with zero compat shims (verified via repo-wide search at HEAD that no other module in `clutch/` imports any deleted symbol). Historical `ticket_intake` journal events remain readable via `INTAKE_SIGNAL` and `Status.intake`.
- acceptance: `clutch.tickets` exports none of `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, or `IntakeRefused`; `clutch.status` exports no `intake_stray_admission`; `lint_tickets`, `run_admission`, and `review_admission` signatures omit the removed parameters; `clutch.stages` exports none of `lift_outbox`, `lift_prior_diff`, `_lift_files`, or `_lift_decision`; `clutch.merge` exports no `lifted_report_paths`; `stages.served_review` binds worktree `review.md` to the journaled approving `llm/.../review` call and returns `(None, None)` when missing or tampered; legacy v1 `merge.write_squash` admits empty-diff report tickets from the worktree outbox only when at least one schema-valid `KNOWN_ARTIFACTS` report (`review-baseline-report.json`) is present and `dirty_code` is empty (converting `ArtifactInvalid` to `ValueError`), with zero lift commits; and zero-Clutch-files Check and Merge gates (`clutch/stages.py::CHECK_GATES` on an empty directory and the standing `tests/integration/test_fileless_pipeline_e2e.py` exercising `clutch/pipeline.py::run_fileless_ticket` + `merge_squash` on a target repo with zero Clutch files or conduct-file markers) pass with zero lift commits and 1 squash commit on `main`.
- tests: `tests/unit/test_intake_and_lift_retired.py`, `tests/integration/test_fileless_pipeline_e2e.py` (existing standing E2E test, read-only), `tests/unit/test_main_help.py`, `tests/unit/test_help.py`, and `tests/integration/test_engine_text_verbs.py` (existing standing tests, read-only), plus the updated fenced unit and integration suites
- post-merge source of truth: `clutch/tickets.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/status.py` (with `clutch/pipeline.py` as the existing read-only fileless pipeline)

## Scope in / Scope out
In:
- `clutch/tickets.py`: delete `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` (`_pending` has zero remaining callers once `lint_tickets` drops `pending_fn` and `serve.py`/`__main__.py` drop `_pending`; retain `INTAKE_SIGNAL` solely for historical journal folds and retain `_porcelain` solely for `clutch/drain.py` and `clutch/observe.py` git-status parsing, neither of which uses `_pending`); remove `pending_fn`, `porcelain_fn`, and `intake_claims_fn` parameters from `lint_tickets` so `lint_tickets` validates tickets directly without porcelain/intake stamping.
- `clutch/stages.py`: delete `_lift_decision`, `_lift_files`, `lift_outbox`, and `lift_prior_diff`; remove all `await lift_outbox(...)` calls in `write_diagnosis`, `run_implement`, `run_check` (removing the `try: await lift_outbox(...) except (ArtifactInvalid, GitError)` block while still writing `checks.json` to the worktree outbox), and `run_review`; in `gather_safety_evidence`, read `run_md = ctx.worktree(stem) / artifact_path(stem, RUN_FILE)` instead of `ctx.repo / ...`; in `gather_evidence`, compute `reports` directly from `[p.relative_to(worktree).as_posix() for p in _registered_files(outbox)]` (note `_registered_files` filters by `p.name in KNOWN_ARTIFACTS`, which contains only `review-baseline-report.json` and excludes `run.md` and `checks.json`) instead of `_lift_files` or `lifted_report_paths`; in `served_review`, read `review_md = ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` directly (returning `(None, None)` if the file does not exist) instead of looking up `ticket-plane/{stem}/{attempt}/review` lift commits on `main`, and keep the exact journaled call-binding checks (`ApprovedInvoice`, `review.stem == stem`, `review.reviewed_sha == reviewed`, and matching the latest `llm/{stem}/{attempt}/review/{attempt}/[1-9][0-9]*` completion's `verdict == "approve"`, `summary`, `findings`, `provider`, and `model`, returning `(None, None)` on any tampering or mismatch).
- `clutch/merge.py`: delete `lifted_report_paths`; add `ArtifactInvalid`, `_registered_files`, and `_validate_reports` to the existing top-level `from clutch.stages import (...)` import (which already imports `KNOWN_ARTIFACTS` and `dirty_code`, introducing no circular import); in `read_candidate`, read `review_md = ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` instead of `ctx.repo / ...`, and update `CorrectnessReviewGate`'s missing-file message to `"no review.md in worktree outbox"` and `NoTicketPlaneLeakGate`'s paved road to `"leave outbox files uncommitted in the worktree outbox"`; retain `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged (`attempt` is still used by callers and effect keys). In this legacy v1 `write_squash` path (distinct from the fileless `clutch/pipeline.py::merge_squash` used for zero-Clutch-files target repositories), for an empty branch diff (`not await ctx.git.diff_names(ctx.repo, MAIN, stem)`):
  1. Compute `reports = _registered_files(ctx.worktree(stem) / TICKETS_DIR / stem)` (which returns only files whose filename is in `KNOWN_ARTIFACTS` — currently `review-baseline-report.json` — so `run.md` and `checks.json` never count as registered reports).
  2. If `not reports` or `await dirty_code(ctx, stem)`: raise `ValueError("report admission requires a schema-valid registered report in the worktree outbox and a clean code tree; rerun Check with a registered Verification report")`.
  3. Validate `reports` with `_validate_reports(reports)` inside `try ... except ArtifactInvalid as exc:`, re-raising the same `ValueError("report admission requires a schema-valid registered report in the worktree outbox and a clean code tree; rerun Check with a registered Verification report") from exc`.
  4. Otherwise return `{"commit": None}`.
- `clutch/mergequeue.py`: in `MergeQueue.retained_ticket`, remove the `ticket-plane/{stem}/{receipt['attempt']}/review` lift lookup; read `ticket_path(stem)` from `main`, read `review.md` from `ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` (raising `ValueError(road)` when missing or invalid), and preserve the existing `stages.served_review(ctx, stem, receipt["attempt"], receipt["reviewed_sha"]) != (receipt["review_provider"], receipt["review_model"])` check whenever `receipt` carries `review_provider` or `review_model` so retained review integrity stays anchored to the journaled approving LLM call.
- `clutch/runner.py`: remove `lift_outbox`, `IntakeRefused`, and `intake` imports and calls (`rework-proposal` and `harvest` lifts, and `intake(...)` calls in `run_ticket`, `confirm`, `reject`); in `drive`, read `harvest_file = ctx.worktree(ticket.stem) / harvest_path(ticket.stem, run.attempt)` and `record_path = ctx.worktree(ticket.stem) / artifact_path(ticket.stem, RUN_FILE)` (falling back to `None` when absent); and drop the 5th argument (`result.refused.get(stem)`) from `run_admission(...)`.
- `clutch/daemon.py`: remove `lift_prior_diff` import and call in `consume_conflict_rerun`.
- `clutch/drain.py`: remove `intake` import and `await intake(...)` calls (keeping `_porcelain` and `INTAKE_SIGNAL`).
- `clutch/serve.py`: remove `IntakeRefused`, `_pending`, `_porcelain`, and `intake` imports, `intake_snapshot`, `self.intake_refusal`, and the `await intake(...)` block in `scan`.
- `clutch/__main__.py`: remove `IntakeRefused`, `_intake_claims`, `_pending`, `_porcelain`, and `intake` imports and calls (`ticket review` reviews without calling `intake` and passes only `(stem, facts, file_exists, ticket)` to `review_admission`; `_lint` calls `tickets.lint_tickets` without the removed intake callbacks); update CLI help descriptions for `ticket review`, `ticket order`, `ticket confirm`, `ticket reject`, and `engine run` to remove intake wording (`tests/unit/test_main_help.py` checks help structure and runs unchanged).
- `clutch/mcp.py`: remove `tickets.IntakeRefused` from the `except` tuple.
- `clutch/observe.py`: remove `intake_pending` and `_intake_plan_stem` imports and calls in `snapshot` / menu computation, and pass only `(stem, facts, file_exists, ticket)` to `run_admission` and `review_admission` (updating `MENU["clutchReview"]` and `MENU["clutchRun"]` input tuples accordingly).
- `clutch/status.py`: delete `intake_stray_admission`; drop `intake_decision` and `stray` parameters from `run_admission`, and drop `intake_decision`, `stray`, and `pending` parameters from `review_admission` (retaining `Status.intake` historical journal fold via `INTAKE_SIGNAL`).
- Every caller of `run_admission`, `review_admission`, and `lint_tickets` that passes removed parameters (`clutch/__main__.py`, `clutch/observe.py`, `clutch/runner.py`, `tests/unit/test_admission_facts.py`, `tests/unit/test_menu_admission.py`, `tests/unit/test_ticket_lint_host_hygiene.py`, `tests/unit/test_mcp_control_and_tickets.py`) and every importer of the deleted symbols in `clutch/` (`clutch/__main__.py`, `clutch/daemon.py`, `clutch/drain.py`, `clutch/mcp.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/observe.py`, `clutch/runner.py`, `clutch/serve.py`, `clutch/stages.py`, `clutch/status.py`, `clutch/tickets.py`) is in the scope fence; `tests/unit/test_paved_roads.py` calls `run_admission` with only its 4 retained positional arguments and requires no edit.
- Update docs and help text to remove descriptions of file-based `tickets.intake` and cross-branch `lift` commits (keeping all `clutch/` files free of `dev.py` mentions, verified by the standing `tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py`):
  - `clutch/help.py`: update status/verb help strings that mention intake commits.
  - `docs/how-clutch-works.md`: remove file-intake and outbox-lift descriptions in sections 2, 3, 4, 5, and 7.
  - `clutch/docs/host-authoring.md`, `clutch/docs/host-running.md`, `clutch/docs/host-contract.md`: remove intake-commit and outbox-lift wording in the authoring workflow, verb table, and ticket-plane sections.
- Create `tests/unit/test_intake_and_lift_retired.py` (the sole newly created file in the fence; all other fenced paths exist at HEAD; uses `tmp_path` only and `tests/git_fake.py::GitFake`, zero subprocesses or sockets):
  - `test_tickets_and_status_intake_symbols_removed`: `clutch.tickets` omits `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused`; `clutch.status` omits `intake_stray_admission`; `inspect.signature(tickets.lint_tickets).parameters` omits `pending_fn`, `porcelain_fn`, and `intake_claims_fn`; `inspect.signature(status.run_admission).parameters` omits `intake_decision` and `stray`; and `inspect.signature(status.review_admission).parameters` omits `intake_decision`, `stray`, and `pending`.
  - `test_stages_and_merge_lift_symbols_removed`: `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` are absent from `clutch.stages`, and `lifted_report_paths` is absent from `clutch.merge`.
  - `test_write_squash_empty_diff_admits_worktree_report_without_lift`: drives legacy v1 `clutch/merge.py::write_squash` with `tests/git_fake.py::GitFake` and a `tmp_path` worktree: asserts (a) an empty branch diff succeeds with `commit=None` and zero lift commits when `worktree / tickets/<stem>/review-baseline-report.json` is schema-valid and `dirty_code` is empty; (b) raises `ValueError` matching `"report admission requires a schema-valid registered report in the worktree outbox"` when only `checks.json` and/or `run.md` exist (no `KNOWN_ARTIFACTS` report); (c) catches `ArtifactInvalid` and raises the same `ValueError` when `review-baseline-report.json` is malformed JSON/schema; and (d) raises the same `ValueError` when `dirty_code` reports an untracked/modified code file.
  - `test_served_review_reads_worktree_outbox_and_rejects_tampered_review`: drives `clutch/stages.py::served_review` with a `tmp_path` worktree and a journaled approving `llm/{stem}/{attempt}/review/{attempt}/1` completion event: asserts `(provider, model)` is returned when the worktree `review.md` matches the journaled call, and `(None, None)` is returned when `review.md` is missing or when its `summary` or `model` is tampered with after approval.
  - `test_check_gates_pass_without_clutch_files_or_markers`: constructs `stages.Evidence(stem="demo", head_sha="a" * 40, claimed="ok", scope_fence=["app.py"], changed_files=["app.py"], inserted_lines=1, verification=[], run_record=valid_run_record)` (where `valid_run_record` contains the 6 required `run.md` sections with `## Outcome\nok`) and runs `gates.run_gates(stages.CHECK_GATES, evidence, tmp_path)` on an empty `tmp_path` directory with zero Clutch files and zero conduct files, asserting `result.passed is True` and `result.findings == []` (and asserting `result.passed is False` when `run_record=None`, ruling out a vacuous pass). End-to-end fileless Check + Merge on a real git repo with zero Clutch files is verified by the standing `tests/integration/test_fileless_pipeline_e2e.py`.
- Delete the 8 `intake`-only / `lift`-only test and reproducer files (all verified to exist at HEAD): `tests/unit/test_intake_plan.py`, `tests/unit/test_intake_scope.py`, `tests/unit/test_lift_decision.py`, `tests/unit/test_runner_verdict_intake_refused.py`, `tests/unit/test_serve_scan_intake_refused.py`, `tests/integration/test_intake_keeps_draft.py`, `tests/integration/test_intake_scope.py`, `tests/regress_review_intakes_own_stem.py`.
- Update all remaining test helpers, reproducers, and tests (all verified to exist at HEAD) that import or monkeypatch `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `IntakeResult`, `IntakeRefused`, `intake_stray_admission`, `lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, or `_lift_decision`, or assert lift/intake commits or lifted `review.md` / `run.md` / `checks.json` / `harvest.json` on `main`. Rule for updating fenced tests: delete any test function whose sole purpose is asserting a file-intake commit (`clutch(<stem>): ticket`) or a cross-branch lift commit (`clutch(<stem>): run-record|checks|review|diagnosis|rework-proposal|harvest|prior-diff`), and rewrite any surviving stage/merge/mergequeue/watch/drain/serve test that checked for a lift or intake commit (or read `review.md`/`run.md`/`checks.json`/`harvest.json` from `main`) to assert that no lift/intake commit is created and that worktree outbox artifacts (`run.md`, `review.md`, registered reports, `harvest.json`) are read from the worktree outbox (before worktree cleanup, or through the harness's captured outbox):
  - Helpers, harnesses, and reproducers: `tests/approval.py`, `tests/daemon_helpers.py`, `tests/drain_helpers.py`, `tests/loop_helpers.py`, `tests/harness/daemon_soak.py`, `tests/harness/host_loop.py`, `tests/harness/reliability_battery.py`, `tests/regress_serve_parallel_admission.py`, `tests/regress_serve_scan_head.py`, `tests/regress_serve_scan_watch_off_exclusive.py`.
  - Unit tests: `tests/unit/test_admission_facts.py`, `tests/unit/test_artifacts_harvest_cost_source.py`, `tests/unit/test_boundary_contract_shape.py`, `tests/unit/test_conflict_rerun_swap.py`, `tests/unit/test_daemon_helpers.py` (`test_approve` asserts `approve` writes the worktree `review.md` and creates no review commit), `tests/unit/test_diagnosis_panel_use.py`, `tests/unit/test_drain_no_roadmap.py`, `tests/unit/test_drain_report_intake.py`, `tests/unit/test_gate_report_duration.py`, `tests/unit/test_git_commit.py`, `tests/unit/test_harvest_redaction.py`, `tests/unit/test_images_gate.py`, `tests/unit/test_key_scope.py`, `tests/unit/test_mcp_control_and_tickets.py`, `tests/unit/test_menu_admission.py`, `tests/unit/test_mergequeue_retained_ticket.py` (write the approval into the fixture worktree; read the ticket from `main` and test worktree review integrity), `tests/unit/test_meta_drift_check.py`, `tests/unit/test_reject_reason_paths.py`, `tests/unit/test_review_panel_use.py`, `tests/unit/test_runner_attempt_manifest.py`, `tests/unit/test_runner_verdict_reread.py`, `tests/unit/test_serve_idle_poll.py`, `tests/unit/test_serve_scan_head.py`, `tests/unit/test_serve_scan_watch_locks.py`, `tests/unit/test_spool_store_switch.py`, `tests/unit/test_stages_conflict_rerun_inputs.py`, `tests/unit/test_stages_render_check.py`, `tests/unit/test_supervise_idle_hooks.py`, `tests/unit/test_supervise_idle_point.py`, `tests/unit/test_supervisor_trigger.py`, `tests/unit/test_ticket_budget_limits.py`, `tests/unit/test_ticket_lint_host_hygiene.py`, `tests/unit/test_ticket_write_consumers_runner.py`, `tests/unit/test_verdict_extension.py`, `tests/unit/test_verdict_menu_parity.py`.
  - Integration tests: `tests/integration/test_author.py`, `tests/integration/test_check_meta_fill_stage.py`, `tests/integration/test_cli.py`, `tests/integration/test_conflict_rerun_swap.py`, `tests/integration/test_control_cli.py`, `tests/integration/test_daemon_composition.py`, `tests/integration/test_daemon_soak_runner.py`, `tests/integration/test_diagnose.py`, `tests/integration/test_drain.py`, `tests/integration/test_drain_upgrade.py`, `tests/integration/test_harvest.py`, `tests/integration/test_harvest_cost_source.py`, `tests/integration/test_harvest_orphans.py`, `tests/integration/test_host_loop.py`, `tests/integration/test_lint_verb.py`, `tests/integration/test_menu_verb_parity.py`, `tests/integration/test_merge.py`, `tests/integration/test_merge_admission_owner.py`, `tests/integration/test_mergequeue.py`, `tests/integration/test_provider_cooldown_failover.py`, `tests/integration/test_review_command.py`, `tests/integration/test_scan_owners.py`, `tests/integration/test_scorecard.py`, `tests/integration/test_serve_lifecycle.py`, `tests/integration/test_serve_scan_head.py`, `tests/integration/test_serve_scan_watch_overlap.py`, `tests/integration/test_stages.py`, `tests/integration/test_status.py`, `tests/integration/test_supervisor_rework.py`, `tests/integration/test_ticket_write_serialization.py`, `tests/integration/test_tickets.py`, `tests/integration/test_triage.py`, `tests/integration/test_watch.py`.
  - Integration tests that read lifted run, check, or review artifacts from `main`: `tests/integration/test_merge_model_resolve.py`, `tests/integration/test_second_problems.py`, `tests/integration/test_bug_gate.py`, `tests/integration/test_inbox.py` (read `run.md`, `checks.json` and `review.md` from the worktree outbox), and `tests/integration/test_image_candidates_select.py` (create `run.md` in the ticket worktree, not the main checkout).
  - Integration tests that read lifted harvests from `main`: `tests/integration/test_kill_cli_activation.py`, `tests/integration/test_kill_failure_suppression.py`, `tests/integration/test_ladder.py`, `tests/integration/test_restart_timers.py`, `tests/integration/test_serve_admission.py`, `tests/integration/test_storm_notification_activation.py`, `tests/integration/test_watchdog_activation.py` (read the worktree harvest before cleanup or through the captured outbox, and assert no harvest commit or harvest lift completion is created).
  - `tests/integration/test_reliability_battery.py`: mutate the outbox artifacts the harness captures (instead of main-checkout harvest and run files) so missing and tampered evidence is still exercised.
  - Standing read-only verification tests (already at HEAD, no edits needed): `tests/integration/test_fileless_pipeline_e2e.py`, `tests/integration/test_engine_text_verbs.py`, `tests/unit/test_main_help.py`, and `tests/unit/test_help.py`.

Out:
- Modifying `CLAUDE.md` or `AGENTS.md` (verified at HEAD that neither file mentions `intake`, `lift_outbox`, `lift_prior_diff`, or `lifted_report_paths`, and no behavioral conduct rule is added, changed, or removed by this ticket).
- Modifying `README.md` or `vscode-clutchwork/README.md` (neither mentions intake wording, so no edits are needed there).
- Modifying `clutch/pipeline.py` or `tests/integration/test_fileless_pipeline_e2e.py` (both already delivered by `fileless-ticket-handoff-pipeline` and read-only here).
- Modifying `clutch/specs/ask/author.md` (prompt spec updates require a separate version-bumped ticket; not changed here).
- Deleting historical `tickets/` files in this repository.
- Removing `INTAKE_SIGNAL` historical journal event folding in `clutch/status.py`, `clutch/drain.py`, `clutch/stats.py`, and `clutch/roadmap.py`.
- Preserving prior-attempt findings after worktree removal (already filed as box-001222; not folded in here).

## Scope fence
- clutch/tickets.py
- clutch/stages.py
- clutch/merge.py
- clutch/mergequeue.py
- clutch/runner.py
- clutch/daemon.py
- clutch/drain.py
- clutch/serve.py
- clutch/__main__.py
- clutch/mcp.py
- clutch/observe.py
- clutch/status.py
- clutch/help.py
- docs/how-clutch-works.md
- clutch/docs/host-authoring.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- tests/unit/test_intake_and_lift_retired.py
- tests/unit/test_intake_plan.py
- tests/unit/test_intake_scope.py
- tests/unit/test_lift_decision.py
- tests/unit/test_runner_verdict_intake_refused.py
- tests/unit/test_serve_scan_intake_refused.py
- tests/integration/test_intake_keeps_draft.py
- tests/integration/test_intake_scope.py
- tests/regress_review_intakes_own_stem.py
- tests/approval.py
- tests/daemon_helpers.py
- tests/drain_helpers.py
- tests/loop_helpers.py
- tests/harness/daemon_soak.py
- tests/harness/host_loop.py
- tests/harness/reliability_battery.py
- tests/regress_serve_parallel_admission.py
- tests/regress_serve_scan_head.py
- tests/regress_serve_scan_watch_off_exclusive.py
- tests/unit/test_admission_facts.py
- tests/unit/test_artifacts_harvest_cost_source.py
- tests/unit/test_boundary_contract_shape.py
- tests/unit/test_conflict_rerun_swap.py
- tests/unit/test_daemon_helpers.py
- tests/unit/test_diagnosis_panel_use.py
- tests/unit/test_drain_no_roadmap.py
- tests/unit/test_drain_report_intake.py
- tests/unit/test_gate_report_duration.py
- tests/unit/test_git_commit.py
- tests/unit/test_harvest_redaction.py
- tests/unit/test_images_gate.py
- tests/unit/test_key_scope.py
- tests/unit/test_mcp_control_and_tickets.py
- tests/unit/test_menu_admission.py
- tests/unit/test_mergequeue_retained_ticket.py
- tests/unit/test_meta_drift_check.py
- tests/unit/test_reject_reason_paths.py
- tests/unit/test_review_panel_use.py
- tests/unit/test_runner_attempt_manifest.py
- tests/unit/test_runner_verdict_reread.py
- tests/unit/test_serve_idle_poll.py
- tests/unit/test_serve_scan_head.py
- tests/unit/test_serve_scan_watch_locks.py
- tests/unit/test_spool_store_switch.py
- tests/unit/test_stages_conflict_rerun_inputs.py
- tests/unit/test_stages_render_check.py
- tests/unit/test_supervise_idle_hooks.py
- tests/unit/test_supervise_idle_point.py
- tests/unit/test_supervisor_trigger.py
- tests/unit/test_ticket_budget_limits.py
- tests/unit/test_ticket_lint_host_hygiene.py
- tests/unit/test_ticket_write_consumers_runner.py
- tests/unit/test_verdict_extension.py
- tests/unit/test_verdict_menu_parity.py
- tests/integration/test_author.py
- tests/integration/test_bug_gate.py
- tests/integration/test_check_meta_fill_stage.py
- tests/integration/test_cli.py
- tests/integration/test_conflict_rerun_swap.py
- tests/integration/test_control_cli.py
- tests/integration/test_daemon_composition.py
- tests/integration/test_daemon_soak_runner.py
- tests/integration/test_diagnose.py
- tests/integration/test_drain.py
- tests/integration/test_drain_upgrade.py
- tests/integration/test_harvest.py
- tests/integration/test_harvest_cost_source.py
- tests/integration/test_harvest_orphans.py
- tests/integration/test_host_loop.py
- tests/integration/test_image_candidates_select.py
- tests/integration/test_inbox.py
- tests/integration/test_kill_cli_activation.py
- tests/integration/test_kill_failure_suppression.py
- tests/integration/test_ladder.py
- tests/integration/test_lint_verb.py
- tests/integration/test_menu_verb_parity.py
- tests/integration/test_merge.py
- tests/integration/test_merge_admission_owner.py
- tests/integration/test_merge_model_resolve.py
- tests/integration/test_mergequeue.py
- tests/integration/test_provider_cooldown_failover.py
- tests/integration/test_reliability_battery.py
- tests/integration/test_restart_timers.py
- tests/integration/test_review_command.py
- tests/integration/test_scan_owners.py
- tests/integration/test_scorecard.py
- tests/integration/test_second_problems.py
- tests/integration/test_serve_admission.py
- tests/integration/test_serve_lifecycle.py
- tests/integration/test_serve_scan_head.py
- tests/integration/test_serve_scan_watch_overlap.py
- tests/integration/test_stages.py
- tests/integration/test_status.py
- tests/integration/test_storm_notification_activation.py
- tests/integration/test_supervisor_rework.py
- tests/integration/test_ticket_write_serialization.py
- tests/integration/test_tickets.py
- tests/integration/test_triage.py
- tests/integration/test_watch.py
- tests/integration/test_watchdog_activation.py

## Acceptance criteria
1. `clutch.tickets` omits `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` (`hasattr` returns `False`, not a function or class); `clutch.status` omits `intake_stray_admission`; `lint_tickets`, `run_admission`, and `review_admission` signatures omit their removed parameters (`pending_fn`, `porcelain_fn`, `intake_claims_fn`; `intake_decision`, `stray`; and `intake_decision`, `stray`, `pending` respectively); `clutch.stages` omits `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision`; and `clutch.merge` omits `lifted_report_paths`, checked by `./dev.py test tests/unit/test_intake_and_lift_retired.py::test_tickets_and_status_intake_symbols_removed tests/unit/test_intake_and_lift_retired.py::test_stages_and_merge_lift_symbols_removed`.
2. Legacy v1 `clutch/merge.py::write_squash` admits an empty branch diff (`commit=None`, zero lift commits) when the worktree outbox holds a schema-valid `KNOWN_ARTIFACTS` report (`review-baseline-report.json`) and `dirty_code` is empty, and raises `ValueError` matching `"report admission requires a schema-valid registered report in the worktree outbox"` when only `checks.json`/`run.md` exist, when the report fails schema validation (`ArtifactInvalid` caught and converted), or when `dirty_code` is non-empty; `clutch/stages.py::served_review` reads `review.md` from the worktree outbox, returns `(provider, model)` when it matches the journaled approving `llm/.../review` call, and returns `(None, None)` when missing or tampered; and target repositories with zero Clutch files and zero conduct-file markers pass all Check and Merge gates (`clutch/stages.py::CHECK_GATES` on an empty directory passes with a valid `run_record` and fails when `run_record=None`, and the standing `tests/integration/test_fileless_pipeline_e2e.py` exercises `clutch/pipeline.py::run_fileless_ticket` + `merge_squash` with zero lift commits and 1 squash commit on target `main`), checked by `./dev.py test tests/unit/test_intake_and_lift_retired.py::test_write_squash_empty_diff_admits_worktree_report_without_lift tests/unit/test_intake_and_lift_retired.py::test_served_review_reads_worktree_outbox_and_rejects_tampered_review tests/unit/test_intake_and_lift_retired.py::test_check_gates_pass_without_clutch_files_or_markers tests/integration/test_fileless_pipeline_e2e.py`.
3. Every surviving fenced unit test, CLI help and engine-text test (`test_main_help.py`, `test_help.py`, `test_engine_text_verbs.py::test_no_engine_text_names_dev_py`), and the core integration suites (`test_tickets.py`, `test_stages.py`, `test_merge.py`, `test_merge_admission_owner.py`, `test_mergequeue.py`, `test_watch.py`, `test_drain.py`, `test_drain_upgrade.py`, `test_serve_lifecycle.py`, `test_serve_scan_watch_overlap.py`, plus the worktree-outbox readers `test_merge_model_resolve.py`, `test_second_problems.py`, `test_bug_gate.py`, `test_inbox.py`, `test_image_candidates_select.py`, `test_kill_cli_activation.py`, `test_kill_failure_suppression.py`, `test_ladder.py`, `test_restart_timers.py`, `test_serve_admission.py`, `test_storm_notification_activation.py`, `test_watchdog_activation.py`, `test_reliability_battery.py`) pass with zero surviving `tickets.intake` or `lift_outbox` / `lift_prior_diff` / `lifted_report_paths` calls and zero lift/intake commits created during runs, checked by `./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` and the test suites in `## Verification`.

## Verification
```
./dev.py test tests/unit/test_intake_and_lift_retired.py tests/unit/test_main_help.py tests/unit/test_help.py tests/unit/test_admission_facts.py tests/unit/test_artifacts_harvest_cost_source.py tests/unit/test_boundary_contract_shape.py tests/unit/test_conflict_rerun_swap.py tests/unit/test_daemon_helpers.py tests/unit/test_diagnosis_panel_use.py tests/unit/test_drain_no_roadmap.py tests/unit/test_drain_report_intake.py tests/unit/test_gate_report_duration.py tests/unit/test_git_commit.py tests/unit/test_harvest_redaction.py tests/unit/test_images_gate.py tests/unit/test_key_scope.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_menu_admission.py tests/unit/test_mergequeue_retained_ticket.py tests/unit/test_meta_drift_check.py tests/unit/test_reject_reason_paths.py tests/unit/test_review_panel_use.py tests/unit/test_runner_attempt_manifest.py tests/unit/test_runner_verdict_reread.py tests/unit/test_serve_idle_poll.py tests/unit/test_serve_scan_head.py tests/unit/test_serve_scan_watch_locks.py tests/unit/test_spool_store_switch.py tests/unit/test_stages_conflict_rerun_inputs.py tests/unit/test_stages_render_check.py tests/unit/test_supervise_idle_hooks.py tests/unit/test_supervise_idle_point.py tests/unit/test_supervisor_trigger.py tests/unit/test_ticket_budget_limits.py tests/unit/test_ticket_lint_host_hygiene.py tests/unit/test_ticket_write_consumers_runner.py tests/unit/test_verdict_extension.py tests/unit/test_verdict_menu_parity.py
./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_tickets.py tests/integration/test_stages.py tests/integration/test_merge.py tests/integration/test_merge_admission_owner.py tests/integration/test_mergequeue.py tests/integration/test_watch.py tests/integration/test_drain.py tests/integration/test_drain_upgrade.py tests/integration/test_serve_lifecycle.py tests/integration/test_serve_scan_watch_overlap.py
./dev.py test tests/integration/test_merge_model_resolve.py tests/integration/test_second_problems.py tests/integration/test_bug_gate.py tests/integration/test_inbox.py tests/integration/test_image_candidates_select.py tests/integration/test_kill_cli_activation.py tests/integration/test_kill_failure_suppression.py tests/integration/test_ladder.py tests/integration/test_restart_timers.py tests/integration/test_serve_admission.py tests/integration/test_storm_notification_activation.py tests/integration/test_watchdog_activation.py tests/integration/test_reliability_battery.py
```

## Definition of rejected
- Any deleted symbol (`clutch.tickets.{intake, intake_pending, _intake_plan_stem, _intake_claims, _intake_stray, _pending, IntakeResult, IntakeRefused}`, `clutch.status.intake_stray_admission`, `clutch.stages.{lift_outbox, lift_prior_diff, _lift_files, _lift_decision}`, or `clutch.merge.lifted_report_paths`) survives (historical `INTAKE_SIGNAL`, `_porcelain`, and `Status.intake` are intentionally retained).
- Any compat shim or stub is left behind for `intake` or `lift_outbox`.
- `tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` fails.
- Any test in `tests/unit/test_intake_and_lift_retired.py` spawns a subprocess, opens a socket, or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 30m
- stuck: 60m