---
state: draft
source: human
priority: P1
kind: chore
---

## Depends on
- retire-host-core-and-file-intake-commit-lock

## Context
- docs/workspace-mcp-plan.md#2.
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#4.
- clutch/tickets.py::lint_tickets
- clutch/stages.py::_registered_files
- clutch/stages.py::dirty_code
- clutch/stages.py::Evidence
- clutch/merge.py::write_squash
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
Deliver part 3 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`, building on `retire-host-core-and-file-intake-hostfiles` and `retire-host-core-and-file-intake-commit-lock`): delete `tickets.intake` and cross-branch `lift` commits (`lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, `_lift_decision`) from the engine, remove all file-intake and lift-commit callers across `drain`, `serve`, `runner`, `daemon`, `stages`, `merge`, `observe`, `status`, `__main__`, and `mcp`, and verify that target repositories with zero Clutch files or conduct-file markers pass all Check and Merge gates cleanly.

## Boundary contract
### File intake and cross-branch lift retirement (`clutch/tickets.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/drain.py`, `clutch/serve.py`, `clutch/observe.py`, `clutch/status.py`, `clutch/__main__.py`, `clutch/mcp.py`)
- disposition: replace
- owner: clutch/tickets.py, clutch/stages.py, clutch/merge.py, clutch/status.py
- consumers: `clutch/drain.py`, `clutch/serve.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/observe.py`, `clutch/__main__.py`, `clutch/mcp.py`, unit and integration tests
- observable change: Delete `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` from `clutch/tickets.py` (retaining `INTAKE_SIGNAL` solely for folding historical journal events and `_porcelain` for `drain.py`/`observe.py` porcelain parsing), and remove `pending_fn`, `porcelain_fn`, and `intake_claims_fn` from `tickets.lint_tickets`. Delete `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` from `clutch/stages.py`, and delete `lifted_report_paths` from `clutch/merge.py` (keeping `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged because `attempt` is still used by callers and effect keys). Remove all `intake(...)` and `lift_outbox(...)` / `lift_prior_diff(...)` calls across `clutch/drain.py`, `clutch/serve.py`, `clutch/runner.py`, `clutch/daemon.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/__main__.py`, `clutch/mcp.py`, and `clutch/observe.py`; delete `intake_stray_admission` and drop `intake_decision` and `stray` parameters from `clutch/status.py::run_admission` and `review_admission`. `clutch/pipeline.py` is read-only here and already delivers the fileless execution and single-squash-merge path (merged in `fileless-ticket-handoff-pipeline`).
- compatibility: Breaking removal of file-based `tickets.intake` and cross-branch `lift` commits onto `main` as planned in `docs/workspace-mcp-plan.md` Phase 3; all in-repo callers, CLI help, docs, and tests are updated in this change with zero compat shims (verified via repo-wide search that no other module in `clutch/` imports any deleted symbol). Historical `ticket_intake` journal events remain readable via `INTAKE_SIGNAL`.
- acceptance: `clutch.tickets` exports none of `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, or `IntakeRefused`; `clutch.status` exports no `intake_stray_admission`; `lint_tickets`, `run_admission`, and `review_admission` signatures omit the removed parameters; `clutch.stages` exports none of `lift_outbox`, `lift_prior_diff`, `_lift_files`, or `_lift_decision`; `clutch.merge` exports no `lifted_report_paths`; `write_squash` admits empty-diff report tickets from the worktree outbox without lift commits; Check and Merge gates (`clutch/stages.py::CHECK_GATES` and the standing `tests/integration/test_fileless_pipeline_e2e.py`) pass on target repositories with zero Clutch files or conduct-file markers, producing zero lift commits and landing 1 squash commit on `main`.
- tests: `tests/unit/test_intake_and_lift_retired.py`, `tests/integration/test_fileless_pipeline_e2e.py` (existing standing E2E test, read-only), `tests/unit/test_main_help.py` (existing standing test, read-only), `tests/integration/test_stages.py`, `tests/integration/test_merge.py`, `tests/integration/test_tickets.py`, `tests/integration/test_watch.py`
- post-merge source of truth: `clutch/tickets.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/status.py` (with `clutch/pipeline.py` as the existing read-only fileless pipeline)

## Scope in / Scope out
In:
- `clutch/tickets.py`: delete `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` (`_pending` has zero remaining callers once `lint_tickets` drops `pending_fn` and `serve.py`/`__main__.py` drop `_pending`; retain `INTAKE_SIGNAL` solely for historical journal folds and retain `_porcelain` solely for `clutch/drain.py` and `clutch/observe.py` git-status parsing, neither of which uses `_pending`); remove `pending_fn`, `porcelain_fn`, and `intake_claims_fn` parameters from `lint_tickets` so `lint_tickets` validates tickets directly without porcelain/intake stamping.
- `clutch/stages.py`: delete `_lift_decision`, `_lift_files`, `lift_outbox`, and `lift_prior_diff`; remove all `await lift_outbox(...)` calls in `write_diagnosis`, `run_implement`, `run_check`, and `run_review`; in `gather_evidence`, read registered reports directly from `_registered_files(outbox)` instead of `_lift_files` or `lifted_report_paths`.
- `clutch/merge.py`: delete `lifted_report_paths`; add `_registered_files` to the existing top-level `from clutch.stages import (...)` import (which already imports `KNOWN_ARTIFACTS` and `dirty_code`, introducing no circular import); retain `write_squash(ctx, ticket, reviewed, *, attempt)`'s signature unchanged (`attempt` is still used by callers and effect keys). In this legacy v1 merge path (distinct from the fileless `clutch/pipeline.py::merge_squash`), for an empty branch diff (`not await ctx.git.diff_names(ctx.repo, MAIN, stem)`), admit report-only tickets when `ctx.worktree(stem) / TICKETS_DIR / stem` holds at least one schema-valid registered report (`_registered_files` validated against `KNOWN_ARTIFACTS`) and `not await dirty_code(ctx, stem)`; otherwise raise `ValueError("report admission requires a schema-valid registered report in the worktree outbox and a clean code tree; rerun Check with a registered Verification report")` (no test in the repo pins the old `"checks-lift custody"` wording).
- `clutch/runner.py`: remove `lift_outbox`, `IntakeRefused`, and `intake` imports and calls (`rework-proposal` and `harvest` lifts, and `intake(...)` calls in `run_ticket`, `confirm`, `reject`), and drop the 5th argument (`result.refused.get(stem)`) from `run_admission(...)`.
- `clutch/daemon.py`: remove `lift_prior_diff` import and call in `consume_conflict_rerun`.
- `clutch/drain.py`: remove `intake` import and `await intake(...)` calls (keeping `_porcelain` and `INTAKE_SIGNAL`).
- `clutch/serve.py`: remove `IntakeRefused`, `_pending`, `_porcelain`, and `intake` imports, `intake_snapshot`, `self.intake_refusal`, and the `await intake(...)` block in `scan`.
- `clutch/__main__.py`: remove `IntakeRefused`, `_intake_claims`, `_pending`, `_porcelain`, and `intake` imports and calls (`ticket review` reviews without calling `intake`, `_lint` calls `tickets.lint_tickets` without the removed intake callbacks); update CLI help descriptions for `ticket review`, `ticket order`, `ticket confirm`, `ticket reject`, and `engine run` to remove intake wording (`tests/unit/test_main_help.py` checks help structure and runs unchanged).
- `clutch/mcp.py`: remove `tickets.IntakeRefused` from the `except` tuple.
- `clutch/observe.py`: remove `intake_pending` and `_intake_plan_stem` imports and calls in `snapshot` / menu computation, and pass no `intake_decision` / `stray` to `run_admission` / `review_admission`.
- `clutch/status.py`: delete `intake_stray_admission` and drop `intake_decision` and `stray` parameters from `run_admission` and `review_admission` (retaining `Status.intake` historical journal fold via `INTAKE_SIGNAL`).
- Every caller of `run_admission`, `review_admission`, and `lint_tickets` that passes removed parameters (`clutch/__main__.py`, `clutch/observe.py`, `clutch/runner.py`, `tests/unit/test_admission_facts.py`, `tests/unit/test_menu_admission.py`, `tests/unit/test_ticket_lint_host_hygiene.py`, `tests/unit/test_mcp_control_and_tickets.py`) and every importer of the deleted symbols in `clutch/` (`clutch/__main__.py`, `clutch/daemon.py`, `clutch/drain.py`, `clutch/mcp.py`, `clutch/merge.py`, `clutch/observe.py`, `clutch/runner.py`, `clutch/serve.py`, `clutch/stages.py`, `clutch/status.py`, `clutch/tickets.py`) is in the scope fence; `tests/unit/test_paved_roads.py` calls `run_admission` with only its 4 retained positional arguments and requires no edit.
- Update docs to remove descriptions of file-based `tickets.intake` and cross-branch `lift` commits:
  - `clutch/help.py`: update status/verb help strings that mention intake commits.
  - `docs/how-clutch-works.md`: remove file-intake and outbox-lift paragraphs in sections 2, 4, 5, and 7.
  - `clutch/docs/host-authoring.md`, `clutch/docs/host-running.md`, `clutch/docs/host-contract.md`: remove intake-commit and outbox-lift wording in the authoring workflow, verb table, and ticket-plane sections.
- Create `tests/unit/test_intake_and_lift_retired.py` (using `tmp_path` only and `tests/git_fake.py::GitFake`, zero subprocesses or sockets):
  - `test_tickets_and_status_intake_symbols_removed`: `clutch.tickets` omits `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused`; `clutch.status` omits `intake_stray_admission`; `inspect.signature(tickets.lint_tickets).parameters` omits `pending_fn`, `porcelain_fn`, and `intake_claims_fn`; `inspect.signature(status.run_admission).parameters` and `inspect.signature(status.review_admission).parameters` omit `intake_decision` and `stray`.
  - `test_stages_and_merge_lift_symbols_removed`: `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision` are absent from `clutch.stages`, and `lifted_report_paths` is absent from `clutch.merge`.
  - `test_write_squash_empty_diff_admits_worktree_report_without_lift`: drives `clutch/merge.py::write_squash` with `tests/git_fake.py::GitFake` and a `tmp_path` worktree: asserts an empty branch diff succeeds with `commit=None` and zero lift commits when the worktree outbox contains a schema-valid registered report and `dirty_code` is empty, and raises `ValueError` with `"report admission requires a schema-valid registered report in the worktree outbox"` when no registered report is present or when `dirty_code` reports an untracked/modified code file.
  - `test_check_gates_pass_without_clutch_files_or_markers`: constructs `stages.Evidence(stem="demo", head_sha="a" * 40, claimed="ok", scope_fence=["app.py"], changed_files=["app.py"], inserted_lines=1, verification=[], run_record="ok\n")` and runs `gates.run_gates(stages.CHECK_GATES, evidence, tmp_path)` on an empty `tmp_path` directory with zero Clutch files and zero conduct files, asserting `result.passed is True` (end-to-end fileless Check + Merge on a real git repo with zero Clutch files is verified by the standing `tests/integration/test_fileless_pipeline_e2e.py`).
- Delete the 7 `intake`-only / `lift`-only test files: `tests/unit/test_intake_plan.py`, `tests/unit/test_intake_scope.py`, `tests/unit/test_lift_decision.py`, `tests/unit/test_runner_verdict_intake_refused.py`, `tests/unit/test_serve_scan_intake_refused.py`, `tests/integration/test_intake_keeps_draft.py`, `tests/integration/test_intake_scope.py`.
- Update all remaining test helpers and tests that import or monkeypatch `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `IntakeResult`, `IntakeRefused`, `intake_stray_admission`, `lift_outbox`, `lift_prior_diff`, `lifted_report_paths`, `_lift_files`, or `_lift_decision`, or assert lift/intake commits. Rule for updating fenced tests: delete any test function whose sole purpose is asserting a file-intake commit (`clutch(<stem>): ticket`) or a cross-branch lift commit (`clutch(<stem>): run-record|checks|review|diagnosis|rework-proposal|harvest|prior-diff`), and rewrite any surviving stage/merge/watch/drain/serve test that checked for a lift or intake commit to assert that no lift/intake commit is created (and, for empty-diff report admission in `tests/integration/test_merge.py` and `tests/integration/test_merge_admission_owner.py`, that admission succeeds from the worktree outbox without a `checks` lift commit):
  - Helpers & harnesses: `tests/approval.py`, `tests/daemon_helpers.py`, `tests/drain_helpers.py`, `tests/loop_helpers.py`, `tests/harness/daemon_soak.py`, `tests/harness/host_loop.py`, `tests/harness/reliability_battery.py`, `tests/regress_serve_scan_head.py`.
  - Unit tests: `tests/unit/test_admission_facts.py`, `tests/unit/test_artifacts_harvest_cost_source.py`, `tests/unit/test_boundary_contract_shape.py`, `tests/unit/test_conflict_rerun_swap.py`, `tests/unit/test_diagnosis_panel_use.py`, `tests/unit/test_drain_no_roadmap.py`, `tests/unit/test_drain_report_intake.py`, `tests/unit/test_gate_report_duration.py`, `tests/unit/test_git_commit.py`, `tests/unit/test_harvest_redaction.py`, `tests/unit/test_images_gate.py`, `tests/unit/test_key_scope.py`, `tests/unit/test_mcp_control_and_tickets.py`, `tests/unit/test_menu_admission.py`, `tests/unit/test_meta_drift_check.py`, `tests/unit/test_reject_reason_paths.py`, `tests/unit/test_review_panel_use.py`, `tests/unit/test_runner_attempt_manifest.py`, `tests/unit/test_serve_idle_poll.py`, `tests/unit/test_serve_scan_head.py`, `tests/unit/test_spool_store_switch.py`, `tests/unit/test_stages_conflict_rerun_inputs.py`, `tests/unit/test_stages_render_check.py`, `tests/unit/test_supervise_idle_hooks.py`, `tests/unit/test_supervise_idle_point.py`, `tests/unit/test_supervisor_trigger.py`, `tests/unit/test_ticket_budget_limits.py`, `tests/unit/test_ticket_lint_host_hygiene.py`, `tests/unit/test_verdict_extension.py`.
  - Integration tests: `tests/integration/test_author.py`, `tests/integration/test_check_meta_fill_stage.py`, `tests/integration/test_cli.py`, `tests/integration/test_conflict_rerun_swap.py`, `tests/integration/test_control_cli.py`, `tests/integration/test_daemon_composition.py`, `tests/integration/test_diagnose.py`, `tests/integration/test_drain.py`, `tests/integration/test_harvest.py`, `tests/integration/test_harvest_cost_source.py`, `tests/integration/test_harvest_orphans.py`, `tests/integration/test_lint_verb.py`, `tests/integration/test_menu_verb_parity.py`, `tests/integration/test_merge.py`, `tests/integration/test_merge_admission_owner.py`, `tests/integration/test_mergequeue.py`, `tests/integration/test_provider_cooldown_failover.py`, `tests/integration/test_review_command.py`, `tests/integration/test_scan_owners.py`, `tests/integration/test_scorecard.py`, `tests/integration/test_serve_lifecycle.py`, `tests/integration/test_serve_scan_head.py`, `tests/integration/test_stages.py`, `tests/integration/test_status.py`, `tests/integration/test_storm_hold.py`, `tests/integration/test_supervisor_rework.py`, `tests/integration/test_ticket_write_serialization.py`, `tests/integration/test_tickets.py`, `tests/integration/test_triage.py`, `tests/integration/test_watch.py`.
  - Standing read-only verification tests (already at HEAD, no edits needed): `tests/integration/test_fileless_pipeline_e2e.py` (delivered by `fileless-ticket-handoff-pipeline`) and `tests/unit/test_main_help.py`.
  - Note on unmerged dependencies (`retire-host-core-and-file-intake-hostfiles` and `retire-host-core-and-file-intake-commit-lock`): those two tickets already delete `clutch/hostfiles.py`, `CoreDriftGate`, `CommitLock`, `CommitLockTimeout`, and their dedicated tests (including `test_intake_commit_lock_release.py`, `test_intake_lock_order.py`, `test_serve_commit_lock_timeout.py`, `test_merge_dirty_commit_lock.py`), and `retire-host-core-and-file-intake-commit-lock` already fences and updates `tests/integration/test_fileless_pipeline_e2e.py` to remove `CommitLock` from `Git(...)`. This ticket runs after both merge, removes only the remaining `tickets.intake` and `lift` code and tests in shared files, and runs `tests/integration/test_fileless_pipeline_e2e.py` unchanged.

Out:
- Modifying `README.md` or `vscode-clutchwork/README.md` (neither mentions intake wording, so no edits are needed there).
- Modifying `clutch/pipeline.py` or `tests/integration/test_fileless_pipeline_e2e.py` (both already delivered by `fileless-ticket-handoff-pipeline` and read-only here).
- Rewriting `serve` for JIT authoring and impromptu priority (covered by `serve-jit-author-and-impromptu-priority`, `docs/roadmap.md` row 240).
- Deleting historical `tickets/` files in this repository or removing `AGENTS.md`/`CLAUDE.md` conduct blocks (covered by `mcp-vibe-instructions-and-bootstrap`, `docs/roadmap.md` row 243).
- Removing `INTAKE_SIGNAL` historical journal event folding in `clutch/status.py`, `clutch/drain.py`, and `clutch/roadmap.py`.

## Scope fence
- clutch/tickets.py
- clutch/stages.py
- clutch/merge.py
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
- tests/approval.py
- tests/daemon_helpers.py
- tests/drain_helpers.py
- tests/loop_helpers.py
- tests/harness/daemon_soak.py
- tests/harness/host_loop.py
- tests/harness/reliability_battery.py
- tests/regress_serve_scan_head.py
- tests/unit/test_admission_facts.py
- tests/unit/test_artifacts_harvest_cost_source.py
- tests/unit/test_boundary_contract_shape.py
- tests/unit/test_conflict_rerun_swap.py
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
- tests/unit/test_meta_drift_check.py
- tests/unit/test_reject_reason_paths.py
- tests/unit/test_review_panel_use.py
- tests/unit/test_runner_attempt_manifest.py
- tests/unit/test_serve_idle_poll.py
- tests/unit/test_serve_scan_head.py
- tests/unit/test_spool_store_switch.py
- tests/unit/test_stages_conflict_rerun_inputs.py
- tests/unit/test_stages_render_check.py
- tests/unit/test_supervise_idle_hooks.py
- tests/unit/test_supervise_idle_point.py
- tests/unit/test_supervisor_trigger.py
- tests/unit/test_ticket_budget_limits.py
- tests/unit/test_ticket_lint_host_hygiene.py
- tests/unit/test_verdict_extension.py
- tests/integration/test_author.py
- tests/integration/test_check_meta_fill_stage.py
- tests/integration/test_cli.py
- tests/integration/test_conflict_rerun_swap.py
- tests/integration/test_control_cli.py
- tests/integration/test_daemon_composition.py
- tests/integration/test_diagnose.py
- tests/integration/test_drain.py
- tests/integration/test_harvest.py
- tests/integration/test_harvest_cost_source.py
- tests/integration/test_harvest_orphans.py
- tests/integration/test_lint_verb.py
- tests/integration/test_menu_verb_parity.py
- tests/integration/test_merge.py
- tests/integration/test_merge_admission_owner.py
- tests/integration/test_mergequeue.py
- tests/integration/test_provider_cooldown_failover.py
- tests/integration/test_review_command.py
- tests/integration/test_scan_owners.py
- tests/integration/test_scorecard.py
- tests/integration/test_serve_lifecycle.py
- tests/integration/test_serve_scan_head.py
- tests/integration/test_stages.py
- tests/integration/test_status.py
- tests/integration/test_storm_hold.py
- tests/integration/test_supervisor_rework.py
- tests/integration/test_ticket_write_serialization.py
- tests/integration/test_tickets.py
- tests/integration/test_triage.py
- tests/integration/test_watch.py

## Acceptance criteria
1. `clutch.tickets` omits `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` (`hasattr` returns `False`, not a function or class); `clutch.status` omits `intake_stray_admission`; `lint_tickets`, `run_admission`, and `review_admission` signatures omit their removed parameters; `clutch.stages` omits `lift_outbox`, `lift_prior_diff`, `_lift_files`, and `_lift_decision`; and `clutch.merge` omits `lifted_report_paths`, checked by `./dev.py test tests/unit/test_intake_and_lift_retired.py`.
2. `clutch/merge.py::write_squash` admits an empty branch diff when the worktree outbox holds a schema-valid registered report and `dirty_code` is empty (with zero `checks` lift commits on `main`) and raises `ValueError` on missing/invalid reports or a dirty code tree, and target repositories with zero Clutch files and zero conduct-file markers pass all Check and Merge gates (`clutch/stages.py::CHECK_GATES` and the standing `tests/integration/test_fileless_pipeline_e2e.py`), producing zero lift commits and landing 1 squash commit on target `main`, checked by `./dev.py test tests/unit/test_intake_and_lift_retired.py::test_write_squash_empty_diff_admits_worktree_report_without_lift tests/unit/test_intake_and_lift_retired.py::test_check_gates_pass_without_clutch_files_or_markers tests/integration/test_fileless_pipeline_e2e.py`.
3. CLI help, menu admission, stages, merge, tickets, and watch suites pass with zero surviving `tickets.intake` or `lift_outbox` / `lift_prior_diff` / `lifted_report_paths` calls, checked by `./dev.py test tests/unit/test_main_help.py tests/unit/test_menu_admission.py tests/integration/test_tickets.py tests/integration/test_stages.py tests/integration/test_merge.py tests/integration/test_watch.py`.

## Verification
```
./dev.py test tests/unit/test_intake_and_lift_retired.py tests/unit/test_main_help.py tests/unit/test_menu_admission.py
./dev.py test tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_tickets.py tests/integration/test_stages.py tests/integration/test_merge.py tests/integration/test_watch.py
```

## Definition of rejected
- `tickets.intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, `IntakeRefused`, `intake_stray_admission`, `lift_outbox`, `lift_prior_diff`, `_lift_files`, `_lift_decision`, or `lifted_report_paths` survives in any fenced `clutch/` module.
- Any cross-branch lift commit (`clutch(<stem>): run-record|checks|review|diagnosis|rework-proposal|harvest|prior-diff`) or file-intake commit (`clutch(<stem>): ticket`) is created during a run.
- Any compat shim or stub is left behind for `intake` or `lift_outbox`.
- Any test in `tests/unit/test_intake_and_lift_retired.py` spawns a subprocess, opens a socket, or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 25m
- stuck: 50m
