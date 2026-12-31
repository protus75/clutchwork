---
state: confirmed
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/provider-roles-plan.md#3. Decline reason codes
- clutch/box.py::Verdict
- clutch/box.py::DecisionRecord
- clutch/box.py::render_record
- clutch/triage.py::TriageReply
- clutch/triage.py::_record
- clutch/triage.py::dismiss
- clutch/triage.py::_settle_pass
- clutch/requisition.py::RequisitionReply
- clutch/requisition.py::RequisitionVerdict
- clutch/requisition.py::review_ticket
- clutch/pipeline.py::RequisitionResult
- clutch/pipeline.py::author_and_review
- clutch/statedb.py::StateDB
- docs/how-clutch-works.md#9.2 Triage
- tests/stage_replies.py
- tests/loop_helpers.py::reply

## On-demand
- clutch/specs/triage.md
- clutch/specs/requisition_review.md

## Goal / Why
Give every Suggestion Box `declined` or `tombstone` verdict and every requisition-review rejection (`rma`) a machine-readable reason code from one closed vocabulary owned by `clutch/box.py` (`already-covered`, `not-worth-churn`, `too-speculative`, `stale`, `out-of-scope`), persisted in box decision records, requisition verdicts, and `state.duckdb` (`suggestion_box` and `ticket_revisions`), alongside the free-text rationale.

Today triage declines, tombstones, and requisition rejections carry only free-text rationales, so training exports cannot stratify negative labels by cause and scorecards cannot report why Suggestion Box yield is low (`docs/provider-roles-plan.md` §3, roadmap row 247).

## Boundary contract

### Decline reason code vocabulary and box models (`clutch/box.py`)
- disposition: extend
- owner: `clutch/box.py`
- consumers: `clutch/triage.py`, `clutch/requisition.py`, `clutch/pipeline.py`, `clutch/statedb.py`, unit and integration tests
- observable change: Define `DeclineReasonCode = Literal["already-covered", "not-worth-churn", "too-speculative", "stale", "out-of-scope"]` and `DECLINE_REASON_CODES = get_args(DeclineReasonCode)`. Add optional `reason_code: DeclineReasonCode | None = None` to `Verdict` (with validator refusing a non-null `reason_code` when `verdict == "author"`) and to `DecisionRecord`. Update `render_record` to serialize with `record.model_dump(exclude_none=True)` so populated `reason_code` round-trips through YAML frontmatter while omitted `reason_code` produces identical output to before.
- compatibility: Historical `box/*.json` and `tickets/decisions/*.md` files without `reason_code` remain valid because `reason_code` defaults to `None` on `Verdict` and `DecisionRecord`. Existing callers that omit `reason_code` on `Verdict` or `DecisionRecord` (including `clutch/author.py::failure_declined`) continue to work unchanged.
- acceptance: `DECLINE_REASON_CODES` equals the exact five-member tuple; `Verdict` and `DecisionRecord` reject unknown reason codes, `Verdict` rejects `reason_code` on `author`, and `render_record`/`parse_record` round-trip `reason_code` while still parsing legacy records without it.
- tests: Unit tests in `tests/unit/test_box_decline_reason_codes.py`.
- post-merge source of truth: `clutch/box.py`

