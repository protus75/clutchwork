---
state: confirmed
source: human
priority: P0
kind: chore
---

## Depends on
- automate-queue-rules-and-prompts

## Context
- clutch/specs/__init__.py
- clutch/docs/host-running.md
- tests/unit/test_roadmap_status.py
- tests/unit/test_release_ship_verb.py
- tests/unit/test_main_help.py
- tests/unit/test_step_names_cover_surfaces.py
- tests/unit/test_help.py
- tests/integration/test_roadmap_status.py
- tests/integration/test_roadmap_ship.py
- tests/integration/test_roadmap_table.py
- tests/integration/test_specs_delimiter_note.py
- tests/integration/test_help.py

## On-demand
- clutch/roadmap.py
- clutch/acceptance.py
- clutch/specs/acceptance.md
- clutch/__main__.py
- clutch/docs/host-authoring.md
- docs/how-clutch-works.md
- docs/roadmap.md
- tests/unit/test_roadmap_gate.py
- tests/unit/test_roadmap_start_gates.py
- tests/unit/test_roadmap_accept.py
- tests/unit/test_git_main_write.py
- tests/integration/test_roadmap_gate.py
- tests/integration/test_roadmap_start_gates.py
- tests/integration/test_acceptance_spec.py
- tests/integration/test_closed_sets.py

## Goal / Why
Remove the roadmap phase start-gate, ship-gate, and LLM acceptance-gate machinery (`gates`, `run_start`, `start_holds`, `run_gate`, `clutch roadmap gate`, `clutch roadmap accept`, `clutch/acceptance.py`, `clutch/specs/acceptance.md`, and the `roadmap.run_gate` pre-check in `clutch release ship`) so phase/release gate checks never hold back roadmap row selection, `roadmap status`, `roadmap author`, `release ship`, `drain`, or `serve`.

Today `clutch.roadmap.start_holds` executes fenced `start` blocks in `docs/roadmap.md` on every `roadmap status` and `roadmap author` call—blocking ready rows across releases whenever a phase start gate fails—while `clutch roadmap gate`, `clutch roadmap accept`, and `clutch release ship` gate releases on fenced `gate` blocks and an LLM acceptance pass that appends extra P1 rows to `docs/roadmap.md`. Removing these unrequested phase gate checks eliminates those automation blocks while keeping tolerant read-only recognition of historical `"roadmap_gate"` journal events and `"acceptance"` engine-log steps.

## Boundary contract
### Roadmap selection, status, and CLI subcommands (`clutch/roadmap.py`, `clutch/__main__.py`)
- disposition: replace
- owner: clutch/roadmap.py
- consumers: `clutch/__main__.py` (`clutch roadmap status`, `clutch roadmap author`, `clutch roadmap merged`, `clutch release ship`), `clutch/mcp.py` (`clutch_roadmap_status`), `tests/unit/test_git_main_write.py` (`test_waiting_callers` monkeypatches `roadmap.run_gate`)
- observable change: Remove `gates`, `run_start`, `start_holds`, and `run_gate` from `clutch/roadmap.py` (`roadmap.current_release` is retained unchanged because it reads `[project].version` from `pyproject.toml`, never `gates`, and continues to order releases in `roadmap.author_ahead` and `roadmap.status`); remove the `held` parameter and start-gate wait branch from `roadmap.choose`; remove `start_holds` calls from `roadmap.author_ahead` and `roadmap.status`; format per-release `roadmap.status` lines as `release <release>: <merged> merged, <authored> authored, <ready> ready, <blocked> blocked` with no `; gate ...` suffix; remove the `clutch roadmap gate` and `clutch roadmap accept` CLI subcommands from `clutch/__main__.py`; and update `clutch release ship` in `clutch/__main__.py` to bump minor version, journal `release`, tag, optionally publish, and run configured packages without calling `roadmap.current_release` or `roadmap.run_gate`.
- compatibility: `clutch roadmap status`, `clutch roadmap author`, and `clutch roadmap merged` remain supported with unchanged row parsing and dependency/evidence checks; fenced blocks in existing markdown files are ignored by `roadmap.parse`. Historical `"roadmap_gate"` signals in `clutch.journal.SIGNAL_NAMES` and `clutch.events` and historical `"acceptance"` step labels in `clutch.observe.STEP_NAMES` and `clutch.help` remain readable.
- acceptance: `clutch roadmap` exposes only `author`, `status`, and `merged`; `roadmap.choose`, `roadmap.author_ahead`, and `roadmap.status` never execute `start` or `gate` blocks or hold rows on phase start gates; and `clutch release ship` ships directly without invoking a roadmap gate.
- tests: `tests/unit/test_roadmap_no_phase_gates.py`, `tests/unit/test_roadmap_status.py`, `tests/unit/test_release_ship_verb.py`, `tests/unit/test_main_help.py`, `tests/unit/test_git_main_write.py`, `tests/integration/test_roadmap_status.py`, `tests/integration/test_roadmap_ship.py`
- post-merge source of truth: `clutch/roadmap.py`, `clutch/__main__.py`, `clutch/docs/host-running.md`, `docs/how-clutch-works.md`

