---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/provider-roles-plan.md#2. Downstream triage label
- clutch/training.py
- clutch/statedb.py::VALID_TICKET_STATES
- clutch/statedb.py::StateDB.register_project
- clutch/statedb.py::StateDB.upsert_ticket
- clutch/statedb.py::StateDB.apply_verdict
- clutch/box.py::Resolution
- clutch/docs/host-training.md#Export
- tests/unit/test_training_triage_records.py
- tests/unit/test_training_index_join.py

## On-demand
- clutch/__main__.py
- clutch/docs/host-running.md
- docs/how-clutch-works.md

## Goal / Why
Deliver release `0.9.0` roadmap row 249 (`training-triage-downstream-label`, `docs/provider-roles-plan.md` §2): when `clutch training export` exports `triage` records, follow each resolved `author` verdict's `ticket` resolution link (`message.resolution.link`) to that ticket's state in `state.duckdb` (scoped to the exported repository's registered project) so authored-then-rejected tickets label `negative`, merged tickets label `merged`, and still-running or non-terminal tickets label `neutral`.

Today a triage `author` verdict whose Suggestion Box message resolved as `ticket` is always labelled `merged`, even when the authored ticket was later rejected. Those authored-then-rejected cases are the highest-signal false positives that fooled triage; labelling them `negative` is required before `training-eval-triage-lens` (roadmap row 250) scores triage routes.

## Boundary contract
### Training export triage labeling and state.duckdb ticket-state reader
- disposition: extend
- owner: clutch/training.py
- consumers: `clutch/__main__.py` (`clutch training export`), `training-eval-triage-lens`
- observable change: add `ticket_states(database, size, repo, connect=duckdb.connect) -> dict[str, str]` that checks `size(database)` and opens `state.duckdb` read-only (`read_only=True`) to query `tickets` joined with `projects` on `projects.root_path = str(Path(repo).resolve())`, returning `{stem: state}` or `{}` on missing/unreadable/locked/schema-incomplete DB or unregistered `repo`. Extend `render(..., *, ticket_states=None)` so that when a triage call has `verdict == "author"` and the matching Box message is `status == "resolved"` with `resolution.kind == "ticket"`, `render` resolves `stem = message.resolution.link` against `ticket_states`: `"merged"` labels `"merged"`, `"rejected"` labels `"negative"`, any other `state.duckdb` state (`"draft"`, `"confirmed"`, `"snag"`, `"rma"`, `"escalated"`, `"premise_failed"`, `"incomplete"`, `"already_satisfied"`) labels `"neutral"`, and when `stem` is absent from `ticket_states` it falls back to `"merged"` if `stem` is in first-parent git `merged` tickets else `"neutral"`. Non-`author` verdicts (`"declined"`, `"tombstone"`), overridden `author` verdicts (`resolution.kind != "ticket"`), and pending or missing Box messages retain their existing labels.
- compatibility: `ticket_states` is keyword-only with default `None` on `render(...)`, preserving all existing call sites; `tests/unit/test_training_triage_records.py` updates its `resolution.kind == "ticket"` fixture to supply `link` and `ticket_states` for the new downstream-label contract.
- acceptance: unit tests verify project-scoped read-only `ticket_states` lookups and error fallbacks, plus every triage verdict/resolution/downstream-state combination (including authored-then-rejected -> `negative`, merged -> `merged`, non-terminal -> `neutral`, and git-merged fallback when absent from `state.duckdb`).
- tests: `tests/unit/test_training_triage_downstream_label.py`, `tests/unit/test_training_triage_records.py`
- post-merge source of truth: clutch/training.py

### CLI training export state.duckdb wiring and documentation
- disposition: extend
- owner: clutch/__main__.py
- consumers: operators and automation invoking `clutch training export`
- observable change: `handle_training` loads `ticket_states = training.ticket_states(default_db_path(env), checkout.fs.size, repo)` when `"triage" in args.kinds` (passing `{}` without opening `state.duckdb` when `"triage"` is not requested) and passes `ticket_states=ticket_states` to `training.render(...)`. CLI `training export` help (`reads=`) and the three command docs (`clutch/docs/host-training.md`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`) document downstream ticket-state triage labeling from `state.duckdb`.
- compatibility: no CLI flags or exit codes change; a missing or unreadable `state.duckdb` degrades cleanly to `{}` without refusing export.
- acceptance: unit tests exercise `clutch/__main__.py::main(["training", "export", ...])` with a `tmp_path` `XDG_DATA_HOME` `state.duckdb` (present and absent, with and without `triage` in `--kinds`), and `tests/unit/test_main_help.py` passes.
- tests: `tests/unit/test_training_triage_downstream_label.py`, `tests/unit/test_main_help.py`
- post-merge source of truth: clutch/__main__.py

## Scope in / Scope out
Scope in:
- `clutch/training.py`:
  - Import `Path` from `pathlib` alongside `PurePosixPath`.
  - Add `ticket_states(database, size, repo, connect=duckdb.connect)` that calls `size(database)` and `connect(str(database), read_only=True)` (returning `{}` on `OSError` or `duckdb.Error`), queries `SELECT t.stem, t.state FROM tickets t JOIN projects p ON t.project_id = p.id WHERE p.root_path = ? AND t.stem IS NOT NULL AND t.state IS NOT NULL` with `[str(Path(repo).resolve())]`, returns `{stem: state for stem, state in rows}` (returning `{}` on `duckdb.Error`), and always closes `conn` in `finally`.
  - Add keyword-only `ticket_states=None` to `render(...)`.
  - In `render(...)`'s `"triage"` block: when `message is not None and message.status == "resolved"`, keep `expected = "ticket" if verdict == "author" else verdict`; when `message.resolution.kind != expected`, label `"negative"`; when `verdict != "author"`, label `"merged"`; when `verdict == "author"` and `message.resolution.kind == "ticket"`, look up `stem = message.resolution.link` in `states = ticket_states or {}`: label `"merged"` if `state == "merged"` or (`state is None and stem in merged`), `"negative"` if `state == "rejected"`, and `"neutral"` otherwise.
- `clutch/__main__.py`:
  - In `handle_training`, load `ticket_states = training.ticket_states(default_db_path(env), checkout.fs.size, repo) if "triage" in args.kinds else {}` and forward `ticket_states=ticket_states` to `training.render(...)`.
  - Update the `training export` `_command` `reads=` string to mention `state.duckdb` ticket states for triage.
- `clutch/docs/host-training.md` (`## Export`), `clutch/docs/host-running.md` (`training export` verb row), and `docs/how-clutch-works.md` (§2 `training export` verb row):
  - Update the triage-label sentence in each to state that triage labels reflect operator overrides and, for `author` verdicts resolved as `ticket`, follow the resolution link to the ticket's terminal state in `state.duckdb` (`merged` stays `merged`, `rejected` becomes `negative`, non-terminal or unknown stays `neutral`).
- `tests/unit/test_training_triage_records.py`:
  - Update only `test_labels_and_records` so `seq=2`'s `resolution` includes `link="fix-a"` and passes `ticket_states={"fix-a": "merged"}` (matching the new downstream-label contract).
- `tests/unit/test_training_triage_downstream_label.py` (new unit test module; disk I/O strictly under `tmp_path`, no subprocesses or network):
  - Test `ticket_states(...)` against a `StateDB`-initialized `state.duckdb` in `tmp_path`, including multi-project isolation when two projects share a ticket stem, unregistered `repo`, missing DB, directory path, incomplete schema, and `connect` raising `duckdb.IOException`.
  - Test `render(..., kinds=("triage",), ...)` across all downstream ticket states (`merged`, `rejected`, `draft`, `confirmed`, `snag`, `rma`, `escalated`, `premise_failed`, `incomplete`, `already_satisfied`), git-merged fallback when absent from `ticket_states`, absent from both `ticket_states` and git `merged`, non-`author` verdicts (`declined`/`tombstone` matching and overridden), and overridden `author` verdicts (`declined`/`tombstone`).
  - Test `clutch/__main__.py::main(["training", "export", ...])` with `XDG_DATA_HOME` in `tmp_path`: verifies `state.duckdb` ticket states are loaded and forwarded when `triage` is in `--kinds` (labelling an authored-then-rejected ticket `negative`), verifies `state.duckdb` is not opened (`ticket_states == {}`) when `triage` is omitted from `--kinds`, and verifies clean `{}` fallback when `state.duckdb` is absent.

Scope out:
- Adding the `triage` lens to `clutch training eval` (roadmap row 250, `training-eval-triage-lens`, which depends on this ticket).
- Changes to `clutch/statedb.py`, `clutch/box.py`, `clutch/triage.py`, or `clutch/evidence/store.py`.
- Changing triage holdout grouping or adding new CLI flags to `clutch training export`.
- Editing any of the 7 hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/training.py
- clutch/__main__.py
- clutch/docs/host-training.md
- clutch/docs/host-running.md
- docs/how-clutch-works.md
- tests/unit/test_training_triage_records.py
- tests/unit/test_training_triage_downstream_label.py

## Acceptance criteria
1. `training.ticket_states(db_path, size, repo)` opens `state.duckdb` with `read_only=True` and returns `{stem: state}` scoped strictly to the project whose `root_path == str(Path(repo).resolve())`: when two registered projects share a stem with different states (`merged` vs `rejected`), `ticket_states` returns only `repo`'s state (not the other project's), and returns `{}` without raising or creating a file when `repo` is unregistered, `db_path` is missing or a directory, the schema lacks `tickets`/`projects`, or `connect` raises `duckdb.IOException`, checked by `./dev.py test tests/unit/test_training_triage_downstream_label.py`.
2. `training.render(..., kinds=("triage",), box_messages=..., ticket_states=...)` follows `message.resolution.link` whenever `verdict == "author"` and `message.resolution.kind == "ticket"`: `state == "merged"` labels `"merged"`, `state == "rejected"` labels `"negative"` (never `"merged"`), and every non-terminal/other state (`"draft"`, `"confirmed"`, `"snag"`, `"rma"`, `"escalated"`, `"premise_failed"`, `"incomplete"`, `"already_satisfied"`) labels `"neutral"` (never `"merged"` or `"negative"`), checked by `./dev.py test tests/unit/test_training_triage_downstream_label.py`.
3. When `verdict == "author"` and `message.resolution.kind == "ticket"` and `message.resolution.link` is absent from `ticket_states`, `training.render` labels `"merged"` if the stem is in first-parent git `merged` tickets and `"neutral"` otherwise (never `"merged"` for an unmerged unknown stem); non-`author` verdicts (`"declined"`, `"tombstone"`), overridden `author` verdicts (`resolution.kind != "ticket"`), and pending or missing Box messages keep their existing `"merged"`/`"negative"`/`"neutral"` labels regardless of `ticket_states`, checked by `./dev.py test tests/unit/test_training_triage_downstream_label.py tests/unit/test_training_triage_records.py`.
4. `clutch training export --kinds triage` reads `default_db_path(env)` through `training.ticket_states` and forwards `ticket_states` to `training.render` (producing `"negative"` for an authored-then-rejected ticket and degrading cleanly to `{}` when `state.duckdb` is absent), while `clutch training export --kinds implement` passes `ticket_states={}` without opening `state.duckdb`, checked by `./dev.py test tests/unit/test_training_triage_downstream_label.py tests/unit/test_training_index_join.py tests/unit/test_training_export.py tests/unit/test_training_export_require_records.py`.
5. `clutch/__main__.py` `training export` help (`reads=`), `clutch/docs/host-training.md`, `clutch/docs/host-running.md`, and `docs/how-clutch-works.md` document downstream `state.duckdb` ticket-state triage labeling, and all training, help, and engine-text tests pass with `clutch/training.py` meeting its coverage floor, checked by `./dev.py test tests/unit/test_training_triage_downstream_label.py tests/unit/test_training_triage_records.py tests/unit/test_main_help.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_training_triage_downstream_label.py tests/unit/test_training_triage_records.py tests/unit/test_training_index_join.py tests/unit/test_training_export.py tests/unit/test_training_export_require_records.py tests/unit/test_main_help.py tests/unit/test_help.py tests/integration/test_help.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Any authored-then-rejected triage record still labelled `"merged"`, any cross-project ticket-state leakage across registered projects in `state.duckdb`, opening `state.duckdb` read-write or creating it during `training export`, adding tests to any hot test file, unit tests reading or writing outside `tmp_path`, or modifying any file outside `## Scope fence`.

## Time budget
- expected: 10m
- stuck: 20m
