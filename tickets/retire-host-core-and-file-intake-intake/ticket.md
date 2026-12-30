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
- clutch/status.py::run_admission
- clutch/status.py::review_admission

## On-demand
- clutch/drain.py
- clutch/serve.py
- clutch/runner.py
- clutch/observe.py
- clutch/__main__.py

## Goal / Why
Deliver the file-intake half of part 3 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`, building on the already-merged `retire-host-core-and-file-intake-hostfiles` and `retire-host-core-and-file-intake-commit-lock`): delete `tickets.intake` and its helpers from the engine and remove all file-intake callers across `drain`, `serve`, `runner`, `observe`, `status`, `__main__`, and `mcp`. The cross-branch `lift` commit retirement follows in `retire-host-core-and-file-intake-lift`; the original single ticket's diff was too large to review in one prompt.

## Boundary contract
### File intake retirement (`clutch/tickets.py`, `clutch/status.py`, `clutch/runner.py`, `clutch/drain.py`, `clutch/serve.py`, `clutch/observe.py`, `clutch/__main__.py`, `clutch/mcp.py`)
- disposition: replace
- owner: clutch/tickets.py, clutch/status.py
- consumers: `clutch/drain.py`, `clutch/serve.py`, `clutch/runner.py`, `clutch/observe.py`, `clutch/__main__.py`, `clutch/mcp.py`, unit and integration tests
- observable change: Delete `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` from `clutch/tickets.py` (retaining `INTAKE_SIGNAL` solely for folding historical journal events and `_porcelain` for `drain.py`/`observe.py` porcelain parsing), and remove `pending_fn`, `porcelain_fn`, and `intake_claims_fn` from `tickets.lint_tickets`. Remove all `intake(...)` calls and intake imports across `clutch/drain.py`, `clutch/serve.py`, `clutch/runner.py`, `clutch/__main__.py`, `clutch/mcp.py`, and `clutch/observe.py`; delete `intake_stray_admission` and drop `intake_decision` and `stray` from `clutch/status.py::run_admission` and `intake_decision`, `stray`, and `pending` from `clutch/status.py::review_admission`. Cross-branch lift commits (`lift_outbox`, `lift_prior_diff`, `lifted_report_paths`) are untouched here.
- compatibility: Breaking removal of file-based `tickets.intake` as planned in `docs/workspace-mcp-plan.md` Phase 3; all in-repo callers, CLI help, docs, and tests are updated in this change with zero compat shims. Historical `ticket_intake` journal events remain readable via `INTAKE_SIGNAL` and `Status.intake`.
- acceptance: `clutch.tickets` exports none of `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, or `IntakeRefused`; `clutch.status` exports no `intake_stray_admission`; `lint_tickets`, `run_admission`, and `review_admission` signatures omit the removed parameters.
- tests: `tests/unit/test_file_intake_retired.py`, `tests/unit/test_main_help.py`, `tests/unit/test_help.py`, and `tests/integration/test_engine_text_verbs.py` (existing standing tests, read-only), plus the updated fenced unit and integration suites
- post-merge source of truth: `clutch/tickets.py`, `clutch/status.py`