### Triage reply schema and prompt (`clutch/triage.py`, `clutch/specs/triage.md`)
- disposition: extend
- owner: `clutch/triage.py`, `clutch/specs/triage.md`
- consumers: `clutch/triage.py::_settle_pass`, `clutch/triage.py::_record`, `clutch/triage.py::dismiss`, triage and panel tests
- observable change: Add `reason_code: DeclineReasonCode | None = None` to `TriageReply` with validation in `_coherent` requiring a non-null `DeclineReasonCode` when `verdict in ("declined", "tombstone")` and requiring `reason_code is None` when `verdict == "author"`. Pass `reason_code=reply.reason_code` into `DecisionRecord` in `_record`. Set `reason_code="not-worth-churn"` in `dismiss`, `reason_code="stale"` for superseded author verdicts in `_settle_pass`, and clear `reason_code=None` when a reopened tombstone is converted to `author`. Update `clutch/specs/triage.md` `## Output format` to require `reason_code` from the five-code vocabulary for `tombstone`/`declined` and `null` for `author`, and bump its `version` to the next minor above the version on `main`.
- compatibility: Updates in-repo triage test reply builders and constructors (`tests/loop_helpers.py`, `tests/unit/test_loop_helpers.py`, `tests/harness/daemon_soak.py`, `tests/unit/test_panel_combiners.py`, `tests/unit/test_panel_tie_orders.py`, `tests/unit/test_ticket_write_consumers_author.py`, `tests/unit/test_triage_panel_use.py`, `tests/unit/test_triage_prompt_bound.py`, `tests/unit/test_triage_tombstone_rejected.py`, `tests/integration/test_triage.py`, `tests/integration/test_specs_delimiter_note.py`) in the same change.
- acceptance: `TriageReply` refuses missing or unknown `reason_code` on `declined`/`tombstone` and refuses non-null `reason_code` on `author`; `_record` writes `reason_code` into `tickets/decisions/<id>.md`; `triage.md` lints clean with bumped minor version and pinned tests pass.
- tests: Unit tests in `tests/unit/test_box_decline_reason_codes.py` and existing triage/panel/spec tests.
- post-merge source of truth: `clutch/triage.py`, `clutch/specs/triage.md`

### Requisition review rejection reason code (`clutch/requisition.py`, `clutch/pipeline.py`, `clutch/specs/requisition_review.md`)
- disposition: extend
- owner: `clutch/requisition.py`, `clutch/pipeline.py`, `clutch/specs/requisition_review.md`
- consumers: `clutch/requisition.py::review_ticket`, `clutch/pipeline.py::author_and_review`, `clutch/statedb.py::StateDB.decline_reason_counts`, requisition and pipeline tests
- observable change: Add `reason_code: DeclineReasonCode | None = None` to `RequisitionReply`, `RequisitionVerdict`, and `RequisitionResult`. Validate on both `RequisitionReply` and `RequisitionResult` that `reason_code` is `None` for `verdict == "approve"`, a non-null `DeclineReasonCode` for `verdict == "rma"`, and optional (`DeclineReasonCode | None`) for `verdict == "snag"`. Propagate `reply.reason_code` onto `RequisitionVerdict` in `review_ticket` (mechanical snags keep `reason_code=None`). Update `clutch/specs/requisition_review.md` `## Output format` to document `reason_code` (`null` for `approve`, required closed-vocabulary code for `rma`, optional closed-vocabulary code or `null` for `snag`) and bump its `version` to the next minor above the version on `main`.
- compatibility: `approve` and `snag` replies omitting `reason_code` remain valid; `tests/stage_replies.py::requisition_reply`, `tests/unit/test_fileless_pipeline.py`, and `tests/unit/test_unified_serve.py` supply a valid `reason_code` for `rma` replies; `tests/unit/test_specs.py` and `tests/integration/test_specs_delimiter_note.py` update the `requisition_review.md` version pin.
- acceptance: `RequisitionReply` and `RequisitionResult` refuse missing or unknown `reason_code` on `rma` and refuse non-null `reason_code` on `approve`; `review_ticket` and `author_and_review` preserve `reason_code` in `RequisitionVerdict` and `ticket_revisions.spec_json`; `requisition_review.md` lints clean with bumped minor version.
- tests: Unit tests in `tests/unit/test_box_decline_reason_codes.py` and existing requisition/pipeline/spec tests.
- post-merge source of truth: `clutch/requisition.py`, `clutch/pipeline.py`, `clutch/specs/requisition_review.md`

