---
state: confirmed
source: human
priority: P1
kind: chore
---

## Depends on
- retire-host-core-and-file-intake-hostfiles

## Context
- docs/workspace-mcp-plan.md#2.
- docs/workspace-mcp-plan.md#4.
- clutch/lockfile.py
- clutch/git.py::Git
- clutch/merge.py::dirty_overlap
- clutch/tickets.py::intake
- clutch/serve.py
- clutch/observe.py
- clutch/help.py
- vscode-clutchwork/media/view.js

## Goal / Why
Deliver part 2 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`, building on `retire-host-core-and-file-intake-hostfiles` and paired with `retire-host-core-and-file-intake`): delete `CommitLock`, `CommitLockTimeout`, and `COMMIT_LOCK_WAIT_S` from `clutch/lockfile.py`, remove `commit_lock` from `Git` and every caller, remove `commitLock` / `lock.commit` from `observe.py`, `help.py`, `vscode-clutchwork/media/view.js`, and `clutch/ui/dashboard.html`, and update docs and tests so git operations no longer create or contend on `<state_dir>/commit.lock`.

## Boundary contract
### Commit lock retirement (`clutch/lockfile.py`, `clutch/git.py`, `clutch/observe.py`, `clutch/help.py`, `vscode-clutchwork/media/view.js`, `clutch/ui/dashboard.html`)
- disposition: replace
- owner: clutch/lockfile.py, clutch/git.py, clutch/observe.py, clutch/help.py
- consumers: `clutch/__main__.py`, `clutch/mcp.py`, `clutch/doctor.py`, `clutch/providers.py`, `clutch/merge.py`, `clutch/tickets.py`, `clutch/serve.py`, `eval/diagnose.py`, `eval/harness.py`, `eval/visual_harness.py`, `hosts/fixture/bin/claude`, `vscode-clutchwork/media/view.js`, `clutch/ui/dashboard.html`, unit and integration tests
- observable change: Delete `CommitLock`, `CommitLockTimeout`, and `COMMIT_LOCK_WAIT_S` from `clutch/lockfile.py`; remove the `commit_lock` keyword argument and `self._commit_lock` context managers from `clutch/git.py::Git`; remove `async with ..._commit_lock` and `CommitLockTimeout` handling from `clutch/merge.py`, `clutch/tickets.py`, `clutch/serve.py`, `clutch/__main__.py`, `clutch/mcp.py`, `clutch/doctor.py`, and `clutch/providers.py`; remove `CommitLock` imports and `commit_lock=` arguments from `eval/diagnose.py`, `eval/harness.py`, `eval/visual_harness.py`, and `hosts/fixture/bin/claude`; remove `commitLock` and `headerHelp["commit"]` from `clutch/observe.py::snapshot` and `"commit"` from `clutch/help.py`'s `lock` topics; remove the commit-lock header icon from `vscode-clutchwork/media/view.js` and regenerate `clutch/ui/dashboard.html` via `./dev.py ui-bundle`.
- compatibility: Breaking removal of `CommitLock`, `CommitLockTimeout`, `Git(..., commit_lock=...)`, and snapshot `commitLock` / `lock.commit` as planned in `docs/workspace-mcp-plan.md` Phase 3; all in-repo callers, JS renderers, docs, and tests are updated in this change with zero compat shims. `Lockfile` (`clutch.lock`) and `Git.main_write()` remain unchanged.
- acceptance: `clutch.lockfile` exports neither `CommitLock`, `CommitLockTimeout`, nor `COMMIT_LOCK_WAIT_S`; `Git.__init__` accepts no `commit_lock` parameter (passing `commit_lock=` raises `TypeError`); `help.TOPICS` omits `"lock.commit"`; `observe.snapshot` omits `"commitLock"` and `headerHelp["commit"]`; `dev.build_ui_bundle` and dashboard/extension JS harnesses pass without `commitLock`.
- tests: `tests/unit/test_commit_lock_retired.py`, `tests/unit/test_help.py`, `tests/unit/test_main_help.py`, `tests/unit/test_git_fake.py`, `tests/integration/test_help.py`, `tests/integration/test_mcp_app_dashboard.py`, `tests/integration/test_watch.py`, `tests/integration/test_git.py`, `tests/integration/test_lockfile.py`, `tests/integration/test_unified_serve_e2e.py`, `tests/integration/test_multi_project_parallel_e2e.py`
- post-merge source of truth: `clutch/lockfile.py`, `clutch/git.py`, `clutch/observe.py`, `clutch/help.py`

## Scope in / Scope out
In:
- `clutch/lockfile.py`: delete `COMMIT_LOCK_WAIT_S`, `CommitLockTimeout`, and `CommitLock` (keeping `Lockfile`, `LockHeld`, `ENGINE_VERBS`, `_read_holder`).
- `clutch/git.py`: remove `CommitLock` import, remove `commit_lock` parameter and `self._commit_lock` attribute from `Git.__init__`, and remove every `async with self._commit_lock:` block in `Git`.
- `clutch/merge.py`: remove `async with ctx.git._commit_lock:` in `dirty_overlap` (keeping `async with ctx.git.main_write():`).
- `clutch/tickets.py`: remove `async with git._commit_lock:` and `await git._commit_lock._sleep(0.1)` in `intake` (keeping `async with git.main_write():` until `retire-host-core-and-file-intake` deletes `intake`).
- `clutch/serve.py`: remove `CommitLockTimeout` import and `except CommitLockTimeout` branch in `scan`.
- `clutch/__main__.py`: remove `CommitLock` and `CommitLockTimeout` imports, drop `commit_lock=...` from `Git(...)` constructions, remove `async with CommitLock(...)` around `meta refresh`, remove `CommitLockTimeout` from the `except` tuple, and change the `meta refresh` help lock text from `Commit lock only.` to `None.`.
- `clutch/mcp.py`: remove `CommitLock` and `CommitLockTimeout` imports, drop `commit_lock=...` from `git_factory(...)`, and remove `CommitLockTimeout` from the `except` tuple.
- `clutch/doctor.py` and `clutch/providers.py`: remove `CommitLock` imports and drop `commit_lock=...` from `Git(...)` constructions.
- `eval/diagnose.py` (lines 22, 236), `eval/harness.py` (lines 35, 448, 534), `eval/visual_harness.py` (lines 19, 166), and `hosts/fixture/bin/claude` (lines 64, 67): remove the `CommitLock` import and the `commit_lock=CommitLock(...)` argument from each `Git(...)` construction.
- `clutch/observe.py`: remove `commit_lock, _ = lock_display(state, "commit.lock")`, `"commitLock": commit_lock`, and `"commit": "lock.commit"` from `headerHelp`.
- `clutch/help.py`: remove `"commit"` from `_add("lock", ...)` so only `"engine"` remains.
- `vscode-clutchwork/media/view.js`: remove the `commitLock` icon and `headerHelp.commit` references from `render(snap)` (rendering `'engine ', lock, ...countNodes`).
- `clutch/ui/dashboard.html`: regenerate via `./dev.py ui-bundle` so the bundled dashboard matches `vscode-clutchwork/media/view.js`.
- Update documentation to remove `commit.lock` references:
  - `clutch/docs/host-contract.md`: remove `<state_dir>/commit.lock` sentences from `## Operating facts` and `## Instance custody`.
  - `clutch/docs/host-running.md`: reword the `meta refresh` verb row (line 58) so it no longer says it runs under the commit lock.
  - `docs/how-clutch-works.md`: remove the `commit.lock` table row in section 10.1 and `commit.lock` mentions in intake/lock prose.
