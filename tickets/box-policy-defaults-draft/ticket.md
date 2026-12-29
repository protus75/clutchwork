---
state: confirmed
source: human
priority: P0
kind: chore
---

## Depends on
- remove-roadmap-phase-gates

## Context
- clutch/config.py::BOX_POLICY_DEFAULTS
- clutch/policy.py::start_state
- clutch/box.py::Box.confirmed_tombstones
- clutch/status.py::project
- clutch/__main__.py::_status
- clutch/docs/host-contract.md#Complete field inventory
- tests/integration/test_policy.py
- tests/integration/test_closed_sets.py::test_config_closed_sets_and_constants
- tests/integration/test_config.py::test_valid_config_loads_from_cwd_with_shipped_defaults
- tests/integration/test_config.py::test_explicit_values_override_defaults_and_partial_blocks_keep_the_rest
- tests/integration/test_host_contract.py::test_host_contract_schema_coverage
- tests/integration/test_daemon_config.py::test_snapshot_preserves_all_validated_config_values
- tests/integration/test_author.py::test_author_uses_baseline_resolution
- tests/integration/test_author.py::test_reopened_retro_ticket_starts_draft
- tests/integration/test_box.py::test_tombstone_visibility_uses_message_class
- tests/integration/test_status.py::test_status_surfaces_confirmed_class_tombstones
- tests/integration/test_retro.py::test_retro_itemizes_confirmed_class_tombstones

## Goal / Why
Change the shipped default starting state in `clutch/config.py::BOX_POLICY_DEFAULTS` for every non-roadmap Suggestion Box row (`failure_report`, `retro_finding`, `bug_report_self_diagnosed`, and `bug_report_player_repro`, joining `override_report`, `suggestion`, and `bug_report_player_no_repro`) from `"confirmed"` to `"draft"`, keeping only `"roadmap_row": "confirmed"`.

Most AI-filed Suggestion Box items (`failure_report`, `retro_finding`, and `bug_report_*`) are noisy or speculative rather than actionable defects. Defaulting every non-roadmap Suggestion Box row to `"draft"` ensures that all Suggestion Box tickets produced by `clutch box triage` start in `state: draft` and go through skeptical `clutch prompt drafts` draft review before ever being confirmed into the run queue, while `roadmap_row` remains `"confirmed"` and any host can still explicitly opt a row into `"confirmed"` via `box_policy` in `config.yaml`.

