---
state: confirmed
source: human
priority: P1
kind: chore
---

## Depends on
- fileless-ticket-handoff-pipeline

## Context
- docs/workspace-mcp-plan.md#2.
- docs/workspace-mcp-plan.md#4.
- clutch/hostfiles.py
- clutch/gates.py::ENGINE_GATE_CODES
- clutch/stages.py::CHECK_GATES
- clutch/stages.py::Evidence
- clutch/doctor.py
- clutch/__main__.py
- clutch/mcp.py
- test-gate.toml

## Goal / Why
Deliver part 1 of 3 for `docs/roadmap.md` row 239 (`retire-host-core-and-file-intake`, Phase 3 of `docs/workspace-mcp-plan.md`, paired with `retire-host-core-and-file-intake-commit-lock` and `retire-host-core-and-file-intake`): delete `clutch/hostfiles.py`, `CoreDriftGate`, `"core_drift"` from `ENGINE_GATE_CODES`, the `clutch host core` CLI subcommand, and `stale_core` / `MarkerCorruption` checks so target repositories require zero managed `clutch:core` markers in `AGENTS.md` or `CLAUDE.md` to pass `host doctor`, engine startup, Check, and Merge gates.

## Boundary contract
### Managed conduct retirement (`clutch/hostfiles.py`, `clutch/gates.py`, `clutch/stages.py`, `clutch/doctor.py`, `clutch/__main__.py`, `clutch/mcp.py`)
- disposition: replace
- owner: clutch/gates.py, clutch/stages.py, clutch/doctor.py, clutch/__main__.py, clutch/mcp.py
- consumers: CLI (`clutch host`, `clutch engine`), `clutch mcp serve`, Check/Merge gate runner (`CHECK_GATES`), `host doctor`, unit and integration tests
- observable change: Delete `clutch/hostfiles.py` (`CORE_TEMPLATE`, `BEGIN`, `END`, `MarkerCorruption`, `parse`, `render`, `classify_core`, `refresh`, `stale_core`, `committed_core`, `CoreDriftGate`); remove `"core_drift"` from `clutch/gates.py::ENGINE_GATE_CODES` (12 codes become 11); remove `CoreDriftGate` from `clutch/stages.py::CHECK_GATES` and `core_files`/`core_template`/`core_findings` from `Evidence` (dropping `committed_core` collection); remove the `clutch host core` subcommand, `handle_core`, `stale_core` startup refusal, and `hostfiles.MarkerCorruption` exception handling from `clutch/__main__.py` and `clutch/mcp.py`; remove the `"core"` check row from `clutch/doctor.py` so `host doctor` reports `["venv", "config", "git", "lock", "journal"]`; remove `"clutch/hostfiles.py"` from `test-gate.toml`.
- compatibility: Breaking removal of `clutch.hostfiles`, `clutch host core`, and the `core_drift` gate as planned in `docs/workspace-mcp-plan.md` Phase 3; all in-repo callers, docs, and tests are updated or removed in this change with zero compat shims. Target repositories without `AGENTS.md` or `CLAUDE.md` markers now pass Check and `host doctor`.
- acceptance: Importing `clutch.hostfiles` raises `ModuleNotFoundError`; `"core_drift"` is absent from `ENGINE_GATE_CODES` and `CoreDriftGate` is absent from `CHECK_GATES`; `clutch host core` exits with code 2 (unrecognized subcommand); `host doctor` runs `["venv", "config", "git", "lock", "journal"]` without requiring conduct markers; Check gates pass on a repository with zero `AGENTS.md` / `CLAUDE.md` files or markers.
- tests: `tests/unit/test_check_no_core_markers.py`, `tests/unit/test_main_host_group.py`, `tests/unit/test_meta_drift_gate.py`, `tests/integration/test_closed_sets.py`, `tests/integration/test_doctor.py`, `tests/integration/test_gates.py`, `tests/integration/test_host_onboarding_doc.py`
- post-merge source of truth: `clutch/gates.py`, `clutch/stages.py`, `clutch/doctor.py`, `clutch/__main__.py`, `clutch/mcp.py`