- Create `tests/unit/test_commit_lock_retired.py` (using `tmp_path` only, no subprocesses):
  - `test_lockfile_retires_commit_lock_symbols`: `CommitLock`, `CommitLockTimeout`, and `COMMIT_LOCK_WAIT_S` are absent from `clutch.lockfile`.
  - `test_git_init_has_no_commit_lock_param`: `inspect.signature(Git.__init__).parameters` has no `commit_lock` and calling `Git(exec_, env={}, timeout=1.0, commit_lock=None)` raises `TypeError`.
  - `test_help_and_snapshot_omit_commit_lock`: `"lock.commit"` is absent from `help.TOPICS`, and `observe.snapshot` omits `"commitLock"` and `"commit"` from `headerHelp`.
- Delete the 5 `CommitLock`-only unit test files: `tests/unit/test_commit_lock.py`, `tests/unit/test_serve_commit_lock_timeout.py`, `tests/unit/test_merge_dirty_commit_lock.py`, `tests/unit/test_intake_commit_lock_release.py`, `tests/unit/test_intake_lock_order.py`.
- Update all remaining JS test fixtures (`tests/vscode_draw_failure.js`, `tests/ui_shared_renderers.js`, `tests/mcp_app_dashboard.js`, `tests/mcp_app_dashboard_history.js`, `tests/mcp_app_dashboard_pin_action_repo.js`, `tests/mcp_app_dashboard_proxy_recovery.js`, `tests/mcp_app_dashboard_stopped.js`, `tests/mcp_app_dashboard_switch_errors.js`) to drop `commit` from `headerHelp`/`help` and any `commitLock` assertions.
- Update all remaining Python test helpers and tests that pass `commit_lock=...` to `Git(...)`, import `CommitLock`/`CommitLockTimeout`, set `_commit_lock`, or assert `"lock.commit"` / `"commitLock"` / `"commit.lock"`:
  - `tests/git_fake.py`, `tests/approval.py`, `tests/misc_helpers.py`, `tests/regress_retro_reemit_skip.py`, `tests/regress_status_optional_locks.py`, `tests/regress_merge_config_local.py` (drop `_commit_lock` from the `SimpleNamespace` at line 18), `tests/harness/daemon_soak.py`, `tests/harness/host_loop.py`, `tests/harness/reliability_battery.py`, `tests/harness/shakeout/bench.py`, `tests/harness/shakeout/run.py`.
  - `tests/unit/test_help.py`, `tests/unit/test_evidence_rusage_record.py`, `tests/unit/test_git_commit.py`, `tests/unit/test_git_commit_edit.py`, `tests/unit/test_git_fake.py` (drop the `fake._commit_lock` assertion at line 65, keeping its `main_write` coverage), `tests/unit/test_git_main_write.py`, `tests/unit/test_git_merged_tickets_parse.py`, `tests/unit/test_git_ticket_touches.py`, `tests/unit/test_git_tree_id.py`, `tests/unit/test_history_limits.py`, `tests/unit/test_intake_plan.py` (drop the `git._commit_lock = Lock()` assignment at line 42 and any import or lock fixture it leaves unused), `tests/unit/test_main_help.py` (change the `refresh` lock expectation at line 107 from `Commit lock only.` to `None.`), `tests/unit/test_main_ticket_group.py`, `tests/unit/test_main_ticket_verdicts.py`, `tests/unit/test_main_view_group.py`, `tests/unit/test_mcp_control_and_tickets.py`, `tests/unit/test_menu_admission.py` (drop the `git._commit_lock = Lock()` assignment at line 266 and any import it leaves unused), `tests/unit/test_mergequeue_reset_on_incomplete_admit.py`, `tests/unit/test_misc_helpers.py`, `tests/unit/test_reject_reason_paths.py`, `tests/unit/test_release.py`, `tests/unit/test_release_changelog.py`, `tests/unit/test_release_publish.py`, `tests/unit/test_stats_boundary_outcomes.py`, `tests/unit/test_ticket_write_consumers_rework.py`, `tests/unit/test_verdict_extension.py`.
  - `tests/integration/test_author.py`, `tests/integration/test_box.py`, `tests/integration/test_checkpoint.py`, `tests/integration/test_cli.py`, `tests/integration/test_control_cli.py`, `tests/integration/test_daemon_composition.py`, `tests/integration/test_daemon_soak.py`, `tests/integration/test_daemon_soak_runner.py`, `tests/integration/test_drain.py`, `tests/integration/test_fileless_pipeline_e2e.py`, `tests/integration/test_fixture_host.py`, `tests/integration/test_gates.py`, `tests/integration/test_git.py`, `tests/integration/test_git_merged_tickets.py`, `tests/integration/test_git_tree_id.py`, `tests/integration/test_host_onboarding_doc.py`, `tests/integration/test_image_candidates_select.py`, `tests/integration/test_inbox.py`, `tests/integration/test_lint_verb.py`, `tests/integration/test_lockfile.py`, `tests/integration/test_menu_verb_parity.py`, `tests/integration/test_merge.py`, `tests/integration/test_mergequeue.py`, `tests/integration/test_meta_refresh_commit_lock.py`, `tests/integration/test_reconcile.py`, `tests/integration/test_reject_queue.py`, `tests/integration/test_release.py`, `tests/integration/test_release_publish.py`, `tests/integration/test_requisition.py`, `tests/integration/test_review_command.py`, `tests/integration/test_roadmap_merged.py`, `tests/integration/test_roadmap_named_stem.py`, `tests/integration/test_roadmap_refile.py`, `tests/integration/test_roadmap_ship.py`, `tests/integration/test_roadmap_status.py`, `tests/integration/test_snapshot_cache_facts.py`, `tests/integration/test_stages.py`, `tests/integration/test_stale_running.py`, `tests/integration/test_status.py`, `tests/integration/test_ticket_write_serialization.py`, `tests/integration/test_tickets.py`, `tests/integration/test_unified_serve_e2e.py` (drop the `CommitLock` import at line 17 and `commit_lock=` at line 38), `tests/integration/test_watch.py`.
  - `tests/integration/test_multi_project_parallel_e2e.py` (arrived with the merge of `multi-project-parallel-dispatch-merge`): delete `from clutch.lockfile import CommitLock` (line 18) and the now-unused `from datetime import UTC, datetime` (line 11), and change line 51 to `Git(executor, env=env, timeout=30)`; keep `import asyncio`, which lines 36 and 106 still use.
  - Note on `retire-host-core-and-file-intake-hostfiles` (unmerged dependency): that ticket deletes `tests/integration/test_hostfiles.py` and the `host core` tests in `tests/unit/test_main_host_group.py` (which held the only `CommitLock` references in that file) and updates `clutch/__main__.py`, `clutch/mcp.py`, `clutch/doctor.py`, `clutch/docs/host-contract.md`, `docs/how-clutch-works.md`, and `tests/integration/test_host_onboarding_doc.py`. This ticket runs after it merges and removes only the `CommitLock` / `commit.lock` parts in those shared files.
  - Note on `multi-project-parallel-dispatch-merge` (merged): it overlapped on `clutch/docs/host-running.md`, `clutch/__main__.py`, `clutch/tickets.py`, and `docs/how-clutch-works.md` on disjoint lines; this ticket removes only `CommitLock` / `commit.lock` references there and updates the `meta refresh` row at `clutch/docs/host-running.md` line 58.
