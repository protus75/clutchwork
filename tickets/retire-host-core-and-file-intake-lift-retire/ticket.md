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
- retire-host-core-and-file-intake-journal-evidence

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
- clutch/triage.py
- clutch/retro.py
- clutch/stats.py
- clutch/training.py::render
- clutch/artifacts.py::DiagnosisReply
- clutch/observe.py::snapshot
- tests/unit/test_training_export_kinds.py
- tests/unit/test_observe_step_session.py
- tests/integration/test_fileless_pipeline_e2e.py::test_fileless_retry
- tests/integration/test_merge.py::test_a_rerun_worktree_with_lifted_tracked_copies_is_restored_and_merges
- tests/regression/mergequeue_reset_branch_on_incomplete_admit.py::BranchGit
- tests/regression/mergequeue_reset_branch_on_incomplete_admit.py::admission_rig
- tests/unit/test_mergequeue_reset_on_incomplete_admit.py
- tests/regression/test_mergequeue_external_main_move.py::exercise
- tests/unit/test_mergequeue_external_main_move.py

## On-demand
- clutch/runner.py
- clutch/daemon.py

## Goal / Why
Deliver the lift half of part 3 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`). It builds on the merged `retire-host-core-and-file-intake-hostfiles`, `retire-host-core-and-file-intake-commit-lock`, and `retire-host-core-and-file-intake-intake`, and on `retire-host-core-and-file-intake-journal-evidence`, which moved triage, retro, and stats to journaled `check_invoice` and `review_record` signals. This ticket deletes cross-branch `lift` commits (`lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, `_lift_decision`) from the engine. It removes every lift-commit caller across `runner`, `daemon`, `stages`, `merge`, and `mergequeue`, reads worktree outbox artifacts (`run.md`, `review.md`, registered reports, `harvest.json`) directly from the worktree instead of expecting them on `main`, re-sources `clutch/training.py` diagnosis export from evidence-store `diagnose` replies instead of main-checkout `diagnosis.json`, and drops main-checkout outbox file mapping in `clutch/observe.py` step paths. It also verifies that target repositories with zero Clutch files or conduct-file markers pass all Check and Merge gates cleanly.