### StateDB `suggestion_box` resolution and reason-code queries (`clutch/statedb.py`)
- disposition: extend
- owner: `clutch/statedb.py`
- consumers: `clutch/pipeline.py`, future scorecard/training queries, unit tests
- observable change: Keep `SCHEMA_VERSION = 1` and existing `suggestion_box` / `ticket_revisions` / `verdicts` table columns intact. Add `VALID_BOX_STATES = frozenset({"pending", "ticket", "tombstone", "declined"})`, `UnknownBoxItemError(StateDBError)`, and `StateDB` methods `add_suggestion_box_item`, `get_suggestion_box_item`, `list_suggestion_box`, `resolve_suggestion_box_item`, and `decline_reason_counts`. `resolve_suggestion_box_item` enforces `reason_code in DECLINE_REASON_CODES` for `declined`/`tombstone` and `reason_code is None` for `ticket`, storing the resolution dict (`kind`, `link`, `rationale`, `reason_code`) inside `suggestion_box.payload_json` and updating `state`. Extend `apply_verdict` with optional `reason_code: DeclineReasonCode | None = None`, refusing non-null `reason_code` on `confirm` and unknown codes on `reject`, and including `reason_code` in the returned response and `events_log` payload when provided. `decline_reason_counts(*, project_id=None)` returns counts for every code in `DECLINE_REASON_CODES` aggregated across resolved `suggestion_box` declines/tombstones and `ticket_revisions` with `review_status='rma'`.
- compatibility: Existing `state.duckdb` schema version 1 databases open without migration, and existing `apply_verdict` callers omitting `reason_code` are unaffected.
- acceptance: `StateDB` persists and validates `reason_code` on `suggestion_box` resolutions and `apply_verdict`, rejects invalid/missing codes fail-closed, and `decline_reason_counts` tallies both `suggestion_box` declines/tombstones and `rma` requisition revisions accurately with optional `project_id` filtering.
- tests: Unit tests in `tests/unit/test_box_decline_reason_codes.py` and existing `tests/unit/test_statedb.py`.
- post-merge source of truth: `clutch/statedb.py`

## Scope in / Scope out
Scope in:
- `clutch/box.py`:
  - Define `DeclineReasonCode = Literal["already-covered", "not-worth-churn", "too-speculative", "stale", "out-of-scope"]` and `DECLINE_REASON_CODES: tuple[DeclineReasonCode, ...] = get_args(DeclineReasonCode)`.
  - Add `reason_code: DeclineReasonCode | None = None` to `Verdict` with a `@model_validator(mode="after")` rejecting `reason_code is not None` when `verdict == "author"`.
  - Add `reason_code: DeclineReasonCode | None = None` to `DecisionRecord`, and update `render_record` to pass `record.model_dump(exclude_none=True)` to `yaml.safe_dump`.
- `clutch/triage.py`:
  - Import `DeclineReasonCode` from `clutch.box`.
  - Add `reason_code: DeclineReasonCode | None = None` to `TriageReply` and validate in `_coherent` that `(self.reason_code is not None) == (self.verdict != "author")`.
  - Pass `reason_code=reply.reason_code` to `DecisionRecord(...)` in `_record`.
  - Set `reason_code="not-worth-churn"` in `dismiss`, `reason_code="stale"` in the superseded-author `TriageReply` in `_settle_pass`, and `reason_code=None` when a reopened `tombstone` is converted to `author` in `_settle_pass`.
- `clutch/requisition.py`:
  - Import `DeclineReasonCode` from `clutch.box`.
  - Add `reason_code: DeclineReasonCode | None = None` to `RequisitionReply` and validate in `_findings_match_verdict` (or a validator on `RequisitionReply`) that `reason_code is None` when `verdict == "approve"` and `reason_code is not None` when `verdict == "rma"`.
  - Add `reason_code: DeclineReasonCode | None = None` to `RequisitionVerdict`, populated from `reply.reason_code` when `RequisitionReply` parses in `review_ticket` (defaulting to `None` for mechanical snags).