## Scope in / Scope out
In:
- `clutch/tickets.py`: delete `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` (`_pending` has zero remaining callers once `lint_tickets` drops `pending_fn` and `serve.py`/`__main__.py` drop `_pending`; retain `INTAKE_SIGNAL` solely for historical journal folds and retain `_porcelain` solely for `clutch/drain.py` and `clutch/observe.py` git-status parsing); remove `pending_fn`, `porcelain_fn`, and `intake_claims_fn` parameters from `lint_tickets` so `lint_tickets` validates tickets directly without porcelain/intake stamping.
- `clutch/runner.py`: remove `IntakeRefused` and `intake` imports and the `intake(...)` calls in `run_ticket`, `confirm`, and `reject`; drop the 5th argument (`result.refused.get(stem)`) from `run_admission(...)`. Leave every `lift_outbox` call in place (retired by `retire-host-core-and-file-intake-lift`).
- `clutch/drain.py`: remove `intake` import and `await intake(...)` calls (keeping `_porcelain` and `INTAKE_SIGNAL`).
- `clutch/serve.py`: remove `IntakeRefused`, `_pending`, `_porcelain`, and `intake` imports, `intake_snapshot`, `self.intake_refusal`, and the `await intake(...)` block in `scan`.
- `clutch/__main__.py`: remove `IntakeRefused`, `_intake_claims`, `_pending`, `_porcelain`, and `intake` imports and calls (`ticket review` reviews without calling `intake` and passes only `(stem, facts, file_exists, ticket)` to `review_admission`; `_lint` calls `tickets.lint_tickets` without the removed intake callbacks); update CLI help descriptions for `ticket review`, `ticket order`, `ticket confirm`, `ticket reject`, and `engine run` to remove intake wording (`tests/unit/test_main_help.py` checks help structure and runs unchanged).
- `clutch/mcp.py`: remove `tickets.IntakeRefused` from the `except` tuple.
- `clutch/observe.py`: remove `intake_pending` and `_intake_plan_stem` imports and calls in `snapshot` / menu computation, and pass only `(stem, facts, file_exists, ticket)` to `run_admission` and `review_admission` (updating `MENU["clutchReview"]` and `MENU["clutchRun"]` input tuples accordingly).
- `clutch/status.py`: delete `intake_stray_admission`; drop `intake_decision` and `stray` parameters from `run_admission`, and drop `intake_decision`, `stray`, and `pending` parameters from `review_admission` (retaining `Status.intake` historical journal fold via `INTAKE_SIGNAL`).
- Update docs and help text to remove descriptions of file-based `tickets.intake` (keeping all `clutch/` files free of `dev.py` mentions, verified by the standing `tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py`): `clutch/help.py` status/verb help strings that mention intake commits; `docs/how-clutch-works.md` file-intake descriptions; `clutch/docs/host-authoring.md`, `clutch/docs/host-running.md`, `clutch/docs/host-contract.md` intake-commit wording.
- Create `tests/unit/test_file_intake_retired.py` (uses `tmp_path` only, zero subprocesses or sockets) with `test_tickets_and_status_intake_symbols_removed`: `clutch.tickets` omits `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused`; `clutch.status` omits `intake_stray_admission`; `inspect.signature(tickets.lint_tickets).parameters` omits `pending_fn`, `porcelain_fn`, and `intake_claims_fn`; `inspect.signature(status.run_admission).parameters` omits `intake_decision` and `stray`; and `inspect.signature(status.review_admission).parameters` omits `intake_decision`, `stray`, and `pending`.
- Delete the intake-only test and reproducer files: `tests/unit/test_intake_plan.py`, `tests/unit/test_intake_scope.py`, `tests/unit/test_runner_verdict_intake_refused.py`, `tests/unit/test_serve_scan_intake_refused.py`, `tests/integration/test_intake_keeps_draft.py`, `tests/integration/test_intake_scope.py`, `tests/regress_review_intakes_own_stem.py`.
- Update every remaining fenced helper, reproducer, and test that imports or monkeypatches `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `IntakeResult`, `IntakeRefused`, or `intake_stray_admission`, passes the removed `lint_tickets`/`run_admission`/`review_admission` parameters, or asserts a file-intake commit (`clutch(<stem>): ticket`): delete a test whose sole purpose is asserting a file-intake commit, and rewrite a surviving test to commit its fixture ticket directly and assert no intake commit is created. Keep any shared helper's return shape unchanged, because unfenced test modules import fenced helpers; grep `tests/` for importers of each helper you edit.
- `tests/unit/test_paved_roads.py` calls `run_admission` with only its 4 retained positional arguments and requires no edit.

Out:
- Deleting `lift_outbox`, `lift_prior_diff`, `_lift_files`, `_lift_decision`, or `lifted_report_paths`, or changing `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, or `clutch/daemon.py` (delivered by `retire-host-core-and-file-intake-lift`).
- Modifying `CLAUDE.md` or `AGENTS.md` (neither mentions intake, and no conduct rule changes).
- Modifying `README.md` or `vscode-clutchwork/README.md`.
- Modifying `clutch/pipeline.py`, `tests/integration/test_fileless_pipeline_e2e.py`, or `clutch/specs/ask/author.md`.
- Deleting historical `tickets/` files in this repository.
- Removing `INTAKE_SIGNAL` historical journal event folding in `clutch/status.py`, `clutch/drain.py`, `clutch/stats.py`, and `clutch/roadmap.py`.