## Boundary contract
### Cross-branch lift retirement (`clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/training.py`, `clutch/observe.py`)
- disposition: replace
- owner: clutch/stages.py, clutch/merge.py, clutch/mergequeue.py, clutch/training.py, clutch/observe.py
- consumers: `clutch/runner.py`, `clutch/daemon.py`, `clutch/__main__.py`, `vscode-clutchwork/`, `clutch/ui/`, unit and integration tests
- observable change: Delete `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` from `clutch/stages.py`, and delete `lifted_report_paths` from `clutch/merge.py`. Keep `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged, because callers and effect keys still use `attempt`. Update `stages.gather_safety_evidence`, `stages.gather_evidence`, `stages.served_review`, `merge.read_candidate`, `merge.write_squash`, `mergequeue.MergeQueue.retained_ticket`, and `runner.drive` to read worktree outbox artifacts (`run.md`, `review.md`, registered `KNOWN_ARTIFACTS` reports, `harvest.json`) directly from `ctx.worktree(stem)` instead of lifted copies on `main`. `served_review` must still bind `review.md` to the journaled approving `llm/{stem}/{attempt}/review/...` call. Remove all `lift_outbox(...)` and `lift_prior_diff(...)` calls across `clutch/runner.py`, `clutch/daemon.py`, `clutch/stages.py`, `clutch/merge.py`, and `clutch/mergequeue.py`. In `clutch/training.py::render`, re-source `"diagnosis"` records from the `diagnose` LLM call's evidence-store assistant reply (`_reply_text(store, key, start)`, validated via `DiagnosisReply.model_validate_json(unwrap_fence(reply))`) instead of reading `repo / artifact_path(stem, DIAGNOSIS_FILE)`. In `clutch/observe.py::snapshot`, map ticket step `path` directly to `tickets/<stem>/ticket.md` (or `None` if absent) instead of probing main-checkout `run.md`, `checks.json`, `review.md`, or `diagnosis.json`. In `stages`, the `check_invoice` and `review_record` signals stay where they are: `check_invoice` is appended after the Check run's own admission checks succeed (the `ArtifactInvalid` refusal from `_validate_reports` on registered reports still refuses and journals none), and `review_record` is appended after `review.md` is written. `clutch/pipeline.py` is read-only here. It already delivers the fileless execution and single-squash-merge path (`run_fileless_ticket` / `merge_squash`).
- compatibility: Breaking removal of cross-branch `lift` commits onto `main`, as planned in `docs/workspace-mcp-plan.md` Phase 3. All in-repo callers, docs, and tests are updated in this change with zero compat shims.
- acceptance: `clutch.stages` exports none of `lift_outbox`, `lift_prior_diff`, `_lift_files`, or `_lift_decision`, and `clutch.merge` exports no `lifted_report_paths`. `stages.served_review` binds worktree `review.md` to the journaled approving `llm/.../review` call and returns `(None, None)` when it is missing or tampered. Legacy v1 `merge.write_squash` admits empty-diff report tickets from the worktree outbox only when at least one schema-valid `KNOWN_ARTIFACTS` report (`review-baseline-report.json`) is present and `dirty_code` is empty, converting `ArtifactInvalid` to `ValueError`, with zero lift commits. Zero-Clutch-files Check and Merge gates (`clutch/stages.py::CHECK_GATES` on an empty directory and the standing `tests/integration/test_fileless_pipeline_e2e.py`) pass with zero lift commits and 1 squash commit on `main`. Triage escape attribution, the retro scorecard, and stats still produce matches and invoices from real production evidence. `clutch/training.py::render` exports `diagnosis` records from evidence-store `diagnose` replies without reading `diagnosis.json` from the main checkout, and `clutch/observe.py::snapshot` resolves ticket step paths directly to `ticket.md` (or `None`) without probing main-checkout outbox files.
- tests: `tests/unit/test_outbox_lift_retired.py`, `tests/unit/test_training_export_kinds.py`, `tests/unit/test_training_export.py` (existing standing test, read-only), `tests/unit/test_observe_step_session.py` (existing standing test, read-only), `tests/integration/test_fileless_pipeline_e2e.py` (existing standing E2E test, read-only), `tests/unit/test_main_help.py`, `tests/unit/test_help.py`, `tests/integration/test_help.py`, `tests/integration/test_engine_text_verbs.py`, `tests/unit/test_mergequeue_reset_on_incomplete_admit.py`, and `tests/unit/test_mergequeue_external_main_move.py` (existing standing tests, read-only), plus the updated fenced unit and integration suites
- post-merge source of truth: `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, `clutch/training.py`, `clutch/observe.py` (with `clutch/pipeline.py` as the existing read-only fileless pipeline)

## Scope in / Scope out
In:
- `clutch/stages.py`:
  - Delete `_lift_decision`, `_lift_files`, `lift_outbox`, and `lift_prior_diff`.
  - Remove all `await lift_outbox(...)` calls in `write_diagnosis`, `run_implement`, `run_check`, and `run_review`. In Check, replace the `try: await lift_outbox(...) except (ArtifactInvalid, GitError)` block with `try: _validate_reports(_registered_files(outbox)) except ArtifactInvalid` and keep the existing refusal body. Keep writing `checks.json` to the worktree outbox, and append the `check_invoice` signal only after that validation succeeds.
  - In `gather_safety_evidence`, read `run_md = ctx.worktree(stem) / artifact_path(stem, RUN_FILE)` instead of `ctx.repo / ...`.
  - In `gather_evidence`, compute `reports` directly from `[p.relative_to(worktree).as_posix() for p in _registered_files(outbox)]` instead of `_lift_files` or `lifted_report_paths`. `_registered_files` filters by `p.name in KNOWN_ARTIFACTS`, which holds only `review-baseline-report.json` and excludes `run.md` and `checks.json`.
  - In `served_review`, read `review_md = ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` directly, returning `(None, None)` if the file does not exist, instead of looking up `ticket-plane/{stem}/{attempt}/review` lift commits on `main`. Keep the exact journaled call-binding checks: `ApprovedInvoice`, `review.stem == stem`, `review.reviewed_sha == reviewed`, and a match against the latest `llm/{stem}/{attempt}/review/{attempt}/[1-9][0-9]*` completion's `verdict == "approve"`, `summary`, `findings`, `provider`, and `model`. Return `(None, None)` on any tampering or mismatch.