### Engine LLM surface set (`clutch/specs/__init__.py::ENGINE_LLM_SURFACES`)
- disposition: replace
- owner: clutch/specs/__init__.py
- consumers: `clutch/acceptance.py` (deleted), `tests/integration/test_closed_sets.py`, `tests/unit/test_step_names_cover_surfaces.py`
- observable change: Delete `clutch/acceptance.py` and `clutch/specs/acceptance.md`, and remove `"acceptance"` from `clutch/specs/__init__.py::ENGINE_LLM_SURFACES`.
- compatibility: `clutch.observe.STEP_NAMES` and `clutch.help.TOPICS` keep `"acceptance"` so historical `engine.log` step entries continue to render (`ENGINE_LLM_SURFACES <= STEP_NAMES.keys()` still holds).
- acceptance: Neither `clutch/acceptance.py` nor `clutch/specs/acceptance.md` exists, `"acceptance"` is absent from `ENGINE_LLM_SURFACES`, and closed-set and spec-delimiter tests pass.
- tests: `tests/unit/test_roadmap_no_phase_gates.py`, `tests/unit/test_step_names_cover_surfaces.py`, `tests/integration/test_closed_sets.py`, `tests/integration/test_specs_delimiter_note.py`
- post-merge source of truth: `clutch/specs/__init__.py`

## Scope in / Scope out
In:
- In `clutch/roadmap.py`:
  - Delete `gates`, `run_start`, `start_holds`, and `run_gate` (and unused imports `shlex`, `child_env`, `ExecutableNotFound`). Keep `roadmap.current_release` unchanged (`pyproject.toml` version reader still used by `roadmap.author_ahead` and `roadmap.status`).
  - Remove `held: dict[str, str] | None = None` and the `elif held and release_name(row.release) in held:` wait branch from `choose`, and remove `held = await start_holds(...)` from `author_ahead` and `status`.
  - Remove `gates_by_release` scanning and the `; gate {gate}` suffix from `status`, printing `release {release}: {merged_count} merged, {authored} authored, {ready} ready, {blocked} blocked`.
- Delete `clutch/acceptance.py` and `clutch/specs/acceptance.md`, and remove `"acceptance"` from `ENGINE_LLM_SURFACES` in `clutch/specs/__init__.py`.
- In `clutch/__main__.py`:
  - Remove the `accept` and `gate` subcommands from the `roadmap` parser (updating the `roadmap` group `description` and `epilog` examples to list `author, status, merged`) and remove the `gate` and `accept` branches from `handle_roadmap`.
  - In `handle_ship` (`clutch release ship`) and the `release` / `release ship` parser help/examples (`summary`, `does`, `reads`, `writes`, `exits`), remove `roadmap.current_release` and `roadmap.run_gate` so `release ship` checks `release.publishable` (when `config.release.publish` is true), bumps minor version, journals `release`, publishes when enabled, and runs configured packages, always returning exit code 0 (or 2 on refusal).