## Boundary contract
### Shipped Suggestion Box starting-state defaults (`clutch/config.py::BOX_POLICY_DEFAULTS`)
- disposition: replace
- owner: clutch/config.py
- consumers: `Config.box_policy`, `clutch/policy.py::start_state`, `clutch/box.py::Box.confirmed_tombstones`, `clutch/retro.py::Retro.tombstones`, `clutch/status.py::project`, and `clutch/docs/host-contract.md`
- observable change: In `clutch/config.py::BOX_POLICY_DEFAULTS`, `"failure_report"`, `"retro_finding"`, `"bug_report_self_diagnosed"`, and `"bug_report_player_repro"` change from `"confirmed"` to `"draft"`, so `BOX_POLICY_DEFAULTS` maps all seven non-`roadmap_row` `BoxRow` keys to `"draft"` and `"roadmap_row"` to `"confirmed"`. The `config-fields` inventory block in `clutch/docs/host-contract.md` updates its `box_policy:` default map to match.
- compatibility: `Config.box_policy` schema and `BoxRow` / `StartState` vocabularies are unchanged; hosts setting explicit `box_policy: {<row>: confirmed}` in `config.yaml` retain `"confirmed"` (gated by `policy.start_state`'s existing `go`, `reopen`, `engine_plane_safety_inventory`, and `gate_bypass` checks) and confirmed-class tombstone visibility for those explicitly configured rows. Hosts omitting `box_policy` now get `"draft"` for all non-`roadmap_row` Box tickets and `[]` from `box.confirmed_tombstones()` on non-roadmap messages.
- acceptance: `BOX_POLICY_DEFAULTS` maps `"roadmap_row"` to `"confirmed"` and all other seven keys to `"draft"`; `load_config` applies the new defaults and honors explicit `"confirmed"` overrides; `host-contract.md` matches `Config` defaults; and unit and integration suites pass.
- tests: `tests/unit/test_box_policy_defaults_draft.py`, `tests/integration/test_policy.py`, `tests/integration/test_closed_sets.py`, `tests/integration/test_config.py`, `tests/integration/test_host_contract.py`, `tests/integration/test_author.py`, `tests/integration/test_box.py`, `tests/integration/test_status.py`, `tests/integration/test_retro.py`, `tests/integration/test_daemon_config.py`
- post-merge source of truth: `clutch/config.py`, `clutch/docs/host-contract.md`

## Scope in / Scope out
In:
- In `clutch/config.py::BOX_POLICY_DEFAULTS`, change `"failure_report"`, `"retro_finding"`, `"bug_report_self_diagnosed"`, and `"bug_report_player_repro"` from `"confirmed"` to `"draft"` (keeping `"override_report": "draft"`, `"suggestion": "draft"`, `"bug_report_player_no_repro": "draft"`, and `"roadmap_row": "confirmed"`).
- In `clutch/docs/host-contract.md` (inside the `config-fields` YAML block), update the `box_policy:` default line so `failure_report`, `retro_finding`, `bug_report_self_diagnosed`, and `bug_report_player_repro` are `draft` and only `roadmap_row` is `confirmed`.
- Create `tests/unit/test_box_policy_defaults_draft.py` (using only `tmp_path` and in-memory objects) testing that:
  - `BOX_POLICY_DEFAULTS` equals `{row: ("confirmed" if row == "roadmap_row" else "draft") for row in BOX_POLICY_DEFAULTS}`;
  - `load_config` on a minimal config file in `tmp_path` produces `cfg.box_policy == BOX_POLICY_DEFAULTS`, and `box_policy: {failure_report: confirmed}` overrides only `failure_report` to `"confirmed"` while keeping all other non-roadmap rows `"draft"`;
  - `policy.start_state` returns `"draft"` for every non-`roadmap_row` under default `box_policy` even when `go=True`, and returns `"confirmed"` when `box_policy[row] == "confirmed"` with `go=True`, non-empty safety inventory, non-overlapping fence, `reopen=False`, and `gate_bypass=()`.
- Update existing integration tests that pin the old `BOX_POLICY_DEFAULTS` values (`remove-roadmap-phase-gates` in `## Depends on` touches only `test_specs_closed_sets_and_constants` in `tests/integration/test_closed_sets.py`, whereas this ticket updates `test_config_closed_sets_and_constants`):
  - `tests/integration/test_closed_sets.py` (`test_config_closed_sets_and_constants`): update the expected `dict(config.BOX_POLICY_DEFAULTS)` mapping so `bug_report_player_repro`, `bug_report_self_diagnosed`, `failure_report`, and `retro_finding` expect `"draft"`, with only `"roadmap_row": "confirmed"`.
  - `tests/integration/test_config.py`: update `cfg.box_policy` in `test_valid_config_loads_from_cwd_with_shipped_defaults` to expect `"draft"` on the four changed rows, and in `test_explicit_values_override_defaults_and_partial_blocks_keep_the_rest` change `box_policy: {failure_report: draft}` to `box_policy: {failure_report: confirmed}` and assert `cfg.box_policy["failure_report"] == "confirmed"` and `cfg.box_policy["suggestion"] == "draft"`.
  - `tests/integration/test_host_contract.py` (`test_host_contract_schema_coverage`): change `"box_policy": {"failure_report": "draft"}` to `"box_policy": {"failure_report": "confirmed"}` and assert `cfg.box_policy == {**config.BOX_POLICY_DEFAULTS, "failure_report": "confirmed"}`.
  - `tests/integration/test_daemon_config.py` (`test_snapshot_preserves_all_validated_config_values`): change `box_policy: {failure_report: draft}` in the `extras` fixture string to `box_policy: {failure_report: confirmed}` so `extras` still exercises a non-default override.
  - `tests/integration/test_author.py`:
    - In `test_author_uses_baseline_resolution`, update the default expected state for `failure_report`, `retro_finding`, `bug_report` (`self_diagnosed`, `has_repro: True`), and `bug_report` (`player`, `has_repro: True`) to `"draft"`, and include an explicit `box_policy: {failure_report: confirmed}` parametrized case expecting `"confirmed"` on `GO` and `"draft"` on `ABSENT`/`NO_GO`/`REVOKED` so baseline gating on `"confirmed"` policy rows remains covered.
    - In `test_reopened_retro_ticket_starts_draft`, write `box_policy: {retro_finding: confirmed}` into `root / "config.yaml"` before `load_config` so `cfg.box_policy["retro_finding"] == "confirmed"` still holds and proves `reopen` forces `"draft"`.
  - `tests/integration/test_box.py` (`test_tombstone_visibility_uses_message_class`): assert `box.confirmed_tombstones()` returns `[]` under the new default `BOX_POLICY_DEFAULTS`, and assert `box.confirmed_tombstones({**BOX_POLICY_DEFAULTS, "failure_report": "confirmed", "retro_finding": "confirmed", "bug_report_self_diagnosed": "confirmed", "bug_report_player_repro": "confirmed"})` returns `expected`.
  - `tests/integration/test_status.py` (`test_status_surfaces_confirmed_class_tombstones`): first assert `project(journal.read(), box=box).tombstones == ()` under default `BOX_POLICY_DEFAULTS`; then append `box_policy: {failure_report: confirmed, retro_finding: confirmed}\n` to `root / "config.yaml"` (before capturing `before = {p: p.read_bytes() ...}` and monkeypatching `LocalFileSystem.write`), load `policy = load_config(None, cwd=root).box_policy`, pass `policy=policy` to the first `project(journal.read(), box=box, policy=policy, provenance=provenance)` call (asserting `status.tombstones == tuple((m.id, m.message_class, 0) for m in box.messages()[:2])` and matching `main(["view", "status"], cwd=root, ...)`), and pass `policy=policy` to the post-reopen `project(before, box=Box(box.root, fs), policy=policy)` call (asserting `current.tombstones == ((ids[1], "retro_finding", 0),)`).
  - `tests/integration/test_retro.py` (`test_retro_itemizes_confirmed_class_tombstones`): set `c.config.box_policy["failure_report"] = "confirmed"` after `rig(...)` so confirmed-policy tombstone itemization in `hook.tombstones()` and `tombstone_digest` continues to be exercised.

Out:
- Changing `"roadmap_row": "confirmed"` in `BOX_POLICY_DEFAULTS`.
- Changing `clutch/policy.py::start_state`, `clutch/box.py::Box.confirmed_tombstones`, `clutch/retro.py`, or `clutch/status.py` logic.

## Scope fence
- clutch/config.py
- clutch/docs/host-contract.md
- tests/unit/test_box_policy_defaults_draft.py
- tests/integration/test_closed_sets.py
- tests/integration/test_config.py
- tests/integration/test_host_contract.py
- tests/integration/test_author.py
- tests/integration/test_box.py
- tests/integration/test_status.py
- tests/integration/test_retro.py
- tests/integration/test_daemon_config.py

## Acceptance criteria
1. `clutch.config.BOX_POLICY_DEFAULTS` maps `"roadmap_row"` to `"confirmed"` and every other `BoxRow` (`"failure_report"`, `"retro_finding"`, `"override_report"`, `"suggestion"`, `"bug_report_self_diagnosed"`, `"bug_report_player_repro"`, `"bug_report_player_no_repro"`) to `"draft"`, while explicit `box_policy` overrides in `config.yaml` still set `"confirmed"`, checked by `./dev.py test tests/unit/test_box_policy_defaults_draft.py tests/integration/test_config.py tests/integration/test_closed_sets.py`.
2. `clutch/docs/host-contract.md`'s `config-fields` default inventory matches `Config`'s updated `box_policy` default mapping, checked by `./dev.py test tests/integration/test_host_contract.py`.
3. Under default `box_policy`, Author stamps `"draft"` for all seven non-roadmap Suggestion Box message variants even when the review baseline is `GO` (while an explicit `box_policy` `"confirmed"` override still stamps `"confirmed"` on `GO` and `"draft"` on non-`GO` or `reopen`), checked by `./dev.py test tests/integration/test_policy.py tests/integration/test_author.py`.
4. `Box.confirmed_tombstones()`, `status.project`, `Retro.tombstones`, and `ConfigSnapshot` reflect the `"draft"` defaults when `box_policy` is omitted and surface confirmed-class tombstones when `box_policy` explicitly configures `"confirmed"`, checked by `./dev.py test tests/integration/test_box.py tests/integration/test_status.py tests/integration/test_retro.py tests/integration/test_daemon_config.py`.

## Verification
```
./dev.py test tests/unit/test_box_policy_defaults_draft.py
./dev.py test tests/integration/test_policy.py tests/integration/test_closed_sets.py tests/integration/test_config.py tests/integration/test_host_contract.py tests/integration/test_author.py tests/integration/test_box.py tests/integration/test_status.py tests/integration/test_retro.py tests/integration/test_daemon_config.py
```

## Definition of rejected
- Any non-`roadmap_row` entry in `BOX_POLICY_DEFAULTS` remains `"confirmed"`, or `"roadmap_row"` changes from `"confirmed"`.
- `clutch/docs/host-contract.md` drifts from `Config.model_fields["box_policy"]` defaults.
- Any test in `tests/unit/test_box_policy_defaults_draft.py` reads repository files outside `tmp_path` or spawns a subprocess.

## Time budget
- expected: 12m
- stuck: 24m