- `clutch/merge.py`:
  - Delete `lifted_report_paths`.
  - Add `ArtifactInvalid`, `_registered_files`, and `_validate_reports` to the existing top-level `from clutch.stages import (...)`. It already imports `KNOWN_ARTIFACTS` and `dirty_code`, so this adds no circular import.
  - In `read_candidate`, read `review_md = ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)` instead of `ctx.repo / ...`. Change `CorrectnessReviewGate`'s missing-file message to `"no review.md in worktree outbox"` and `NoTicketPlaneLeakGate`'s paved road to `"leave outbox files uncommitted in the worktree outbox"`.
  - Keep `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged. This is the legacy v1 path, distinct from the fileless `clutch/pipeline.py::merge_squash`. For an empty branch diff (`not await ctx.git.diff_names(ctx.repo, MAIN, stem)`):
    1. Compute `reports = _registered_files(ctx.worktree(stem) / TICKETS_DIR / stem)`. Only files whose filename is in `KNOWN_ARTIFACTS` count, so `run.md` and `checks.json` never count as registered reports.
    2. If `not reports` or `await dirty_code(ctx, stem)`, raise `ValueError("report admission requires a schema-valid registered report in the worktree outbox and a clean code tree; rerun Check with a registered Verification report")`.
    3. Validate `reports` with `_validate_reports(reports)` inside `try ... except ArtifactInvalid as exc:`, re-raising the same `ValueError(...)` `from exc`.
    4. Otherwise return `{"commit": None}`.
- `clutch/mergequeue.py`: in `MergeQueue.retained_ticket`, remove the `ticket-plane/{stem}/{receipt['attempt']}/review` lift lookup. Read `ticket_path(stem)` from `main`, and read `review.md` from `ctx.worktree(stem) / artifact_path(stem, REVIEW_FILE)`, raising `ValueError(road)` when it is missing or invalid. Keep the existing `stages.served_review(ctx, stem, receipt["attempt"], receipt["reviewed_sha"]) != (receipt["review_provider"], receipt["review_model"])` check whenever `receipt` carries `review_provider` or `review_model`. This is the only `clutch/mergequeue.py` change: `MergeQueue.process` keeps its existing pre-rebase `ctx.git.restore(worktree, [TICKETS_DIR], source=stem)` and gains no new git calls (no `status_porcelain`, no `ls-tree`), no `ctx.fs` reads, and no `Path` operations on `ctx.worktree(stem)`. The rigs in `tests/regression/mergequeue_reset_branch_on_incomplete_admit.py::BranchGit` (only `rev_parse`, `restore`, `rebase`, `rebase_stop_at_conflict`, `reset_hard`, `_run`; no `ctx.fs`) and `tests/regression/test_mergequeue_external_main_move.py::exercise` (`ctx.worktree` returns a `str`) are read-only and must keep passing. Any worktree read goes in `stages`/`merge` functions or `retained_ticket` only.
- `clutch/runner.py`: remove the `lift_outbox` import and calls (the `rework-proposal` and `harvest` lifts). In `drive`, read `harvest_file = ctx.worktree(ticket.stem) / harvest_path(ticket.stem, run.attempt)` and `record_path = ctx.worktree(ticket.stem) / artifact_path(ticket.stem, RUN_FILE)`, falling back to `None` when absent.
- `clutch/daemon.py`: remove the `lift_prior_diff` import and its call in `consume_conflict_rerun`.
- `clutch/training.py`:
  - Remove the `DIAGNOSIS_FILE` and `artifact_path` imports from `clutch.tickets`, and import `DiagnosisReply` from `clutch.artifacts`.
  - In `render`, when `"diagnosis" in records`, replace `content = read_bytes(repo / artifact_path(stem, DIAGNOSIS_FILE)).decode()` with `reply = _reply_text(store, key, start)` and `DiagnosisReply.model_validate_json(unwrap_fence(reply))`, emitting `"messages": [{"role": "user", "content": prompt}, {"role": "assistant", "content": reply}]` (matching how `triage` and `conflict` export from evidence-store replies). Catch `(FileNotFoundError, ValueError, UnicodeError, KeyError, IndexError, TypeError, ValidationError)` and increment `counts["skipped"] += 1`.
- `clutch/observe.py`:
  - Remove the unused `CHECKS_FILE`, `DIAGNOSIS_FILE`, `REVIEW_FILE`, `RUN_FILE`, `TICKET_FILE`, and `artifact_path` imports from `clutch.tickets`.
  - In `snapshot`, in the `elif stem := step.get("stem"):` branch, map directly to `path = Path(ticket_path(stem))` and set `step["path"] = str(path) if (ctx.root / path).is_file() else None` instead of looking up `run.md`, `checks.json`, `review.md`, or `diagnosis.json` under `ctx.root`.
- Update docs to remove descriptions of cross-branch outbox `lift` commits, keeping all `clutch/` files free of `dev.py` mentions: the outbox-lift descriptions in `docs/how-clutch-works.md`, and the outbox-lift wording in the verb table and ticket-plane sections of `clutch/docs/host-running.md` and `clutch/docs/host-contract.md`.
- Create `tests/unit/test_outbox_lift_retired.py` (uses `tmp_path` and `tests/git_fake.py::GitFake` only, with zero subprocesses or sockets):
  - `test_stages_and_merge_lift_symbols_removed`: `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` are absent from `clutch.stages`, and `lifted_report_paths` is absent from `clutch.merge`.
  - `test_write_squash_empty_diff_admits_worktree_report_without_lift`: drives legacy v1 `clutch/merge.py::write_squash` with `GitFake` and a `tmp_path` worktree, and asserts:
    - (a) an empty branch diff succeeds with `commit=None` and zero lift commits when `worktree / tickets/<stem>/review-baseline-report.json` is schema-valid and `dirty_code` is empty;
    - (b) it raises `ValueError` matching `"report admission requires a schema-valid registered report in the worktree outbox"` when only `checks.json` and/or `run.md` exist;
    - (c) it catches `ArtifactInvalid` and raises the same `ValueError` when `review-baseline-report.json` fails JSON or schema validation;
    - (d) it raises the same `ValueError` when `dirty_code` reports an untracked or modified code file.
  - `test_served_review_reads_worktree_outbox_and_rejects_tampered_review`: drives `clutch/stages.py::served_review` with a `tmp_path` worktree and a journaled approving `llm/{stem}/{attempt}/review/{attempt}/1` completion event. It asserts `(provider, model)` is returned when the worktree `review.md` matches the journaled call, and `(None, None)` when `review.md` is missing or its `summary` or `model` was tampered with after approval.
  - `test_check_gates_pass_without_clutch_files_or_markers`: constructs `stages.Evidence(stem="demo", head_sha="a" * 40, claimed="ok", scope_fence=["app.py"], changed_files=["app.py"], inserted_lines=1, verification=[], run_record=valid_run_record)`, where `valid_run_record` contains the 6 required `run.md` sections with `## Outcome\nok`. It runs `gates.run_gates(stages.CHECK_GATES, evidence, tmp_path)` on an empty `tmp_path` directory and asserts `result.passed is True` and `result.findings == []`, and `result.passed is False` when `run_record=None`.
  - `test_observe_step_path_uses_ticket_md_not_outbox_files`: drives `observe.snapshot` on `tmp_path` (following `tests/unit/test_observe_step_session.py`, with zero subprocesses or sockets) with `implement`, `check`, `review`, and `diagnose` steps while `tickets/demo/ticket.md` and `run.md`/`checks.json`/`review.md`/`diagnosis.json` exist in `tmp_path`. Asserts each step's `path` is `"tickets/demo/ticket.md"` (never an outbox filename), and `None` when `tickets/demo/ticket.md` does not exist.