## Scope in / Scope out
In:
- Delete `clutch/hostfiles.py` and remove `"clutch/hostfiles.py" = 17` from `test-gate.toml`.
- `clutch/gates.py`: remove `"core_drift"` from `ENGINE_GATE_CODES`.
- `clutch/stages.py`: remove `from clutch.hostfiles import CORE_TEMPLATE, CoreDriftGate, committed_core`, remove `core_files`, `core_template`, and `core_findings` from `Evidence`, remove `**await committed_core(worktree, ctx.config, ctx.git)` from Check artifact gathering, and remove `CoreDriftGate()` from `CHECK_GATES`.
- `clutch/__main__.py`: remove `hostfiles` and `routed_conduct_paths` imports, remove the `core` subparser under `host`, `handle_core`, `"core": handle_core` dispatch, the `hostfiles.stale_core(...)` refusal block before engine verbs, and `hostfiles.MarkerCorruption` from the `except` tuple; update the `host` group description and `host doctor` description so neither mentions managed conduct blocks.
- `clutch/mcp.py`: remove `hostfiles` import and `hostfiles.MarkerCorruption` from the `except` tuple.
- `clutch/doctor.py`: remove `from clutch.hostfiles import stale_core` and the `"core"` check row block.
- Update documentation to remove `clutch host core` and `core_drift` references:
  - `README.md`: remove `clutch host core` setup/command instructions.
  - `docs/how-clutch-works.md`: remove the `host core` verb row, the `core_drift` gate row, and the section 12 bullets describing `clutch host core` and `core_drift`.
  - `clutch/docs/host-running.md`: remove the `host core` verb row.
  - `clutch/docs/host-contract.md`: remove step 6 (`clutch host core`) from `## Onboarding a host` (renumbering remaining steps) and remove the `clutch host core` / `core_drift` paragraphs in `## Managed conduct and ticket ownership` and the Antigravity note.
  - `clutch/docs/host-antigravity.md`: remove the `clutch host core` sentence.
- Create `tests/unit/test_check_no_core_markers.py` (using `tmp_path` only, no subprocesses or repo reads):
  - `test_hostfiles_module_removed`: importing `clutch.hostfiles` raises `ModuleNotFoundError`.
  - `test_core_drift_removed_from_gates_and_check_gates`: `"core_drift"` is not in `gates.ENGINE_GATE_CODES` and no gate in `stages.CHECK_GATES` has `code == "core_drift"`.
  - `test_check_gates_pass_without_conduct_markers`: `gates.run_gates(stages.CHECK_GATES, artifact, tmp_path)` passes on a clean `tmp_path` directory with zero conduct files or markers (not failing with `core_drift`).
