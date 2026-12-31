---
state: draft
source: human
priority: P0
kind: bug
agent_tier: medium
agent_effort: medium
---

## Depends on
none

## Context
- clutch/observe.py::MENU
- clutch/observe.py::ticket_menu_inputs
- clutch/observe.py::extension_fields
- clutch/observe.py::snapshot
- clutch/help.py::COMMANDS
- tests/integration/test_menu_verb_parity.py
- tests/integration/test_watch.py::test_draft_assessment_menu_tracks_snapshot_draft
- tests/unit/test_observe_extension_fields.py

## Goal / Why
Commit `45b1df091` removed the duplicate prompt-launcher commands (`clutch.ticket.askDiagnose`, `clutch.ticket.askDrafts`, `clutch.ticket.askReview`, `clutch.askDrainLoop`, and `clutch.box.discuss`) from `vscode-clutchwork/package.json`, `vscode-clutchwork/extension.js`, and `clutch/help.py::COMMANDS`, but left their corresponding entries in `clutch/observe.py::MENU` (`clutchAskDiagnose`, `clutchAskDrafts`, `clutchAskReview`) and `clutch/observe.py::extension_fields` (`askDiagnose`, `askReview`, `askDrafts`, `askDrainLoop`, `askBox`).

Because `clutch/observe.py::snapshot` resolves `COMMANDS[MENU[key].command]` for every enabled menu entry on each ticket row, any snapshot containing a non-merged ticket now crashes with `KeyError: 'clutch.ticket.askDiagnose'` (captured in `tickets/observe-prune-removed-ask-menu/evidence/keyerror_evidence.txt`), breaking snapshot generation and failing unit and integration tests across the suite.

Pruning the removed ask menu entries and dead extension command mappings from `clutch/observe.py` restores `observe.snapshot` and keeps `MENU` in sync with `clutch/help.py::COMMANDS`.