- `tests/unit/test_training_export_kinds.py`: update `Store` to record `end` stdout blobs (matching `tests/unit/test_training_triage_records.py::Store`) carrying valid `DiagnosisReply` JSON (`{"verdict": "retry", "lessons": [...]}`), omit `end` for `"missing"` (and/or include an invalid reply) to verify `counts["skipped"]`, and assert `reader` is never called for `diagnosis.json`.
- Delete `tests/unit/test_lift_decision.py`.
- Update every remaining fenced helper, reproducer, and test that imports or monkeypatches `lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, or `_lift_decision`, or that asserts lift commits or lifted `review.md` / `run.md` / `checks.json` / `harvest.json` on `main`. Delete a test whose only purpose is asserting a cross-branch lift commit (`clutch(<stem>): run-record|checks|review|diagnosis|rework-proposal|harvest|prior-diff`). Rewrite a surviving test to assert that no lift commit is created and that outbox artifacts are read from the worktree outbox, either before worktree cleanup or through the harness's captured outbox. Never fabricate a `ticket-plane/{stem}/{attempt}/{kind}` completion or add a `git show` override to stand in for a removed lift. Triage, retro, scorecard, and stats tests keep driving the journaled `check_invoice` / `review_record` evidence that production writes. `tests/loop_helpers.py::escape_rig` keeps its `merge_base` and `merge_squash` fakes unchanged, and `tests/harness/host_loop.py` keeps requiring a non-empty `e.body['result'].get('matches')` in its escape wait. Specifically:
  - `tests/unit/test_daemon_helpers.py`: `test_approve` asserts `approve` writes the worktree `review.md` and creates no review commit.
  - `tests/unit/test_mergequeue_retained_ticket.py`: write the approval into the fixture worktree, read the ticket from `main`, and test worktree review integrity.
  - `tests/unit/test_supervisor_trigger.py`: when dropping `monkeypatch.setattr(runner, "lift_outbox", lift)` from `rig`, keep `rig` returning a 4-tuple `(ctx, ticket, rework, <fourth value>)`, because the unfenced `tests/unit/test_runner_fence_gap_terminal.py`, `tests/unit/test_runner_rework_findings_terminal.py`, and `tests/unit/test_supervise_merge_route.py` unpack 4 values. Rewrite in-file callers that use `lift.assert_*` / `lift.side_effect` to assert `rework.md` is written to the worktree outbox with no lift.
  - `tests/integration/test_merge.py`: rewrite `test_a_rerun_worktree_with_lifted_tracked_copies_is_restored_and_merges` to the no-lift behaviour (do not just delete it) so it passes with `MergeQueue.process` unchanged beyond the `retained_ticket` read: it must not rely on any new `clutch/mergequeue.py` preservation of tracked outbox files.
  - `tests/integration/test_merge_model_resolve.py`, `tests/integration/test_second_problems.py`, `tests/integration/test_bug_gate.py`, `tests/integration/test_inbox.py`: read `run.md`, `checks.json`, and `review.md` from the worktree outbox. `tests/integration/test_image_candidates_select.py`: create `run.md` in the ticket worktree, not the main checkout.
  - `tests/integration/test_kill_cli_activation.py`, `tests/integration/test_kill_failure_suppression.py`, `tests/integration/test_ladder.py`, `tests/integration/test_restart_timers.py`, `tests/integration/test_serve_admission.py`, `tests/integration/test_storm_notification_activation.py`, `tests/integration/test_watchdog_activation.py`: read the worktree harvest before cleanup or through the captured outbox, and assert that no harvest commit or harvest lift completion is created.
  - `tests/integration/test_reliability_battery.py`: mutate the outbox artifacts the harness captures, instead of main-checkout harvest and run files, so missing and tampered evidence is still exercised.
  - `tests/integration/test_diagnose.py`: the `captured_outbox` fixture in `tests/daemon_helpers.py` is a dict keyed by `tickets/<stem>/<file>`, not a `Path`. In `test_overlong_lesson_is_trimmed_in_one_diagnosis_call`, replace the `captured_outbox / ...` Path use with `json.loads(captured_outbox[f"tickets/{STEM}/diagnosis.json"])` or the file's `diagnosis(captured_outbox)` helper. Grep every fenced test for any other `captured_outbox /` use and switch each to dict indexing.
  - `tests/integration/test_daemon_composition.py` (a hot file, fenced because this change forces the edit): switch the main-checkout `harvest.json` reads that follow `runner.drive` (near lines 1179 and 1192) to the `captured_outbox` fixture. Add no new test, fixture, or helper to this file.
  - `tests/integration/test_provider_cooldown_failover.py`: the `harvest.json` and `run.md` reads from the main checkout after worktree cleanup (near lines 125, 127, 267, and 663) read captured worktree outbox writes instead, and assert no harvest lift is created.
  - `tests/harness/shakeout/bench.py`: capture worktree outbox writes through its `LocalFileSystem` seam (near line 52), following the `OutboxCapture` pattern in `tests/harness/daemon_soak.py`, so members still see harvested evidence after cleanup.
  - `tests/harness/shakeout/stages.py` (near lines 107, 123, 143, 164, 212), `tests/harness/shakeout/driver.py` (near line 79), `tests/harness/shakeout/recovery.py` (near line 51), `tests/harness/shakeout/providers.py` (near line 136), `tests/harness/shakeout/drain.py` (near line 89), and `tests/harness/shakeout/runner.py` (near line 29): replace reads of harvest, `run.md`, Check, and Review artifacts from `bench.repo` after drain with the bench capture or journaled Check and Review evidence. Update `tests/integration/test_shakeout.py` only as needed to keep it passing.
  - Keep every shared helper's return shape unchanged, and grep `tests/` for the importers of every helper you edit.
- The in-fence work already committed on the branch stays, except the attempt-6 pre-rebase preservation block in `clutch/mergequeue.py::MergeQueue.process` (the `status_porcelain` / `ls-tree` save and `ctx.fs.read_bytes` of tracked outbox files, commit `cdeb4ae1b`), which this retry reverts.

Out:
- Changing `clutch/triage.py`, `clutch/retro.py`, or `clutch/stats.py` (re-sourced by `retire-host-core-and-file-intake-journal-evidence`).
- Any file-intake change (`tickets.intake`, `status` admission parameters; delivered by `retire-host-core-and-file-intake-intake`).
- Modifying `CLAUDE.md` or `AGENTS.md`. Neither mentions `lift_outbox`, `lift_prior_diff`, or `lifted_report_paths`, and no conduct rule changes.
- Modifying `README.md` or `vscode-clutchwork/README.md`.
- Modifying `clutch/pipeline.py`, `tests/integration/test_fileless_pipeline_e2e.py`, or `clutch/specs/ask/author.md`.
- Modifying `tests/regression/mergequeue_reset_branch_on_incomplete_admit.py`, `tests/unit/test_mergequeue_reset_on_incomplete_admit.py`, `tests/regression/test_mergequeue_external_main_move.py`, or `tests/unit/test_mergequeue_external_main_move.py`.
- New merge admission logic in `clutch/mergequeue.py`.
- Deleting historical `tickets/` files in this repository.
- Preserving prior-attempt findings after worktree removal (already filed as box-001222).

## Scope fence
- clutch/stages.py
- clutch/merge.py
- clutch/mergequeue.py
- clutch/runner.py
- clutch/daemon.py
- clutch/training.py
- clutch/observe.py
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
- tests/harness/shakeout/bench.py
- tests/harness/shakeout/stages.py
- tests/harness/shakeout/driver.py
- tests/harness/shakeout/recovery.py
- tests/harness/shakeout/providers.py
- tests/harness/shakeout/drain.py
- tests/harness/shakeout/runner.py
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
- tests/unit/test_training_export_kinds.py
- tests/unit/test_verdict_extension.py
- tests/integration/test_author.py
- tests/integration/test_bug_gate.py
- tests/integration/test_check_meta_fill_stage.py
- tests/integration/test_conflict_rerun_swap.py
- tests/integration/test_control_cli.py
- tests/integration/test_daemon_composition.py
- tests/integration/test_daemon_soak_runner.py
- tests/integration/test_diagnose.py
- tests/integration/test_drain.py
- tests/integration/test_harvest.py
- tests/integration/test_harvest_cost_source.py
- tests/integration/test_harvest_orphans.py
- tests/integration/test_host_loop.py
- tests/integration/test_image_candidates_select.py
- tests/integration/test_inbox.py
- tests/integration/test_invoice_journal.py
- tests/integration/test_kill_cli_activation.py
- tests/integration/test_kill_failure_suppression.py
- tests/integration/test_ladder.py
- tests/integration/test_merge.py
- tests/integration/test_merge_admission_owner.py
- tests/integration/test_merge_model_resolve.py
- tests/integration/test_mergequeue.py
- tests/integration/test_provider_cooldown_failover.py
- tests/integration/test_reliability_battery.py
- tests/integration/test_restart_timers.py
- tests/integration/test_scan_owners.py
- tests/integration/test_scorecard.py
- tests/integration/test_second_problems.py
- tests/integration/test_serve_admission.py
- tests/integration/test_shakeout.py
- tests/integration/test_stages.py
- tests/integration/test_status.py
- tests/integration/test_storm_notification_activation.py
- tests/integration/test_supervisor_rework.py
- tests/integration/test_ticket_write_serialization.py
- tests/integration/test_triage.py
- tests/integration/test_watchdog_activation.py

## Acceptance criteria
1. `clutch.stages` omits `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision`, and `clutch.merge` omits `lifted_report_paths`. Checked by `./dev.py test tests/unit/test_outbox_lift_retired.py::test_stages_and_merge_lift_symbols_removed`.
2. Legacy v1 `clutch/merge.py::write_squash` admits an empty branch diff (`commit=None`, zero lift commits) when the worktree outbox holds a schema-valid `KNOWN_ARTIFACTS` report and `dirty_code` is empty. It raises `ValueError` matching `"report admission requires a schema-valid registered report in the worktree outbox"` when only `checks.json`/`run.md` exist, when the report fails schema validation, or when `dirty_code` is non-empty. `clutch/stages.py::served_review` reads `review.md` from the worktree outbox, returns `(provider, model)` when it matches the journaled approving call, and returns `(None, None)` when it is missing or tampered. Target repositories with zero Clutch files and zero conduct-file markers pass all Check and Merge gates. Checked by `./dev.py test tests/unit/test_outbox_lift_retired.py::test_write_squash_empty_diff_admits_worktree_report_without_lift tests/unit/test_outbox_lift_retired.py::test_served_review_reads_worktree_outbox_and_rejects_tampered_review tests/unit/test_outbox_lift_retired.py::test_check_gates_pass_without_clutch_files_or_markers tests/integration/test_fileless_pipeline_e2e.py`.
3. With no lift commits, Check still journals `check_invoice` only for admitted runs, and triage escape attribution and the retro scorecard pass from production evidence with no fabricated `ticket-plane` completion. Checked by `./dev.py test tests/integration/test_invoice_journal.py tests/integration/test_triage.py tests/integration/test_scorecard.py tests/integration/test_host_loop.py`.
4. Every surviving fenced unit test, the unfenced importers of `tests/unit/test_supervisor_trigger.py::rig`, the unfenced `clutch.mergequeue` rigs, the CLI help and engine-text tests, and the fenced integration suites pass with zero surviving `lift_outbox` / `lift_prior_diff` / `lifted_report_paths` calls and zero lift commits created during runs. Checked by `./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py tests/unit/test_mergequeue_reset_on_incomplete_admit.py tests/unit/test_mergequeue_external_main_move.py` and the test suites in `## Verification`.
5. `clutch/training.py::render` exports `diagnosis` records from evidence-store `diagnose` replies (validated with `DiagnosisReply`) without reading `repo / artifact_path(stem, DIAGNOSIS_FILE)`, and `clutch/observe.py::snapshot` maps ticket step `path` directly to `tickets/<stem>/ticket.md` (or `None` when absent) without probing main-checkout outbox files. Checked by `./dev.py test tests/unit/test_training_export_kinds.py tests/unit/test_training_export.py tests/unit/test_outbox_lift_retired.py::test_observe_step_path_uses_ticket_md_not_outbox_files tests/unit/test_observe_step_session.py tests/unit/test_help.py tests/integration/test_help.py`.