- `clutch/pipeline.py`:
  - Import `DeclineReasonCode` from `clutch.box`.
  - Add `reason_code: DeclineReasonCode | None = None` to `RequisitionResult` with a `@model_validator(mode="after")` rejecting `reason_code is not None` when `verdict == "approve"` and requiring `reason_code is not None` when `verdict == "rma"`.
- `clutch/statedb.py`:
  - Import `DECLINE_REASON_CODES, MESSAGE_CLASSES` from `clutch.box`.
  - Define `VALID_BOX_STATES = frozenset({"pending", "ticket", "tombstone", "declined"})` and `class UnknownBoxItemError(StateDBError): pass`.
  - Add `add_suggestion_box_item`, `get_suggestion_box_item`, `list_suggestion_box`, `resolve_suggestion_box_item`, and `decline_reason_counts` on `StateDB`, keeping `SCHEMA_VERSION = 1` and all existing tables/columns unchanged.
  - Extend `apply_verdict` with optional `reason_code=None`: reject non-null `reason_code` when `action != "reject"`, reject unknown codes not in `DECLINE_REASON_CODES`, and include `reason_code` in the returned response dict when supplied.
- `clutch/specs/triage.md`:
  - Document `reason_code` in `## Output format` (`already-covered`, `not-worth-churn`, `too-speculative`, `stale`, or `out-of-scope` for `tombstone` or `declined`; `null` for `author`).
  - Bump `version` to the next minor above the version on `main`.
- `clutch/specs/requisition_review.md`:
  - Document `reason_code` in `## Output format` (`null` for `approve`; one of `already-covered`, `not-worth-churn`, `too-speculative`, `stale`, or `out-of-scope` for `rma`; optional member of that set or `null` for `snag`).
  - Bump `version` to the next minor above the version on `main`.
- `docs/how-clutch-works.md`:
  - Update section `### 9.2 Triage` only to note that `tombstone` and `declined` verdicts (and requisition `rma` rejections) carry a closed `reason_code` from `clutch/box.py` (`already-covered`, `not-worth-churn`, `too-speculative`, `stale`, `out-of-scope`) persisted in decision records and `state.duckdb`.
  - Coordination with overlapping confirmed tickets: `doc-facet-registry` edits `§2.1 Verbs` and adds `§15. Documents`, `index-parquet-vss-sidecar` edits `§14. Project index`, and `training-gdrive-backup` edits `§2.1 Verbs`; all are disjoint from `§9.2 Triage` in either merge order.
- Existing test helpers and version-pinned tests forced by the schema/version changes:
  - `tests/loop_helpers.py`: add optional `reason_code=None` parameter to `reply(...)`, defaulting to `None` for `"author"`, `"already-covered"` for `"tombstone"`, and `"not-worth-churn"` for `"declined"`.
  - `tests/unit/test_loop_helpers.py`: update `test_triage_reply` expected JSON strings to include `reason_code`.
  - `tests/stage_replies.py`: add optional `reason_code=None` parameter to `requisition_reply(...)`; include `"reason_code": reason_code or "out-of-scope"` when `verdict == "rma"`, and include `"reason_code": reason_code` when explicitly passed for other verdicts (omitting the key when `reason_code is None` and `verdict != "rma"` so existing `"approve"`/`"snag"` equality tests stay unchanged).
  - `tests/harness/daemon_soak.py`: include `reason_code="not-worth-churn"` in the synthetic `declined` triage reply dict.
  - `tests/unit/test_panel_combiners.py`, `tests/unit/test_panel_tie_orders.py`, `tests/unit/test_ticket_write_consumers_author.py`, `tests/unit/test_triage_panel_use.py`, `tests/unit/test_triage_prompt_bound.py`, `tests/unit/test_triage_tombstone_rejected.py`: supply `reason_code` in `TriageReply(...)` constructors.
  - `tests/unit/test_fileless_pipeline.py` and `tests/unit/test_unified_serve.py`: supply `reason_code="out-of-scope"` where `RequisitionResult` is constructed with `verdict="rma"`.
  - `tests/unit/test_specs.py`: update the `requisition_review` version pin to match the bumped minor version.
  - `tests/integration/test_specs_delimiter_note.py`: update the `requisition_review` and `triage` version pins to match their bumped minor versions.
  - `tests/integration/test_triage.py`: update the `triage.md` version assertions/fixtures to match the bumped minor version and verify `record.reason_code` on `tombstone` and `declined` records.