## Scope fence
- clutch/tickets.py
- clutch/status.py
- clutch/runner.py
- clutch/drain.py
- clutch/serve.py
- clutch/__main__.py
- clutch/mcp.py
- clutch/observe.py
- clutch/help.py
- docs/how-clutch-works.md
- clutch/docs/host-authoring.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- tests/unit/test_file_intake_retired.py
- tests/unit/test_intake_plan.py
- tests/unit/test_intake_scope.py
- tests/unit/test_runner_verdict_intake_refused.py
- tests/unit/test_serve_scan_intake_refused.py
- tests/integration/test_intake_keeps_draft.py
- tests/integration/test_intake_scope.py
- tests/regress_review_intakes_own_stem.py
- tests/approval.py
- tests/daemon_helpers.py
- tests/drain_helpers.py
- tests/loop_helpers.py
- tests/harness/host_loop.py
- tests/harness/reliability_battery.py
- tests/regress_serve_parallel_admission.py
- tests/regress_serve_scan_head.py
- tests/regress_serve_scan_watch_off_exclusive.py
- tests/unit/test_admission_facts.py
- tests/unit/test_boundary_contract_shape.py
- tests/unit/test_daemon_helpers.py
- tests/unit/test_drain_no_roadmap.py
- tests/unit/test_drain_report_intake.py
- tests/unit/test_git_commit.py
- tests/unit/test_mcp_control_and_tickets.py
- tests/unit/test_menu_admission.py
- tests/unit/test_reject_reason_paths.py
- tests/unit/test_runner_verdict_reread.py
- tests/unit/test_serve_idle_poll.py
- tests/unit/test_serve_scan_head.py
- tests/unit/test_serve_scan_watch_locks.py
- tests/unit/test_supervise_idle_hooks.py
- tests/unit/test_ticket_budget_limits.py
- tests/unit/test_ticket_lint_host_hygiene.py
- tests/unit/test_ticket_write_consumers_runner.py
- tests/unit/test_verdict_extension.py
- tests/unit/test_verdict_menu_parity.py
- tests/integration/test_author.py
- tests/integration/test_bug_gate.py
- tests/integration/test_cli.py
- tests/integration/test_control_cli.py
- tests/integration/test_daemon_composition.py
- tests/integration/test_drain.py
- tests/integration/test_drain_upgrade.py
- tests/integration/test_inbox.py
- tests/integration/test_ladder.py
- tests/integration/test_lint_verb.py
- tests/integration/test_menu_verb_parity.py
- tests/integration/test_merge.py
- tests/integration/test_provider_cooldown_failover.py
- tests/integration/test_review_command.py
- tests/integration/test_serve_lifecycle.py
- tests/integration/test_serve_scan_head.py
- tests/integration/test_serve_scan_watch_overlap.py
- tests/integration/test_status.py
- tests/integration/test_ticket_write_serialization.py
- tests/integration/test_tickets.py
- tests/integration/test_watch.py

## Acceptance criteria
1. `clutch.tickets` omits `intake`, `intake_pending`, `_intake_plan_stem`, `_intake_claims`, `_intake_stray`, `_pending`, `IntakeResult`, and `IntakeRefused` (`hasattr` returns `False`); `clutch.status` omits `intake_stray_admission`; and `lint_tickets`, `run_admission`, and `review_admission` signatures omit their removed parameters (`pending_fn`, `porcelain_fn`, `intake_claims_fn`; `intake_decision`, `stray`; and `intake_decision`, `stray`, `pending` respectively), checked by `./dev.py test tests/unit/test_file_intake_retired.py::test_tickets_and_status_intake_symbols_removed`.
2. Every surviving fenced unit test, the CLI help and engine-text tests, and the fenced integration suites pass with zero surviving `tickets.intake` calls and zero intake commits created during runs, checked by `./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` and the test suites in `## Verification`.

## Verification
```
./dev.py test tests/unit/test_file_intake_retired.py tests/unit/test_main_help.py tests/unit/test_help.py tests/unit/test_admission_facts.py tests/unit/test_boundary_contract_shape.py tests/unit/test_daemon_helpers.py tests/unit/test_drain_no_roadmap.py tests/unit/test_drain_report_intake.py tests/unit/test_git_commit.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_menu_admission.py tests/unit/test_reject_reason_paths.py tests/unit/test_runner_verdict_reread.py tests/unit/test_serve_idle_poll.py tests/unit/test_serve_scan_head.py tests/unit/test_serve_scan_watch_locks.py tests/unit/test_supervise_idle_hooks.py tests/unit/test_ticket_budget_limits.py tests/unit/test_ticket_lint_host_hygiene.py tests/unit/test_ticket_write_consumers_runner.py tests/unit/test_verdict_extension.py tests/unit/test_verdict_menu_parity.py
./dev.py test tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py tests/integration/test_tickets.py tests/integration/test_drain.py tests/integration/test_drain_upgrade.py tests/integration/test_watch.py tests/integration/test_serve_lifecycle.py tests/integration/test_serve_scan_head.py tests/integration/test_serve_scan_watch_overlap.py tests/integration/test_merge.py tests/integration/test_inbox.py tests/integration/test_bug_gate.py tests/integration/test_ladder.py
```

## Definition of rejected
- Any deleted symbol (`clutch.tickets.{intake, intake_pending, _intake_plan_stem, _intake_claims, _intake_stray, _pending, IntakeResult, IntakeRefused}` or `clutch.status.intake_stray_admission`) survives (historical `INTAKE_SIGNAL`, `_porcelain`, and `Status.intake` are intentionally retained).
- Any compat shim or stub is left behind for `intake`.
- `tests/integration/test_engine_text_verbs.py::test_no_engine_text_names_dev_py` fails.
- Any test in `tests/unit/test_file_intake_retired.py` spawns a subprocess, opens a socket, or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 30m
- stuck: 60m