## Verification
```
./dev.py test tests/unit/test_outbox_lift_retired.py tests/unit/test_main_help.py tests/unit/test_help.py tests/unit/test_observe_step_session.py tests/unit/test_training_export_kinds.py tests/unit/test_training_export.py tests/unit/test_artifacts_harvest_cost_source.py tests/unit/test_conflict_rerun_swap.py tests/unit/test_daemon_helpers.py tests/unit/test_diagnosis_panel_use.py tests/unit/test_gate_report_duration.py tests/unit/test_harvest_redaction.py tests/unit/test_images_gate.py tests/unit/test_key_scope.py tests/unit/test_mergequeue_retained_ticket.py tests/unit/test_mergequeue_reset_on_incomplete_admit.py tests/unit/test_mergequeue_external_main_move.py tests/unit/test_meta_drift_check.py tests/unit/test_reject_reason_paths.py tests/unit/test_review_panel_use.py tests/unit/test_runner_attempt_manifest.py tests/unit/test_serve_idle_poll.py tests/unit/test_spool_store_switch.py tests/unit/test_stages_conflict_rerun_inputs.py tests/unit/test_stages_render_check.py tests/unit/test_supervise_idle_point.py tests/unit/test_supervisor_trigger.py tests/unit/test_runner_fence_gap_terminal.py tests/unit/test_runner_rework_findings_terminal.py tests/unit/test_supervise_merge_route.py tests/unit/test_ticket_lint_host_hygiene.py tests/unit/test_verdict_extension.py
./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py tests/integration/test_help.py tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_stages.py tests/integration/test_merge.py tests/integration/test_merge_admission_owner.py tests/integration/test_mergequeue.py tests/integration/test_drain.py tests/integration/test_invoice_journal.py tests/integration/test_triage.py tests/integration/test_scorecard.py tests/integration/test_host_loop.py
./dev.py test tests/integration/test_merge_model_resolve.py tests/integration/test_second_problems.py tests/integration/test_bug_gate.py tests/integration/test_inbox.py tests/integration/test_image_candidates_select.py tests/integration/test_kill_cli_activation.py tests/integration/test_kill_failure_suppression.py tests/integration/test_ladder.py tests/integration/test_restart_timers.py tests/integration/test_serve_admission.py tests/integration/test_storm_notification_activation.py tests/integration/test_watchdog_activation.py tests/integration/test_reliability_battery.py
./dev.py test tests/integration/test_diagnose.py tests/integration/test_daemon_composition.py tests/integration/test_provider_cooldown_failover.py tests/integration/test_shakeout.py
```

## Definition of rejected
- Any deleted symbol (`clutch.stages.{lift_outbox, lift_prior_diff, _lift_files, _lift_decision}` or `clutch.merge.lifted_report_paths`) survives.
- Any compat shim or stub is left behind for `lift_outbox`.
- A test or helper fabricates a `ticket-plane/{stem}/{attempt}/{kind}` completion or a `git show` override in place of a removed lift, or `tests/harness/host_loop.py` stops requiring a non-empty escape `matches`.
- `tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` fails.
- Any test in `tests/unit/test_outbox_lift_retired.py` spawns a subprocess, opens a socket, or reads or writes outside `tmp_path`.
- `clutch/training.py` or `clutch/observe.py` still imports or reads `DIAGNOSIS_FILE`, `RUN_FILE`, `CHECKS_FILE`, `REVIEW_FILE`, or `artifact_path` from the main checkout.
- `clutch/mergequeue.py::MergeQueue.process` gains a `status_porcelain`, `ls-tree`, `ctx.fs` read, or `Path` operation on `ctx.worktree(stem)`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 30m
- stuck: 60m