- New unit tests:
  - Create `tests/unit/test_box_decline_reason_codes.py` covering `DECLINE_REASON_CODES`, `Verdict` / `DecisionRecord` validation and round-trip (including legacy records without `reason_code`), `TriageReply` / `_record` / `dismiss` / reopened-tombstone conversion, `RequisitionReply` / `RequisitionVerdict` / `review_ticket` (via fakes under `tmp_path`), `RequisitionResult` / `author_and_review` in `StateDB`, `StateDB` `suggestion_box` CRUD + `resolve_suggestion_box_item` + `apply_verdict` + `decline_reason_counts`, and spec output-format checks (using `tmp_path` or in-memory text; repo-file spec checks stay in `tests/unit/test_specs.py` / `tests/integration/test_specs_delimiter_note.py`).

Scope out:
- `clutch/author.py`, `clutch/__main__.py`, `clutch/config.py`, `clutch/index.py`, `clutch/backup.py`, `clutch/fold.py`, `clutch/driver.py`, `clutch/scorecard.py`, and `clutch/training.py` (training export / triage eval follow-ups are owned by `training-triage-downstream-label` and `training-eval-triage-lens`).
- Migrating or rewriting existing historical `tickets/decisions/*.md` or `box/*.json` files.
- Adding tests to hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/box.py
- clutch/triage.py
- clutch/requisition.py
- clutch/pipeline.py
- clutch/statedb.py
- clutch/specs/triage.md
- clutch/specs/requisition_review.md
- docs/how-clutch-works.md
- tests/loop_helpers.py
- tests/stage_replies.py
- tests/harness/daemon_soak.py
- tests/unit/test_box_decline_reason_codes.py
- tests/unit/test_loop_helpers.py
- tests/unit/test_panel_combiners.py
- tests/unit/test_panel_tie_orders.py
- tests/unit/test_ticket_write_consumers_author.py
- tests/unit/test_triage_panel_use.py
- tests/unit/test_triage_prompt_bound.py
- tests/unit/test_triage_tombstone_rejected.py
- tests/unit/test_fileless_pipeline.py
- tests/unit/test_unified_serve.py
- tests/unit/test_specs.py
- tests/integration/test_specs_delimiter_note.py
- tests/integration/test_triage.py