- Remove all fenced `start` and `gate` blocks from `docs/roadmap.md` and update its section 8 prose so it no longer describes fenced `start`/`gate` blocks, `clutch roadmap gate`, or `clutch roadmap accept`.
- Update `clutch/docs/host-running.md` (`roadmap` and `release ship` rows), `clutch/docs/host-authoring.md` (`## Keeping tickets apart` roadmap paragraph, removing `and roadmap accept` and `and its gate commands are valid`), and `docs/how-clutch-works.md` (section 2.1 verb table removing `roadmap gate` and `roadmap accept` and updating `roadmap status` and `release ship`, plus section 7.5) to describe roadmap and release operation without phase gates.
- Delete the removed features' dedicated test modules (`tests/unit/test_roadmap_gate.py`, `tests/unit/test_roadmap_start_gates.py`, `tests/unit/test_roadmap_accept.py`, `tests/integration/test_roadmap_gate.py`, `tests/integration/test_roadmap_start_gates.py`, `tests/integration/test_acceptance_spec.py`).
- Create `tests/unit/test_roadmap_no_phase_gates.py` checking that `clutch.roadmap` defines none of `gates`, `run_start`, `start_holds`, or `run_gate`, that `roadmap.choose` and `roadmap.author_ahead` ready eligible rows even when a roadmap contains legacy fenced `start` and `gate` blocks, that `clutch.__main__._parser()` registers exact `roadmap` subcommands `{"author", "status", "merged"}`, and that `"acceptance"` is not in `clutch.specs.ENGINE_LLM_SURFACES`.
- Rewrite the gate-specific assertions in existing fenced tests:
  - `tests/unit/test_roadmap_status.py`: drop `; gate not run` from `test_status_buckets` expected lines and remove `test_status_gate_results` (replacing or confirming historical `roadmap_gate` journal events are ignored by `roadmap.status`).
  - `tests/unit/test_release_ship_verb.py`: drop the `gate` and `current` parametrization and `roadmap.run_gate` / `roadmap.current_release` patches in `test_ship`, asserting `calls == ["lock"] + (["publishable"] if enabled else []) + ["bump", "journal"] + (["publish"] if enabled else []) + ["packages", "unlock"]` with exit code 0, and update `test_help` to match the gate-free `Reads:` and `Writes:` lines of `clutch release ship --help`.
  - `tests/unit/test_git_main_write.py`: in `test_waiting_callers`, delete the async `gate` stub and the `monkeypatch.setattr(roadmap, "run_gate", gate)` line; keep the `roadmap.current_release` patch and every lock and `events` assertion unchanged.
  - `tests/integration/test_roadmap_status.py`: drop `; gate not run`, the `cli.main(["roadmap", "gate", "1.0.0"], ...)` call, and `; gate passed ...` from `test_roadmap_status_end_to_end`.
  - `tests/integration/test_roadmap_ship.py`: rename and update `test_ship_releases_then_waits_for_the_next_gate` so `### 1.1.0` carries a failing fenced `gate` block (`raise SystemExit(1)`), a single `clutch release ship` call ignores it, bumps `1.0.0` to `1.1.0`, tags `v1.1.0`, prints `f"release: tagged v1.1.0 at {head}"` (with no `gate 1.1.0:` line), and journals only `[{"signal": "release", "version": "1.1.0", "tag": "v1.1.0", "commit": head}]` (dropping the second `release ship` call so the existing `1.0.0 -> 1.1.0` `uv` fake remains valid), while the dirty tracked-tree repository still refuses with exit code 2, no tag, and an empty journal `[]`.
  - `tests/integration/test_closed_sets.py`: remove `"acceptance"` from `test_specs_closed_sets_and_constants` (`specs.ENGINE_LLM_SURFACES`).
  - `tests/integration/test_specs_delimiter_note.py`: remove `("acceptance", "1.0")` from the parametrized spec list.

Out:
- Removing `"roadmap_gate"` from `clutch/journal.py::SIGNAL_NAMES` or `clutch/events.py`, or removing `"acceptance"` from `clutch/observe.py::STEP_NAMES`, `clutch/help.py`, `clutch/ui/`, or `vscode-clutchwork/`, which remain tolerant readers for historical journal and `engine.log` entries.
- Changing `clutch roadmap merged`, `clutch release bump`, or `clutch release publish` behavior.
- Failures in `tests/integration/test_repo_requisition_sonnet.py` or `tests/integration/test_git_fake_adoption.py` that also fail on the base commit; those are filed separately.

