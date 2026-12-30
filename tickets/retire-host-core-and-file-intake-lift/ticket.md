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
- clutch/pipeline.py::run_fileless_ticket
- tests/integration/test_fileless_pipeline_e2e.py::test_fileless_retry

## On-demand
- clutch/runner.py
- clutch/daemon.py

## Goal / Why
Deliver the lift half of part 3 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`, building on the already-merged `retire-host-core-and-file-intake-hostfiles`, `retire-host-core-and-file-intake-commit-lock`, and `retire-host-core-and-file-intake-intake`): delete cross-branch `lift` commits (`lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, `_lift_decision`) from the engine, remove all lift-commit callers across `runner`, `daemon`, `stages`, `merge`, and `mergequeue`, read worktree outbox artifacts (`run.md`, `review.md`, registered reports, `harvest.json`) directly from the worktree instead of expecting them to be lifted onto `main`, and verify that target repositories with zero Clutch files or conduct-file markers pass all Check and Merge gates cleanly.

## Boundary contract
### Cross-branch lift retirement (`clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/runner.py`, `clutch/daemon.py`)
- disposition: replace
- owner: clutch/stages.py, clutch/merge.py, clutch/mergequeue.py
- consumers: `clutch/runner.py`, `clutch/daemon.py`, unit and integration tests
- observable change: Delete `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` from `clutch/stages.py`, and delete `lifted_report_paths` from `clutch/merge.py` (keeping `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged because `attempt` is still used by callers and effect keys). Update `stages.gather_safety_evidence`, `stages.gather_evidence`, `stages.served_review`, `merge.read_candidate`, `merge.write_squash`, `mergequeue.MergeQueue.retained_ticket`, and `runner.drive` to read worktree outbox artifacts (`run.md`, `review.md`, registered `KNOWN_ARTIFACTS` reports, `harvest.json`) directly from `ctx.worktree(stem)` instead of lifted copies on `main`, while preserving `served_review`'s binding of `review.md` to the journaled approving `llm/{stem}/{attempt}/review/...` call. Remove all `lift_outbox(...)` / `lift_prior_diff(...)` calls across `clutch/runner.py`, `clutch/daemon.py`, `clutch/stages.py`, `clutch/merge.py`, and `clutch/mergequeue.py`. `clutch/pipeline.py` is read-only here and already delivers the fileless execution and single-squash-merge path (`run_fileless_ticket` / `merge_squash`).
- compatibility: Breaking removal of cross-branch `lift` commits onto `main` as planned in `docs/workspace-mcp-plan.md` Phase 3; all in-repo callers, docs, and tests are updated in this change with zero compat shims.
- acceptance: `clutch.stages` exports none of `lift_outbox`, `lift_prior_diff`, `_lift_files`, or `_lift_decision`; `clutch.merge` exports no `lifted_report_paths`; `stages.served_review` binds worktree `review.md` to the journaled approving `llm/.../review` call and returns `(None, None)` when missing or tampered; legacy v1 `merge.write_squash` admits empty-diff report tickets from the worktree outbox only when at least one schema-valid `KNOWN_ARTIFACTS` report (`review-baseline-report.json`) is present and `dirty_code` is empty (converting `ArtifactInvalid` to `ValueError`), with zero lift commits; and zero-Clutch-files Check and Merge gates (`clutch/stages.py::CHECK_GATES` on an empty directory and the standing `tests/integration/test_fileless_pipeline_e2e.py`) pass with zero lift commits and 1 squash commit on `main`.
- tests: `tests/unit/test_outbox_lift_retired.py`, `tests/integration/test_fileless_pipeline_e2e.py` (existing standing E2E test, read-only), `tests/unit/test_main_help.py`, `tests/unit/test_help.py`, and `tests/integration/test_engine_text_verbs.py` (existing standing tests, read-only), plus the updated fenced unit and integration suites
- post-merge source of truth: `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py` (with `clutch/pipeline.py` as the existing read-only fileless pipeline)

## Scope in / Scope out
In:
- `clutch/stages.py`: delete `_lift_decision`, `_lift_files`, `lift_outbox`, and `lift_prior_diff`; remove all `await lift_outbox(...)` calls in `write_diagnosis`, `run_implement`, `run_check` (removing the `try: await lift_outbox(...) except (ArtifactInvalid, GitError)` block while still writing `checks.json` to the worktree outbox), and `run_review`; in `gather_safety_evidence`, read `run_md = ctx.worktree(stem) / artifact_path(stem, RUN_FILE)` instead of `ctx.repo / ...`; in `gather_evidence`, compute `reports` directly from `[p.relative_to(worktree).as_posix() for p in _registered_files(outbox)]` (`_registered_files` filters by `p.name in KNOWN_ARTIFACTS`, which contains only `review-baseline-report.json` and excludes `run.md` and `checks.json`) instead of `_lift_files` or `lifted_report_paths`; in `served_review`, read `review_md = ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` directly (returning `(None, None)` if the file does not exist) instead of looking up `ticket-plane/{stem}/{attempt}/review` lift commits on `main`, and keep the exact journaled call-binding checks (`ApprovedInvoice`, `review.stem == stem`, `review.reviewed_sha == reviewed`, and matching the latest `llm/{stem}/{attempt}/review/{attempt}/[1-9][0-9]*` completion's `verdict == "approve"`, `summary`, `findings`, `provider`, and `model`, returning `(None, None)` on any tampering or mismatch).
- `clutch/merge.py`: delete `lifted_report_paths`; add `ArtifactInvalid`, `_registered_files`, and `_validate_reports` to the existing top-level `from clutch.stages import (...)` import (which already imports `KNOWN_ARTIFACTS` and `dirty_code`, introducing no circular import); in `read_candidate`, read `review_md = ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` instead of `ctx.repo / ...`, and update `CorrectnessReviewGate`'s missing-file message to `"no review.md in worktree outbox"` and `NoTicketPlaneLeakGate`'s paved road to `"leave outbox files uncommitted in the worktree outbox"`; retain `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged. In this legacy v1 `write_squash` path (distinct from the fileless `clutch/pipeline.py::merge_squash`), for an empty branch diff (`not await ctx.git.diff_names(ctx.repo, MAIN, stem)`):
  1. Compute `reports = _registered_files(ctx.worktree(stem) / TICKETS_DIR / stem)` (only files whose filename is in `KNOWN_ARTIFACTS`, so `run.md` and `checks.json` never count as registered reports).
  2. If `not reports` or `await dirty_code(ctx, stem)`: raise `ValueError("report admission requires a schema-valid registered report in the worktree outbox and a clean code tree; rerun Check with a registered Verification report")`.
  3. Validate `reports` with `_validate_reports(reports)` inside `try ... except ArtifactInvalid as exc:`, re-raising the same `ValueError(...)` `from exc`.
  4. Otherwise return `{"commit": None}`.
- `clutch/mergequeue.py`: in `MergeQueue.retained_ticket`, remove the `ticket-plane/{stem}/{receipt['attempt']}/review` lift lookup; read `ticket_path(stem)` from `main`, read `review.md` from `ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` (raising `ValueError(road)` when missing or invalid), and preserve the existing `stages.served_review(ctx, stem, receipt["attempt"], receipt["reviewed_sha"]) != (receipt["review_provider"], receipt["review_model"])` check whenever `receipt` carries `review_provider` or `review_model`.
- `clutch/runner.py`: remove the `lift_outbox` import and calls (`rework-proposal` and `harvest` lifts); in `drive`, read `harvest_file = ctx.worktree(ticket.stem) / harvest_path(ticket.stem, run.attempt)` and `record_path = ctx.worktree(ticket.stem) / artifact_path(ticket.stem, RUN_FILE)` (falling back to `None` when absent).
- `clutch/daemon.py`: remove `lift_prior_diff` import and call in `consume_conflict_rerun`.
- Update docs to remove descriptions of cross-branch outbox `lift` commits (keeping all `clutch/` files free of `dev.py` mentions): `docs/how-clutch-works.md` outbox-lift descriptions; `clutch/docs/host-running.md` and `clutch/docs/host-contract.md` outbox-lift wording in the verb table and ticket-plane sections.
- Create `tests/unit/test_outbox_lift_retired.py` (uses `tmp_path` only and `tests/git_fake.py::GitFake`, zero subprocesses or sockets):
  - `test_stages_and_merge_lift_symbols_removed`: `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` are absent from `clutch.stages`, and `lifted_report_paths` is absent from `clutch.merge`.
  - `test_write_squash_empty_diff_admits_worktree_report_without_lift`: drives legacy v1 `clutch/merge.py::write_squash` with `GitFake` and a `tmp_path` worktree: asserts (a) an empty branch diff succeeds with `commit=None` and zero lift commits when `worktree / tickets/<stem>/review-baseline-report.json` is schema-valid and `dirty_code` is empty; (b) raises `ValueError` matching `"report admission requires a schema-valid registered report in the worktree outbox"` when only `checks.json` and/or `run.md` exist; (c) catches `ArtifactInvalid` and raises the same `ValueError` when `review-baseline-report.json` is malformed JSON/schema; and (d) raises the same `ValueError` when `dirty_code` reports an untracked/modified code file.
  - `test_served_review_reads_worktree_outbox_and_rejects_tampered_review`: drives `clutch/stages.py::served_review` with a `tmp_path` worktree and a journaled approving `llm/{stem}/{attempt}/review/{attempt}/1` completion event: asserts `(provider, model)` is returned when the worktree `review.md` matches the journaled call, and `(None, None)` when `review.md` is missing or its `summary` or `model` is tampered with after approval.
  - `test_check_gates_pass_without_clutch_files_or_markers`: constructs `stages.Evidence(stem="demo", head_sha="a" * 40, claimed="ok", scope_fence=["app.py"], changed_files=["app.py"], inserted_lines=1, verification=[], run_record=valid_run_record)` (where `valid_run_record` contains the 6 required `run.md` sections with `## Outcome\nok`) and runs `gates.run_gates(stages.CHECK_GATES, evidence, tmp_path)` on an empty `tmp_path` directory, asserting `result.passed is True` and `result.findings == []` (and `result.passed is False` when `run_record=None`).
- Delete `tests/unit/test_lift_decision.py`.
- Update every remaining fenced helper, reproducer, and test that imports or monkeypatches `lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, or `_lift_decision`, or asserts lift commits or lifted `review.md` / `run.md` / `checks.json` / `harvest.json` on `main`: delete a test whose sole purpose is asserting a cross-branch lift commit (`clutch(<stem>): run-record|checks|review|diagnosis|rework-proposal|harvest|prior-diff`), and rewrite a surviving test to assert no lift commit is created and that outbox artifacts are read from the worktree outbox (before worktree cleanup, or through the harness's captured outbox). Specifically:
  - `tests/unit/test_daemon_helpers.py`: `test_approve` asserts `approve` writes the worktree `review.md` and creates no review commit.
  - `tests/unit/test_mergequeue_retained_ticket.py`: write the approval into the fixture worktree; read the ticket from `main` and test worktree review integrity.
  - `tests/unit/test_supervisor_trigger.py`: when dropping `monkeypatch.setattr(runner, "lift_outbox", lift)` from `rig`, keep `rig` returning a 4-tuple `(ctx, ticket, rework, <fourth value>)` because the unfenced `tests/unit/test_runner_fence_gap_terminal.py`, `tests/unit/test_runner_rework_findings_terminal.py`, and `tests/unit/test_supervise_merge_route.py` unpack 4 values; rewrite in-file callers that use `lift.assert_*` / `lift.side_effect` to assert `rework.md` is written to the worktree outbox with no lift.
  - `tests/integration/test_merge_model_resolve.py`, `tests/integration/test_second_problems.py`, `tests/integration/test_bug_gate.py`, `tests/integration/test_inbox.py`: read `run.md`, `checks.json` and `review.md` from the worktree outbox; `tests/integration/test_image_candidates_select.py`: create `run.md` in the ticket worktree, not the main checkout.
  - `tests/integration/test_kill_cli_activation.py`, `tests/integration/test_kill_failure_suppression.py`, `tests/integration/test_ladder.py`, `tests/integration/test_restart_timers.py`, `tests/integration/test_serve_admission.py`, `tests/integration/test_storm_notification_activation.py`, `tests/integration/test_watchdog_activation.py`: read the worktree harvest before cleanup or through the captured outbox, and assert no harvest commit or harvest lift completion is created.
  - `tests/integration/test_reliability_battery.py`: mutate the outbox artifacts the harness captures (instead of main-checkout harvest and run files) so missing and tampered evidence is still exercised.
  - Keep every shared helper's return shape unchanged; grep `tests/` for importers of each helper you edit.

Out:
- Any file-intake change (`tickets.intake`, `status` admission parameters; delivered by `retire-host-core-and-file-intake-intake`).
- Modifying `CLAUDE.md` or `AGENTS.md` (neither mentions `lift_outbox`, `lift_prior_diff`, or `lifted_report_paths`, and no conduct rule changes).
- Modifying `README.md` or `vscode-clutchwork/README.md`.
- Modifying `clutch/pipeline.py`, `tests/integration/test_fileless_pipeline_e2e.py`, or `clutch/specs/ask/author.md`.
- Deleting historical `tickets/` files in this repository.
- Preserving prior-attempt findings after worktree removal (already filed as box-001222).

## Scope fence
- clutch/stages.py
- clutch/merge.py
- clutch/mergequeue.py
- clutch/runner.py
- clutch/daemon.py
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- tests/unit/test_outbox_lift_retired.py
- tests/unit/test_lift_decision.py
- tests/approval.py
- tests/daemon_helpers.py
- tests/loop_helpers.py
- tests/harness/daemon_soak.py
- tests/harness/host_loop.py
- tests/harness/reliability_battery.py
- tests/unit/test_artifacts_harvest_cost_source.py
- tests/unit/test_conflict_rerun_swap.py
- tests/unit/test_daemon_helpers.py
- tests/unit/test_diagnosis_panel_use.py
- tests/unit/test_gate_report_duration.py
- tests/unit/test_harvest_redaction.py
- tests/unit/test_images_gate.py
- tests/unit/test_key_scope.py
- tests/unit/test_mergequeue_retained_ticket.py
- tests/unit/test_meta_drift_check.py
- tests/unit/test_reject_reason_paths.py
- tests/unit/test_review_panel_use.py
- tests/unit/test_runner_attempt_manifest.py
- tests/unit/test_serve_idle_poll.py
- tests/unit/test_spool_store_switch.py
- tests/unit/test_stages_conflict_rerun_inputs.py
- tests/unit/test_stages_render_check.py
- tests/unit/test_supervise_idle_point.py
- tests/unit/test_supervisor_trigger.py
- tests/unit/test_ticket_lint_host_hygiene.py
- tests/unit/test_verdict_extension.py
- tests/integration/test_author.py
- tests/integration/test_bug_gate.py
- tests/integration/test_check_meta_fill_stage.py
- tests/integration/test_conflict_rerun_swap.py
- tests/integration/test_control_cli.py
- tests/integration/test_daemon_soak_runner.py
- tests/integration/test_diagnose.py
- tests/integration/test_drain.py
- tests/integration/test_harvest.py
- tests/integration/test_harvest_cost_source.py
- tests/integration/test_harvest_orphans.py
- tests/integration/test_host_loop.py
- tests/integration/test_image_candidates_select.py
- tests/integration/test_inbox.py
- tests/integration/test_kill_cli_activation.py
- tests/integration/test_kill_failure_suppression.py
- tests/integration/test_ladder.py
- tests/integration/test_merge.py
- tests/integration/test_merge_admission_owner.py
- tests/integration/test_merge_model_resolve.py
- tests/integration/test_mergequeue.py
- tests/integration/test_reliability_battery.py
- tests/integration/test_restart_timers.py
- tests/integration/test_scan_owners.py
- tests/integration/test_scorecard.py
- tests/integration/test_second_problems.py
- tests/integration/test_serve_admission.py
- tests/integration/test_stages.py
- tests/integration/test_status.py
- tests/integration/test_storm_notification_activation.py
- tests/integration/test_supervisor_rework.py
- tests/integration/test_ticket_write_serialization.py
- tests/integration/test_triage.py
- tests/integration/test_watchdog_activation.py

## Acceptance criteria
1. `clutch.stages` omits `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision`, and `clutch.merge` omits `lifted_report_paths`, checked by `./dev.py test tests/unit/test_outbox_lift_retired.py::test_stages_and_merge_lift_symbols_removed`.
2. Legacy v1 `clutch/merge.py::write_squash` admits an empty branch diff (`commit=None`, zero lift commits) when the worktree outbox holds a schema-valid `KNOWN_ARTIFACTS` report and `dirty_code` is empty, and raises `ValueError` matching `"report admission requires a schema-valid registered report in the worktree outbox"` when only `checks.json`/`run.md` exist, when the report fails schema validation, or when `dirty_code` is non-empty; `clutch/stages.py::served_review` reads `review.md` from the worktree outbox, returns `(provider, model)` when it matches the journaled approving call, and `(None, None)` when missing or tampered; and target repositories with zero Clutch files and zero conduct-file markers pass all Check and Merge gates, checked by `./dev.py test tests/unit/test_outbox_lift_retired.py::test_write_squash_empty_diff_admits_worktree_report_without_lift tests/unit/test_outbox_lift_retired.py::test_served_review_reads_worktree_outbox_and_rejects_tampered_review tests/unit/test_outbox_lift_retired.py::test_check_gates_pass_without_clutch_files_or_markers tests/integration/test_fileless_pipeline_e2e.py`.
3. Every surviving fenced unit test, the unfenced importers of `tests/unit/test_supervisor_trigger.py::rig`, the CLI help and engine-text tests, and the fenced integration suites pass with zero surviving `lift_outbox` / `lift_prior_diff` / `lifted_report_paths` calls and zero lift commits created during runs, checked by `./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` and the test suites in `## Verification`.

## Verification
```
./dev.py test tests/unit/test_outbox_lift_retired.py tests/unit/test_main_help.py tests/unit/test_help.py tests/unit/test_artifacts_harvest_cost_source.py tests/unit/test_conflict_rerun_swap.py tests/unit/test_daemon_helpers.py tests/unit/test_diagnosis_panel_use.py tests/unit/test_gate_report_duration.py tests/unit/test_harvest_redaction.py tests/unit/test_images_gate.py tests/unit/test_key_scope.py tests/unit/test_mergequeue_retained_ticket.py tests/unit/test_meta_drift_check.py tests/unit/test_reject_reason_paths.py tests/unit/test_review_panel_use.py tests/unit/test_runner_attempt_manifest.py tests/unit/test_serve_idle_poll.py tests/unit/test_spool_store_switch.py tests/unit/test_stages_conflict_rerun_inputs.py tests/unit/test_stages_render_check.py tests/unit/test_supervise_idle_point.py tests/unit/test_supervisor_trigger.py tests/unit/test_runner_fence_gap_terminal.py tests/unit/test_runner_rework_findings_terminal.py tests/unit/test_supervise_merge_route.py tests/unit/test_ticket_lint_host_hygiene.py tests/unit/test_verdict_extension.py
./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_stages.py tests/integration/test_merge.py tests/integration/test_merge_admission_owner.py tests/integration/test_mergequeue.py tests/integration/test_drain.py
./dev.py test tests/integration/test_merge_model_resolve.py tests/integration/test_second_problems.py tests/integration/test_bug_gate.py tests/integration/test_inbox.py tests/integration/test_image_candidates_select.py tests/integration/test_kill_cli_activation.py tests/integration/test_kill_failure_suppression.py tests/integration/test_ladder.py tests/integration/test_restart_timers.py tests/integration/test_serve_admission.py tests/integration/test_storm_notification_activation.py tests/integration/test_watchdog_activation.py tests/integration/test_reliability_battery.py
```

## Definition of rejected
- Any deleted symbol (`clutch.stages.{lift_outbox, lift_prior_diff, _lift_files, _lift_decision}` or `clutch.merge.lifted_report_paths`) survives.
- Any compat shim or stub is left behind for `lift_outbox`.
- `tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` fails.
- Any test in `tests/unit/test_outbox_lift_retired.py` spawns a subprocess, opens a socket, or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 30m
- stuck: 60m