- Before finishing, search `clutch/`, `eval/`, `hosts/`, and `tests/` for `CommitLock`, `commit_lock`, and `commit.lock`; a match outside the scope fence means a fence repair, never a compatibility shim.

Out:
- Retiring `Lockfile` (`clutch.lock`) or `Git.main_write()`.
- Retiring `tickets.intake` and cross-branch `lift` commits (handled by `retire-host-core-and-file-intake`).
- Editing `clutch/hostfiles.py` or `CoreDriftGate` (already deleted by `retire-host-core-and-file-intake-hostfiles`).

## Scope fence
- clutch/lockfile.py
- clutch/git.py
- clutch/merge.py
- clutch/tickets.py
- clutch/serve.py
- clutch/__main__.py
- clutch/mcp.py
- clutch/doctor.py
- clutch/observe.py
- clutch/providers.py
- clutch/help.py
- eval/diagnose.py
- eval/harness.py
- eval/visual_harness.py
- hosts/fixture/bin/claude
- vscode-clutchwork/media/view.js
- clutch/ui/dashboard.html
- clutch/docs/host-contract.md
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- tests/unit/test_commit_lock_retired.py
- tests/unit/test_commit_lock.py
- tests/unit/test_serve_commit_lock_timeout.py
- tests/unit/test_merge_dirty_commit_lock.py
- tests/unit/test_intake_commit_lock_release.py
- tests/unit/test_intake_lock_order.py
- tests/vscode_draw_failure.js
- tests/ui_shared_renderers.js
- tests/mcp_app_dashboard.js
- tests/mcp_app_dashboard_history.js
- tests/mcp_app_dashboard_pin_action_repo.js
- tests/mcp_app_dashboard_proxy_recovery.js
- tests/mcp_app_dashboard_stopped.js
- tests/mcp_app_dashboard_switch_errors.js
- tests/git_fake.py
- tests/approval.py
- tests/misc_helpers.py
- tests/regress_retro_reemit_skip.py
- tests/regress_status_optional_locks.py
- tests/regress_merge_config_local.py
- tests/harness/daemon_soak.py
- tests/harness/host_loop.py
- tests/harness/reliability_battery.py
- tests/harness/shakeout/bench.py
- tests/harness/shakeout/run.py
- tests/unit/test_help.py
- tests/unit/test_evidence_rusage_record.py
- tests/unit/test_git_commit.py
- tests/unit/test_git_commit_edit.py
- tests/unit/test_git_fake.py
- tests/unit/test_git_main_write.py
- tests/unit/test_git_merged_tickets_parse.py
- tests/unit/test_git_ticket_touches.py
- tests/unit/test_git_tree_id.py
- tests/unit/test_history_limits.py
- tests/unit/test_intake_plan.py
- tests/unit/test_main_help.py
- tests/unit/test_main_ticket_group.py
- tests/unit/test_main_ticket_verdicts.py
- tests/unit/test_main_view_group.py
- tests/unit/test_mcp_control_and_tickets.py
- tests/unit/test_menu_admission.py
- tests/unit/test_mergequeue_reset_on_incomplete_admit.py
- tests/unit/test_misc_helpers.py
- tests/unit/test_reject_reason_paths.py
- tests/unit/test_release.py
- tests/unit/test_release_changelog.py
- tests/unit/test_release_publish.py
- tests/unit/test_stats_boundary_outcomes.py
- tests/unit/test_ticket_write_consumers_rework.py
- tests/unit/test_verdict_extension.py
- tests/integration/test_author.py
- tests/integration/test_box.py
- tests/integration/test_checkpoint.py
- tests/integration/test_cli.py
- tests/integration/test_control_cli.py
- tests/integration/test_daemon_composition.py
- tests/integration/test_daemon_soak.py
- tests/integration/test_daemon_soak_runner.py
- tests/integration/test_drain.py
- tests/integration/test_fileless_pipeline_e2e.py
- tests/integration/test_fixture_host.py
- tests/integration/test_gates.py
- tests/integration/test_git.py
- tests/integration/test_git_merged_tickets.py
- tests/integration/test_git_tree_id.py
- tests/integration/test_host_onboarding_doc.py
- tests/integration/test_image_candidates_select.py
- tests/integration/test_inbox.py
- tests/integration/test_lint_verb.py
- tests/integration/test_lockfile.py
- tests/integration/test_menu_verb_parity.py
- tests/integration/test_merge.py
- tests/integration/test_mergequeue.py
- tests/integration/test_meta_refresh_commit_lock.py
- tests/integration/test_multi_project_parallel_e2e.py
- tests/integration/test_reconcile.py
- tests/integration/test_reject_queue.py
- tests/integration/test_release.py
- tests/integration/test_release_publish.py
- tests/integration/test_requisition.py
- tests/integration/test_review_command.py
- tests/integration/test_roadmap_merged.py
- tests/integration/test_roadmap_named_stem.py
- tests/integration/test_roadmap_refile.py
- tests/integration/test_roadmap_ship.py
- tests/integration/test_roadmap_status.py
- tests/integration/test_snapshot_cache_facts.py
- tests/integration/test_stages.py
- tests/integration/test_stale_running.py
- tests/integration/test_status.py
- tests/integration/test_ticket_write_serialization.py
- tests/integration/test_tickets.py
- tests/integration/test_unified_serve_e2e.py
- tests/integration/test_watch.py