## Scope fence
- clutch/roadmap.py
- clutch/acceptance.py
- clutch/specs/__init__.py
- clutch/specs/acceptance.md
- clutch/__main__.py
- clutch/docs/host-running.md
- clutch/docs/host-authoring.md
- docs/how-clutch-works.md
- docs/roadmap.md
- tests/unit/test_roadmap_no_phase_gates.py
- tests/unit/test_roadmap_gate.py
- tests/unit/test_roadmap_start_gates.py
- tests/unit/test_roadmap_accept.py
- tests/unit/test_roadmap_status.py
- tests/unit/test_release_ship_verb.py
- tests/unit/test_git_main_write.py
- tests/integration/test_roadmap_gate.py
- tests/integration/test_roadmap_start_gates.py
- tests/integration/test_acceptance_spec.py
- tests/integration/test_roadmap_status.py
- tests/integration/test_roadmap_ship.py
- tests/integration/test_closed_sets.py
- tests/integration/test_specs_delimiter_note.py

## Acceptance criteria
1. `clutch.roadmap` defines none of `gates`, `run_start`, `start_holds`, or `run_gate`; `roadmap.choose` and `roadmap.author_ahead` ready eligible rows even when a roadmap markdown file contains legacy fenced `start` and `gate` blocks; and `roadmap.status` prints `release <release>: <merged> merged, <authored> authored, <ready> ready, <blocked> blocked` without a `; gate` suffix (ignoring historical `roadmap_gate` journal events), checked by `./dev.py test tests/unit/test_roadmap_no_phase_gates.py tests/unit/test_roadmap_status.py tests/integration/test_roadmap_status.py`.
2. `clutch roadmap` CLI subcommands are exactly `{"author", "status", "merged"}` (neither `clutch roadmap gate` nor `clutch roadmap accept` is registered, and every CLI command's help and examples parse cleanly), checked by `./dev.py test tests/unit/test_roadmap_no_phase_gates.py tests/unit/test_main_help.py`.
3. `clutch release ship` bumps the minor version, commits and tags `v<version>`, journals only the `release` signal (no `roadmap_gate` signal), runs `release.publish` when `release.publish: true`, and runs configured `release.packages` without requiring `docs/roadmap.md` or calling `roadmap.run_gate`, while still refusing dirty tracked files with exit code 2, and the main-write lock test `test_waiting_callers` no longer stubs `roadmap.run_gate` while keeping its lock assertions, checked by `./dev.py test tests/unit/test_release_ship_verb.py tests/unit/test_git_main_write.py tests/integration/test_roadmap_ship.py`.
4. `clutch/acceptance.py` and `clutch/specs/acceptance.md` are deleted, `"acceptance"` is absent from `clutch.specs.ENGINE_LLM_SURFACES`, and `STEP_NAMES` / `SIGNAL_NAMES` continue to satisfy closed-set and step-name coverage invariants, checked by `./dev.py test tests/unit/test_roadmap_no_phase_gates.py tests/unit/test_step_names_cover_surfaces.py tests/integration/test_closed_sets.py tests/integration/test_specs_delimiter_note.py`.
5. `docs/roadmap.md` parses cleanly with `clutch.roadmap.parse` after removing fenced `start` and `gate` blocks, and extension/doc help checks pass against the updated `clutch/docs/host-running.md` and `docs/how-clutch-works.md`, checked by `./dev.py test tests/integration/test_roadmap_table.py tests/unit/test_help.py tests/integration/test_help.py`.

## Verification
```
./dev.py test tests/unit/test_roadmap_no_phase_gates.py tests/unit/test_roadmap_status.py tests/unit/test_release_ship_verb.py tests/unit/test_main_help.py tests/unit/test_step_names_cover_surfaces.py tests/unit/test_help.py tests/unit/test_git_main_write.py
./dev.py test tests/integration/test_roadmap_status.py tests/integration/test_roadmap_ship.py tests/integration/test_roadmap_table.py tests/integration/test_closed_sets.py tests/integration/test_specs_delimiter_note.py tests/integration/test_help.py
```

## Definition of rejected
- Any `start` or `gate` block check remains in `clutch/roadmap.py` or `clutch/__main__.py` (`handle_ship` or `handle_roadmap`).
- `"roadmap_gate"` is removed from `clutch/journal.py::SIGNAL_NAMES` or `"acceptance"` is removed from `clutch/observe.py::STEP_NAMES`, breaking tolerant reading of historical journal or `engine.log` records.
- Any lock or `events` assertion in `tests/unit/test_git_main_write.py::test_waiting_callers` is weakened or removed.
- Standing tests are added that pin current prose or row text of `docs/roadmap.md` beyond `roadmap.parse`, or any unit test under `tests/unit/` reads repo files or spawns a subprocess.

## Time budget
- expected: 15m
- stuck: 30m