- Delete the 9 `hostfiles`-only test files: `tests/unit/test_hostfiles.py`, `tests/unit/test_hostfiles_docs_on_main.py`, `tests/unit/test_hostfiles_duckdb_rule.py`, `tests/unit/test_hostfiles_meta_rule.py`, `tests/unit/test_hostfiles_open_threads_rule.py`, `tests/unit/test_hostfiles_queue_automation.py`, `tests/unit/test_hostfiles_supervisor_verdicts.py`, `tests/integration/test_hostfiles.py`, `tests/integration/test_core_supervisor_verdicts.py`.
- Update all remaining tests and helpers that import `clutch.hostfiles`, monkeypatch `stale_core`/`committed_core`, or assert `core_drift` / `host core` / the `"core"` doctor row / the `ENGINE_GATE_CODES` count:
  - Helpers & harnesses: `tests/cli_helpers.py`, `tests/stages_helpers.py`, `tests/harness/daemon_soak.py`, `tests/harness/reliability_battery.py`, `tests/harness/shakeout/bench.py`, `tests/regress_requisition_prior_review.py`, `tests/regress_review_intakes_own_stem.py` (stop importing `hostfiles.render` when seeding test repos).
  - Unit tests: `tests/unit/test_diff_budget_config.py`, `tests/unit/test_doctor_overdue.py`, `tests/unit/test_evidence_warn_threshold.py`, `tests/unit/test_main_host_group.py`, `tests/unit/test_mcp_control_and_tickets.py`, `tests/unit/test_meta_drift_gate.py` (change `test_gate_severity_and_bypass`'s `assert len(ENGINE_GATE_CODES) == 12` to `== 11`), `tests/unit/test_parallel_config.py`, `tests/unit/test_route_kinds_judge.py`, `tests/unit/test_route_panel_config.py`.
  - Integration tests: `tests/integration/test_ask_queue_automation.py`, `tests/integration/test_cli.py`, `tests/integration/test_closed_sets.py`, `tests/integration/test_contention_rules.py`, `tests/integration/test_doctor.py`, `tests/integration/test_drain.py`, `tests/integration/test_fixture_host.py`, `tests/integration/test_gates.py`, `tests/integration/test_host_contract.py`, `tests/integration/test_host_onboarding_doc.py`, `tests/integration/test_merge.py`, `tests/integration/test_mergequeue.py`, `tests/integration/test_providers.py`, `tests/integration/test_serve_admission.py`, `tests/integration/test_stages.py`.

Out:
- Retiring `CommitLock` / `CommitLockTimeout` (handled by `retire-host-core-and-file-intake-commit-lock`).
- Retiring `tickets.intake` and cross-branch `lift` commits (handled by `retire-host-core-and-file-intake`).
- Removing `clutch:core` blocks from this repository's `AGENTS.md` / `CLAUDE.md` (deferred to `mcp-vibe-instructions-and-bootstrap`, `docs/roadmap.md` row 243).
- Removing `routed_conduct_paths` from `clutch/providers.py`.
- Editing historical plan documents under `docs/*-plan.md` or `docs/roadmap.md`.
- Editing `docs/mcp-server-notes.md` (left for the Suggestion Box follow-up box-001210-92aece26).

## Scope fence
- clutch/hostfiles.py
- clutch/gates.py
- clutch/stages.py
- clutch/__main__.py
- clutch/mcp.py
- clutch/doctor.py
- test-gate.toml
- README.md
- docs/how-clutch-works.md
- clutch/docs/host-running.md
- clutch/docs/host-contract.md
- clutch/docs/host-antigravity.md
- tests/unit/test_check_no_core_markers.py
- tests/unit/test_hostfiles.py
- tests/unit/test_hostfiles_docs_on_main.py
- tests/unit/test_hostfiles_duckdb_rule.py
- tests/unit/test_hostfiles_meta_rule.py
- tests/unit/test_hostfiles_open_threads_rule.py
- tests/unit/test_hostfiles_queue_automation.py
- tests/unit/test_hostfiles_supervisor_verdicts.py
- tests/integration/test_hostfiles.py
- tests/integration/test_core_supervisor_verdicts.py
- tests/cli_helpers.py
- tests/stages_helpers.py
- tests/harness/daemon_soak.py
- tests/harness/reliability_battery.py
- tests/harness/shakeout/bench.py
- tests/regress_requisition_prior_review.py
- tests/regress_review_intakes_own_stem.py
- tests/unit/test_diff_budget_config.py
- tests/unit/test_doctor_overdue.py
- tests/unit/test_evidence_warn_threshold.py
- tests/unit/test_main_host_group.py
- tests/unit/test_mcp_control_and_tickets.py
- tests/unit/test_meta_drift_gate.py
- tests/unit/test_parallel_config.py
- tests/unit/test_route_kinds_judge.py
- tests/unit/test_route_panel_config.py
- tests/integration/test_ask_queue_automation.py
- tests/integration/test_cli.py
- tests/integration/test_closed_sets.py
- tests/integration/test_contention_rules.py
- tests/integration/test_doctor.py
- tests/integration/test_drain.py
- tests/integration/test_fixture_host.py
- tests/integration/test_gates.py
- tests/integration/test_host_contract.py
- tests/integration/test_host_onboarding_doc.py
- tests/integration/test_merge.py
- tests/integration/test_mergequeue.py
- tests/integration/test_providers.py
- tests/integration/test_serve_admission.py
- tests/integration/test_stages.py

## Acceptance criteria
1. `clutch/hostfiles.py` is deleted (importing `clutch.hostfiles` raises `ModuleNotFoundError`, not returning a module), `"core_drift"` is absent from `clutch/gates.py::ENGINE_GATE_CODES`, `CoreDriftGate` is absent from `clutch/stages.py::CHECK_GATES`, and `gates.run_gates(stages.CHECK_GATES, ...)` passes on a target directory with zero `AGENTS.md` / `CLAUDE.md` files rather than failing with `core_drift`, checked by `./dev.py test tests/unit/test_check_no_core_markers.py tests/integration/test_closed_sets.py`.
2. `clutch host core` is removed from `clutch/__main__.py` (parsing `["host", "core"]` exits with code 2, not 0) and `clutch/doctor.py` checks `["venv", "config", "git", "lock", "journal"]` without a `"core"` row or `stale_core` refusal, checked by `./dev.py test tests/unit/test_main_host_group.py tests/integration/test_doctor.py tests/integration/test_host_onboarding_doc.py`.
3. All affected unit and integration tests (including help, MCP, gates, stages, merge, drain, and CLI suites) pass with zero surviving `clutch.hostfiles` imports or `core_drift` assertions, and the `ENGINE_GATE_CODES` count assertion is 11, checked by `./dev.py test tests/unit/test_main_help.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_meta_drift_gate.py tests/integration/test_gates.py tests/integration/test_merge.py tests/integration/test_host_contract.py tests/integration/test_contention_rules.py tests/integration/test_ask_queue_automation.py`.

## Verification
```
./dev.py test tests/unit/test_check_no_core_markers.py tests/unit/test_main_host_group.py tests/unit/test_main_help.py tests/unit/test_mcp_control_and_tickets.py tests/unit/test_meta_drift_gate.py
./dev.py test tests/integration/test_closed_sets.py tests/integration/test_doctor.py tests/integration/test_gates.py tests/integration/test_host_onboarding_doc.py tests/integration/test_host_contract.py tests/integration/test_contention_rules.py tests/integration/test_ask_queue_automation.py
```

## Definition of rejected
- `clutch/hostfiles.py`, `CoreDriftGate`, `"core_drift"` in `ENGINE_GATE_CODES`, `clutch host core`, or `stale_core` survives anywhere in `clutch/`.
- Any compat shim or stub module is left behind at `clutch/hostfiles.py` or in `clutch/__main__.py`.
- Any test in `tests/unit/test_check_no_core_markers.py` spawns a subprocess or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m