## Acceptance criteria
1. `CommitLock`, `CommitLockTimeout`, and `COMMIT_LOCK_WAIT_S` are absent from `clutch.lockfile` (`hasattr` returns `False`, not a class or constant), `Git.__init__` accepts no `commit_lock` parameter (passing `commit_lock=None` raises `TypeError`), `help.TOPICS` omits `"lock.commit"`, and `observe.snapshot` omits `"commitLock"` and `headerHelp["commit"]`, checked by `./dev.py test tests/unit/test_commit_lock_retired.py tests/unit/test_help.py tests/integration/test_help.py`.
2. `vscode-clutchwork/media/view.js` and the regenerated `clutch/ui/dashboard.html` render the header without a commit-lock icon or `headerHelp.commit`, and the MCP dashboard and UI renderer harnesses pass, checked by `./dev.py test tests/unit/test_dev_ui_bundle.py tests/unit/test_mcp_app_dashboard.py tests/integration/test_mcp_app_dashboard.py`.
3. `Git`, `Lockfile`, `meta refresh`, `watch`, `host-contract.md` onboarding, fileless E2E, and multi-project parallel E2E tests pass with zero `commit_lock` / `CommitLock` references, checked by `./dev.py test tests/integration/test_git.py tests/integration/test_lockfile.py tests/integration/test_watch.py tests/integration/test_meta_refresh_commit_lock.py tests/integration/test_host_onboarding_doc.py tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_multi_project_parallel_e2e.py`.

## Verification
```
./dev.py test tests/unit/test_commit_lock_retired.py tests/unit/test_help.py tests/unit/test_dev_ui_bundle.py tests/unit/test_mcp_app_dashboard.py
./dev.py test tests/integration/test_help.py tests/integration/test_mcp_app_dashboard.py tests/integration/test_git.py tests/integration/test_lockfile.py tests/integration/test_watch.py tests/integration/test_meta_refresh_commit_lock.py tests/integration/test_host_onboarding_doc.py tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_multi_project_parallel_e2e.py
```

## Definition of rejected
- `CommitLock`, `CommitLockTimeout`, `COMMIT_LOCK_WAIT_S`, `commit_lock`, or `commit.lock` survives anywhere in `clutch/` or `vscode-clutchwork/media/view.js`.
- `Git.__init__` keeps an optional/default `commit_lock=None` compat shim instead of removing the parameter.
- `clutch/ui/dashboard.html` is hand-edited instead of regenerated via `./dev.py ui-bundle`.
- Any test in `tests/unit/test_commit_lock_retired.py` spawns a subprocess or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m