## Acceptance criteria
1. `clutch.box.DECLINE_REASON_CODES` equals `("already-covered", "not-worth-churn", "too-speculative", "stale", "out-of-scope")` (not an empty or open set); `Verdict` accepts `reason_code` on `declined`/`tombstone`, rejects unknown codes, and rejects non-null `reason_code` on `author`; `DecisionRecord` round-trips `reason_code` through `render_record` and `parse_record` while legacy records without `reason_code` still parse with `reason_code is None`, checked by `./dev.py test tests/unit/test_box_decline_reason_codes.py`.
2. `TriageReply` requires a valid `DeclineReasonCode` for `declined` and `tombstone` (rejecting missing or unknown codes) and rejects any non-null `reason_code` for `author`; `clutch/triage.py::_record` persists `reply.reason_code` in `DecisionRecord`, `dismiss` sets `"not-worth-churn"`, superseded author verdicts set `"stale"`, and reopened tombstones converted to `author` clear `reason_code` to `None`, checked by `./dev.py test tests/unit/test_box_decline_reason_codes.py tests/unit/test_triage_panel_use.py tests/unit/test_triage_prompt_bound.py tests/unit/test_triage_tombstone_rejected.py tests/unit/test_panel_combiners.py tests/unit/test_panel_tie_orders.py tests/unit/test_ticket_write_consumers_author.py tests/unit/test_loop_helpers.py tests/integration/test_triage.py`.
3. `RequisitionReply` and `RequisitionResult` require a valid `DeclineReasonCode` for `verdict == "rma"` (rejecting missing or unknown codes), reject non-null `reason_code` for `verdict == "approve"`, and allow `None` or a valid `DeclineReasonCode` for `verdict == "snag"`; `review_ticket` populates `RequisitionVerdict.reason_code` from `reply.reason_code` (and `None` for mechanical snags) and `author_and_review` persists `reason_code` in `ticket_revisions.spec_json`, checked by `./dev.py test tests/unit/test_box_decline_reason_codes.py tests/unit/test_stage_replies.py tests/unit/test_fileless_pipeline.py tests/unit/test_unified_serve.py tests/integration/test_requisition.py`.
4. `StateDB` keeps `SCHEMA_VERSION == 1` and existing tables intact, adds `add_suggestion_box_item`, `get_suggestion_box_item`, `list_suggestion_box`, `resolve_suggestion_box_item`, and `decline_reason_counts`, refuses invalid/missing `reason_code` on `declined`/`tombstone` resolutions and non-null `reason_code` on `ticket` resolutions or `confirm` verdicts, and `decline_reason_counts(project_id=...)` returns exact per-code counts across both `suggestion_box` declines/tombstones and `rma` `ticket_revisions` (not zeroing out either source or leaking another project's counts), checked by `./dev.py test tests/unit/test_box_decline_reason_codes.py tests/unit/test_statedb.py`.
5. `clutch/specs/triage.md` and `clutch/specs/requisition_review.md` document `reason_code` with all five closed-vocabulary values in `## Output format`, lint clean under `lint_spec`, and bump their `version` to the next minor above `main` with matching pins in `tests/unit/test_specs.py`, `tests/integration/test_specs_delimiter_note.py`, and `tests/integration/test_triage.py`; `docs/how-clutch-works.md` section `### 9.2 Triage` documents the closed vocabulary, checked by `./dev.py test tests/unit/test_specs.py tests/integration/test_specs_delimiter_note.py tests/integration/test_triage.py`.

## Verification
```
./dev.py test tests/unit/test_box_decline_reason_codes.py tests/unit/test_statedb.py tests/unit/test_specs.py tests/unit/test_stage_replies.py tests/unit/test_loop_helpers.py tests/unit/test_panel_combiners.py tests/unit/test_panel_tie_orders.py tests/unit/test_ticket_write_consumers_author.py tests/unit/test_triage_panel_use.py tests/unit/test_triage_prompt_bound.py tests/unit/test_triage_tombstone_rejected.py tests/unit/test_fileless_pipeline.py tests/unit/test_unified_serve.py tests/integration/test_specs_delimiter_note.py tests/integration/test_triage.py tests/integration/test_requisition.py
```

## Definition of rejected
- Any `declined`/`tombstone` triage reply, `suggestion_box` resolution, or `rma` requisition reply/result is accepted without a member of `DECLINE_REASON_CODES` or with an unknown reason code.
- Any existing `box/*.json` or `tickets/decisions/*.md` file without `reason_code` fails to parse, or `StateDB` breaks `SCHEMA_VERSION = 1` compatibility.
- Any test in `tests/unit/test_box_decline_reason_codes.py` reads or writes disk outside `tmp_path`, starts a process, or opens a network connection.
- Any file outside `## Scope fence` is modified, or any prompt spec version is not bumped with its pinned tests updated.

## Time budget
- expected: 15m
- stuck: 30m