## Boundary contract
### Snapshot ticket menu and extension command map
- disposition: replace
- owner: clutch/observe.py
- consumers: clutch/observe.py::snapshot, vscode-clutchwork/extension.js, clutch/ui/app.js
- observable change: removes `clutchAskDiagnose`, `clutchAskDrafts`, and `clutchAskReview` from `observe.MENU` (and therefore from each ticket row's `menu` dict and `next` command-help list) and removes `askDiagnose`, `askReview`, `askDrafts`, `askDrainLoop`, and `askBox` from `observe.extension_fields(root)["commands"]`; restores `observe.snapshot` so non-merged ticket rows no longer raise `KeyError: 'clutch.ticket.askDiagnose'`
- compatibility: old VS Code extension and help command IDs (`clutch.ticket.askDiagnose`, `clutch.ticket.askDrafts`, `clutch.ticket.askReview`, `clutch.askDrainLoop`, `clutch.box.discuss`) were already removed in commit `45b1df091`; no remaining consumer in `vscode-clutchwork/` or `clutch/ui/` reads these keys, and existing parity tests in `tests/integration/test_menu_verb_parity.py`, `tests/integration/test_watch.py`, and `tests/unit/test_observe_extension_fields.py` are updated in this ticket
- acceptance: `observe.snapshot` succeeds without `KeyError` on non-merged ticket rows, every `entry.command` in `observe.MENU.values()` exists in `clutch.help.COMMANDS`, and `observe.extension_fields(root)["commands"]` contains only live extension command mappings
- tests: `tests/unit/test_observe_menu_commands_parity.py`, `tests/unit/test_observe_extension_fields.py`, `tests/unit/test_menu_admission.py`, `tests/unit/test_verdict_menu_parity.py`, `tests/integration/test_menu_verb_parity.py`, `tests/integration/test_watch.py`
- post-merge source of truth: clutch/observe.py

## Scope in / Scope out
In:
- `clutch/observe.py`:
  - Remove `clutchAskDiagnose`, `clutchAskDrafts`, and `clutchAskReview` from `MENU`, and update the comment immediately above `MENU` so it no longer describes removed ask rules as extension-only.
  - Remove the unused `row_draft` key from `ticket_menu_inputs` and the `values["row_draft"] = r["draft"]` assignment in `snapshot` (used only by `clutchAskDrafts`).
  - Remove `askDiagnose`, `askReview`, `askDrafts`, `askDrainLoop`, and `askBox` from `extension_fields(root)["commands"]`.
- `tests/integration/test_menu_verb_parity.py`: update the `extension_only` assertion on `observe.MENU` to `{"clutchCopyStem", "clutchCopySession"}`.
- `tests/integration/test_watch.py`: remove `test_draft_assessment_menu_tracks_snapshot_draft`, which only asserted the removed `clutchAskDrafts` menu entry.
- `tests/unit/test_observe_extension_fields.py`: remove `askDiagnose`, `askReview`, `askDrafts`, `askDrainLoop`, and `askBox` from the expected `commands` dictionary in `test_extension_fields`.
- `tests/unit/test_observe_menu_commands_parity.py`: new unit test asserting that every `entry.command` in `clutch.observe.MENU.values()` is present in `clutch.help.COMMANDS` and that `clutchAskDiagnose`, `clutchAskDrafts`, and `clutchAskReview` are absent from `clutch.observe.MENU`.
- `tests/regress_observe_prune_removed_ask_menu.py`: carried regression reproducer script implementing the `regression_result` JSON protocol.

Out:
- Do not modify `clutch/help.py`, `vscode-clutchwork/`, `clutch/ui/`, or JS mock fixtures in `tests/mcp_app_dashboard*.js`.
- Do not change admission rules or behavior for any remaining `MENU` entry or `extension_fields` entry.

## Scope fence
- clutch/observe.py
- tests/integration/test_menu_verb_parity.py
- tests/integration/test_watch.py
- tests/unit/test_observe_extension_fields.py
- tests/unit/test_observe_menu_commands_parity.py
- tests/regress_observe_prune_removed_ask_menu.py

## Acceptance criteria
1. Every `entry.command` in `clutch.observe.MENU.values()` is a key in `clutch.help.COMMANDS`, and `clutchAskDiagnose`, `clutchAskDrafts`, and `clutchAskReview` are not keys in `clutch.observe.MENU` (not stale entries referencing removed commands); verified by `./dev.py test tests/unit/test_observe_menu_commands_parity.py`.
2. `clutch.observe.snapshot` succeeds without raising `KeyError: 'clutch.ticket.askDiagnose'` on non-merged ticket rows (draft, queued, parked, awaiting, retry, interrupted, running); verified by `./dev.py test tests/unit/test_menu_admission.py tests/unit/test_verdict_menu_parity.py`.
3. `clutch.observe.extension_fields(tmp_path)["commands"]` omits `askDiagnose`, `askReview`, `askDrafts`, `askDrainLoop`, and `askBox` (rather than keeping dead prompt-launcher mappings) and all remaining command argvs parse with `clutch.__main__._parser()`; verified by `./dev.py test tests/unit/test_observe_extension_fields.py`.
4. Menu-to-verb parity and snapshot help/command checks pass with `extension_only` equal to `{"clutchCopyStem", "clutchCopySession"}` (not including the removed ask keys); verified by `./dev.py test tests/integration/test_menu_verb_parity.py tests/integration/test_watch.py`.
5. `uv run python tests/regress_observe_prune_removed_ask_menu.py` prints `{"regression_result": "pass"}` and exits 0 on the branch head, and prints `{"regression_result": "defect"}` and exits non-zero when run against the merge base with `tests/regress_observe_prune_removed_ask_menu.py` carried over.

## Verification
```
./dev.py test tests/unit/test_observe_menu_commands_parity.py tests/unit/test_observe_extension_fields.py tests/unit/test_menu_admission.py tests/unit/test_verdict_menu_parity.py
./dev.py test tests/integration/test_menu_verb_parity.py tests/integration/test_watch.py
```

## Definition of rejected
- Any `MENU` entry in `clutch/observe.py` still references a command absent from `clutch/help.py::COMMANDS`.
- `clutch/help.py` or `vscode-clutchwork/` is edited to re-add removed ask commands instead of pruning `clutch/observe.py`.
- Any test in `tests/unit/test_observe_menu_commands_parity.py`, `tests/unit/test_observe_extension_fields.py`, `tests/unit/test_menu_admission.py`, `tests/unit/test_verdict_menu_parity.py`, `tests/integration/test_menu_verb_parity.py`, or `tests/integration/test_watch.py` fails.
- The regression reproducer fails to report `defect` on merge base or `pass` on branch head.

## Time budget
- expected: 10m
- stuck: 20m

## Regression
```
uv run python tests/regress_observe_prune_removed_ask_menu.py
```
- carries: tests/regress_observe_prune_removed_ask_menu.py
