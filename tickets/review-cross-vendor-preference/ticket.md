---
state: draft
source: human
priority: P2
kind: feature
---

## Depends on
- multi-project-parallel-dispatch-merge

## Context
- docs/provider-roles-plan.md#5. Cross-vendor review preference
- clutch/journal.py::SIGNAL_NAMES
- clutch/providers.py::candidates
- clutch/providers.py::panel_members
- clutch/providers.py::ProviderLLM.admitted_call
- clutch/thresh.py::Thresh._select
- clutch/workspace.py::WorkspaceConfig
- clutch/workspace.py::load_workspace
- clutch/pipeline.py::WorkerHandoffPayload
- clutch/pipeline.py::ReviewResult
- clutch/pipeline.py::run_review
- clutch/pipeline.py::execute_fileless_ticket
- clutch/pipeline.py::run_fileless_ticket
- clutch/statedb.py::StateDB.record_handoff
- clutch/statedb.py::StateDB.decline_reason_counts
- clutch/scorecard.py::PanelScorecard
- clutch/scorecard.py::project_scorecard
- clutch/scorecard.py::panel_lines
- docs/how-clutch-works.md#8.2 Routing
- docs/how-clutch-works.md#9.6 Scorecard and baseline
- tests/integration/test_closed_sets.py::test_journal_closed_sets_and_constants
- tests/unit/test_panel_scorecard_kinds.py
- tests/unit/test_panel_member_keys.py

## Goal / Why
Deliver release `0.9.0` roadmap row 246 (`review-cross-vendor-preference`, `docs/provider-roles-plan.md` §5): when selecting a candidate for `review`, order available candidates whose provider differs from the ticket's `implement` provider ahead of matching-vendor candidates in both engine routing (`clutch/providers.py`) and `<workspace>/workspace.yaml` routing (`clutch/workspace.py`), falling back to a matching vendor without waiting when no differing candidate is available (`none_routed` or `held`), and record `review_vendor` (`distinct` vs. `same` plus reason) in the journal, `state.duckdb`, and the panel scorecard.

Today review selection ignores which provider implemented the ticket, so a model from the same vendor often reviews its own work even when another vendor is routed and available, and neither `state.duckdb` nor the scorecard tracks whether reviews ran cross-vendor or why they fell back to the same vendor.

## Boundary contract

### Cross-vendor review ordering and `review_vendor` signal (`clutch/providers.py`, `clutch/journal.py`)
- disposition: extend
- owner: `clutch/providers.py`, `clutch/journal.py`
- consumers: `clutch/providers.py::ProviderLLM.admitted_call`, `clutch/workspace.py`, `clutch/pipeline.py`, `clutch/scorecard.py`, `clutch/statedb.py`, unit and integration tests
- observable change: Add `"review_vendor"` to `clutch/journal.py::SIGNAL_NAMES`. In `clutch/providers.py`, define closed vocabulary `ReviewVendorOutcome = Literal["distinct", "same"]`, `REVIEW_VENDOR_OUTCOMES`, `ReviewVendorReason = Literal["none_routed", "held"]`, `REVIEW_VENDOR_REASONS`, and frozen dataclass `ReviewVendorFact(outcome, reason, implement_provider, review_provider)`, plus pure helpers `prefer_cross_vendor(route, implement_provider, *, provider_of=...)`, `classify_review_vendor(route, selected_provider, implement_provider, *, provider_of=...)`, and `last_implement_provider(events, ticket)`. Extend `panel_members(..., *, implement_provider=None)` to order review candidates via `prefer_cross_vendor` when `surface == "review"` and `implement_provider is not None`. Update `ProviderLLM.admitted_call` so `surface == "review"` with a non-None `ticket` and a prior `implement` completion in `self.session.journal` reorders candidates via `prefer_cross_vendor` (and `panel_members` when `index is not None`), lets `Thresh._select` fall through to a matching vendor without waiting when differing vendors are held or absent, and appends `EventType.SIGNAL` `{"signal": "review_vendor", "outcome": fact.outcome, "reason": fact.reason, "implement_provider": fact.implement_provider, "review_provider": fact.review_provider, "call_key": call_key}` after admission succeeds.
- compatibility: Non-review surfaces and review calls with no prior `implement` completion in the journal (or a test session without `.journal`) keep exact existing ordering and emit no `review_vendor` signal. `tests/integration/test_closed_sets.py` is updated for the new `SIGNAL_NAMES` entry; `tests/integration/test_vocabularies.py` stays green because `clutch/providers.py` appends `"review_vendor"`.
- acceptance: `prefer_cross_vendor`, `classify_review_vendor`, `last_implement_provider`, `panel_members`, and `ProviderLLM.admitted_call` order differing available review candidates first, fall back without waiting when differing candidates are held or unrouted, and journal `review_vendor` with exact `outcome` and `reason`.
- tests: Unit tests in `tests/unit/test_review_cross_vendor_preference.py`, plus `tests/integration/test_closed_sets.py` and `tests/integration/test_vocabularies.py`.
- post-merge source of truth: `clutch/providers.py`, `clutch/journal.py`

### Workspace routing cross-vendor review selection (`clutch/workspace.py`)
- disposition: extend
- owner: `clutch/workspace.py`
- consumers: Workspace multi-project dispatchers and callers of `<workspace>/workspace.yaml` routing, unit tests
- observable change: Extend `WorkspaceConfig.provider_routes` from `dict[str, str] = {}` to `dict[str, str | list[str]] = {}` with a Pydantic validator refusing blank route keys, blank provider names, or empty candidate lists (fail-closed via `WorkspaceError` on `load_workspace`). Add frozen dataclass `ReviewRouteSelection(provider: str | None, ordered: tuple[str, ...], vendor: ReviewVendorFact | None)` and pure function `select_review_provider(config: WorkspaceConfig, *, implement_provider: str | None = None, unavailable: Collection[str] = ()) -> ReviewRouteSelection`, delegating ordering and classification to `clutch/providers.py::prefer_cross_vendor` and `classify_review_vendor`.
- compatibility: Existing `workspace.yaml` files omitting `provider_routes` or using single-string values (`review: claude`) remain valid with identical behavior.
- acceptance: `load_workspace` accepts single-string and list-of-strings `provider_routes`, rejects blank strings and empty lists, and `select_review_provider` selects a differing available provider ahead of `implement_provider`, falls back without waiting when differing providers are in `unavailable` (`reason="held"`) or absent (`reason="none_routed"`), and returns `provider=None, vendor=None` when no candidate is available.
- tests: Unit tests in `tests/unit/test_review_cross_vendor_preference.py` and existing `tests/unit/test_workspace_store.py`.
- post-merge source of truth: `clutch/workspace.py`

### Fileless review handoff and `state.duckdb` vendor counts (`clutch/pipeline.py`, `clutch/statedb.py`)
- disposition: extend
- owner: `clutch/pipeline.py`, `clutch/statedb.py`
- consumers: Fileless pipeline callers, `StateDB` scorecard/reporting queries, unit tests
- observable change: In `clutch/pipeline.py`, add optional `provider: str | None = None` and `model: str | None = None` to `WorkerHandoffPayload`; add optional `review_vendor: ReviewVendorOutcome | None = None` and `review_vendor_reason: ReviewVendorReason | None = None` to `ReviewResult` with a fail-closed `@model_validator(mode="after")` (`None` and `"distinct"` require `review_vendor_reason is None`, `"same"` requires `review_vendor_reason in ("none_routed", "held")`); add optional keyword `review_candidates: Sequence[str] = ()` to `run_review`, `execute_fileless_ticket`, and `run_fileless_ticket` so `run_review` derives and persists `review_vendor`, `review_vendor_reason`, and `implement_provider` into the `"review"` handoff payload in `state.duckdb`. In `clutch/statedb.py`, keep `SCHEMA_VERSION = 1` unchanged and add `review_vendor_counts(self, *, project_id=None) -> dict[str, int]` returning `{"distinct": int, "same": int, "none_routed": int, "held": int}` tallied from `stage_handoffs` (`stage = 'review'`) joined to `tickets`, ignoring legacy/malformed rows.
- compatibility: All new fields and parameters are defaulted; existing `WorkerHandoffPayload`, `ReviewResult`, `run_review`, `execute_fileless_ticket`, `run_fileless_ticket`, and `state.duckdb` schema v1 callers continue working unchanged.
- acceptance: `ReviewResult` rejects inconsistent `review_vendor`/`review_vendor_reason` combinations; `run_review` persists `review_vendor`, `review_vendor_reason`, and `implement_provider` in `stage_handoffs`; `StateDB.review_vendor_counts` accurately counts `distinct`, `same`, `none_routed`, and `held` with and without `project_id` filtering while ignoring legacy/malformed rows.
- tests: Unit tests in `tests/unit/test_review_cross_vendor_preference.py` and existing `tests/unit/test_fileless_pipeline.py`, `tests/unit/test_statedb.py`.
- post-merge source of truth: `clutch/pipeline.py`, `clutch/statedb.py`

### Panel scorecard `review_vendor` accounting (`clutch/scorecard.py`, `docs/how-clutch-works.md`)
- disposition: extend
- owner: `clutch/scorecard.py`, `docs/how-clutch-works.md`
- consumers: `clutch/status.py`, `clutch/retro.py`, operators reading `view status` / retro reports, unit tests
- observable change: Add frozen dataclass `ReviewVendorRow(vendor: str, reviews: int, none_routed: int = 0, held: int = 0)` and defaulted field `vendors: tuple[ReviewVendorRow, ...] = ()` on `PanelScorecard`. In `project_scorecard(window)`, fold `EventType.SIGNAL` events with `body.get("signal") == "review_vendor"` and valid `(outcome, reason)` pairs (`("distinct", None)` or `("same", "none_routed" | "held")`) into `panel.vendors` in canonical order `("distinct", "same")`, omitting 0-review outcomes and ignoring malformed signals. In `panel_lines(card)`, return `[]` only when `panel.outcome == "no_panel_reviews"` and `not panel.vendors`, and append the `| Review vendor | Reviews | None routed | Held |` table when `panel.vendors` is non-empty (with `## Panel scorecard` header if `panel.outcome == "no_panel_reviews"`). Update `docs/how-clutch-works.md` `### 8.2 Routing` and `### 9.6 Scorecard and baseline`.
- compatibility: Windows without `review_vendor` signals produce `panel.vendors == ()` and byte-identical `panel_lines(card)` output.
- acceptance: `project_scorecard` separates `distinct` and `same` (`none_routed` / `held`) review counts, ignores malformed `review_vendor` signals, and `panel_lines` renders the breakdown both with and without multi-slot panel reviews while keeping output unchanged when no `review_vendor` signals exist.
- tests: Unit tests in `tests/unit/test_review_cross_vendor_preference.py` and existing `tests/unit/test_panel_scorecard.py`, `tests/unit/test_panel_scorecard_kinds.py`.
- post-merge source of truth: `clutch/scorecard.py`, `docs/how-clutch-works.md`

## Scope in / Scope out
Scope in:
- `clutch/journal.py`:
  - Add `"review_vendor"` to `SIGNAL_NAMES`.
- `clutch/providers.py`:
  - Import `Iterable`, `TypeVar` (or generic typing) and `get_args` as needed.
  - Define `ReviewVendorOutcome`, `REVIEW_VENDOR_OUTCOMES`, `ReviewVendorReason`, `REVIEW_VENDOR_REASONS`, `ReviewVendorFact`, `prefer_cross_vendor`, `classify_review_vendor`, and `last_implement_provider`.
  - Extend `panel_members` with optional keyword-only `implement_provider: str | None = None` to apply `prefer_cross_vendor` when `surface == "review"`.
  - Update `ProviderLLM.admitted_call` to prefer differing vendors on `review` when a prior `implement` provider exists in `self.session.journal` (checked via `getattr(self.session, "journal", None)`), fall back to matching vendors without waiting when differing vendors are unavailable, and append the `review_vendor` signal after admission succeeds.
- `clutch/workspace.py`:
  - Import `Collection` and `ReviewVendorFact`, `classify_review_vendor`, `prefer_cross_vendor` from `clutch.providers`.
  - Extend `WorkspaceConfig.provider_routes` to `dict[str, str | list[str]] = {}` with fail-closed validation against blank keys, blank provider strings, and empty candidate lists.
  - Add `ReviewRouteSelection` and `select_review_provider`.
- `clutch/pipeline.py`:
  - Import `ReviewVendorOutcome`, `ReviewVendorReason`, `classify_review_vendor` from `clutch.providers`.
  - Add optional `provider: str | None = None` and `model: str | None = None` to `WorkerHandoffPayload`.
  - Add optional `review_vendor` and `review_vendor_reason` with fail-closed validator to `ReviewResult`.
  - Add optional `review_candidates: Sequence[str] = ()` to `run_review`, `execute_fileless_ticket`, and `run_fileless_ticket`, and persist `review_vendor`, `review_vendor_reason`, and `implement_provider` in the `"review"` handoff payload in `state.duckdb`.
- `clutch/statedb.py`:
  - Add `review_vendor_counts(self, *, project_id=None) -> dict[str, int]` querying `stage_handoffs` (`stage = 'review'`) with optional `project_id` filtering while keeping `SCHEMA_VERSION = 1` unchanged.
- `clutch/scorecard.py`:
  - Add `ReviewVendorRow` and defaulted `vendors: tuple[ReviewVendorRow, ...] = ()` on `PanelScorecard`.
  - Fold valid `review_vendor` signals in `project_scorecard` and render the `Review vendor` table in `panel_lines`.
- `docs/how-clutch-works.md`:
  - Update `### 8.2 Routing` and `### 9.6 Scorecard and baseline` only.
  - Coordination with overlapping active tickets: `isolated-readonly-call` edits `§10.4` (and `CliAdapter.invoke` in `clutch/providers.py`), `index-parquet-vss-sidecar` edits `§14`, `service-tailscale-http-viewer`, `training-gdrive-backup`, and `docset-manifest` edit CLI/service/docs sections; all are disjoint from `§8.2` and `§9.6` (and from `ProviderLLM.admitted_call` / routing helpers in `clutch/providers.py`).
- `tests/integration/test_closed_sets.py`:
  - Add `"review_vendor"` to the expected `journal.SIGNAL_NAMES` frozenset in `test_journal_closed_sets_and_constants`.
- `tests/unit/test_review_cross_vendor_preference.py`:
  - New unit test module (using only `tmp_path` and in-memory fakes; no real repo reads, processes, or network) exercising all new code paths in `clutch/providers.py`, `clutch/journal.py`, `clutch/workspace.py`, `clutch/pipeline.py`, `clutch/statedb.py`, and `clutch/scorecard.py`.

Scope out:
- Applying cross-vendor preference to non-review surfaces (`requisition_review`, `diagnose`, `triage`, `author`, `implement`).
- Blocking or waiting for a differing vendor when all differing candidates are held or unrouted (preference is never a hold).
- Editing `clutch/__main__.py`, `clutch/stages.py`, `clutch/thresh.py`, `clutch/driver.py`, `clutch/providers.py::CliAdapter.invoke`, or any prompt spec under `clutch/specs/`.
- Adding new tests, fixtures, or helpers to hot test files (`test_daemon_composition.py`, `test_drain.py`, `test_mergequeue.py`, `test_stages.py`, `test_cli.py`, `test_watch.py`, `serve_rig.py`).

## Scope fence
- clutch/journal.py
- clutch/providers.py
- clutch/workspace.py
- clutch/pipeline.py
- clutch/statedb.py
- clutch/scorecard.py
- docs/how-clutch-works.md
- tests/integration/test_closed_sets.py
- tests/unit/test_review_cross_vendor_preference.py

## Acceptance criteria
- `prefer_cross_vendor` stably orders differing-vendor candidates ahead of `implement_provider` (not preserving a matching-vendor candidate in front) and returns the input order unchanged when `implement_provider` is `None`, verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py`.
- `classify_review_vendor` returns `("distinct", None)` when `selected_provider != implement_provider`, `("same", "held")` when a differing vendor was routed but the matching vendor ran (not `"none_routed"`), and `("same", "none_routed")` when no differing vendor was routed (not `"held"`), verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py`.
- `ProviderLLM.admitted_call` on `surface="review"` selects an available differing vendor ahead of the ticket's last `implement` provider from the journal and journals `review_vendor` with `outcome="distinct", reason=None`; when all differing vendors are held by quota cooldown, auth exclusion, or an open breaker, it runs on the matching vendor without waiting and journals `outcome="same", reason="held"` (not raising `ProviderDrought` or waiting); when only the matching vendor is routed, it journals `outcome="same", reason="none_routed"`; and when no prior `implement` completion exists or the surface is not `"review"`, it keeps the configured order and emits no `review_vendor` signal, verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py tests/unit/test_panel_member_keys.py`.
- `panel_members` with `surface="review"` and `implement_provider` prefers differing-vendor candidates when filling panel slots (not filling slot 0 with the implement vendor when differing vendors are routed), verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py`.
- `WorkspaceConfig` accepts both single-string and list-of-strings `provider_routes` entries in `workspace.yaml` and rejects blank keys, blank providers, or empty candidate lists with `WorkspaceError`; `select_review_provider` selects a differing available provider ahead of `implement_provider`, falls back to the matching provider with `reason="held"` when differing providers are in `unavailable` or `reason="none_routed"` when none are routed, and returns `provider=None, vendor=None` when all candidates are unavailable, verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py tests/unit/test_workspace_store.py`.
- `ReviewResult` refuses inconsistent `review_vendor`/`review_vendor_reason` pairs (`"distinct"` with a non-null reason, `"same"` with `None` or an unknown reason, or `None` with a non-null reason); `run_review` persists `review_vendor`, `review_vendor_reason`, and `implement_provider` in the `state.duckdb` `"review"` stage handoff; and `StateDB.review_vendor_counts` returns accurate `distinct`, `same`, `none_routed`, and `held` counts with optional `project_id` filtering while ignoring legacy rows lacking `review_vendor`, verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py tests/unit/test_fileless_pipeline.py tests/unit/test_statedb.py`.
- `project_scorecard` counts valid `review_vendor` signals into `PanelScorecard.vendors` separated by `distinct` and `same` (with `none_routed` and `held` counts) while ignoring malformed signals, and `panel_lines` renders the `Review vendor` table when `vendors` is non-empty while leaving output unchanged when no `review_vendor` signals exist, verified by `./dev.py test tests/unit/test_review_cross_vendor_preference.py tests/unit/test_panel_scorecard.py tests/unit/test_panel_scorecard_kinds.py`.
- `SIGNAL_NAMES` closed-set and engine-signal vocabulary checks pass with `"review_vendor"` registered and emitted, verified by `./dev.py test tests/integration/test_closed_sets.py tests/integration/test_vocabularies.py`.
- `docs/how-clutch-works.md` sections `8.2 Routing` and `9.6 Scorecard and baseline` describe cross-vendor review preference, `review_vendor` recording in the journal and `state.duckdb`, and scorecard reporting, verified in review.

## Verification
```
./dev.py test tests/unit/test_review_cross_vendor_preference.py tests/unit/test_panel_member_keys.py tests/unit/test_panel_scorecard.py tests/unit/test_panel_scorecard_kinds.py tests/unit/test_workspace_store.py tests/unit/test_fileless_pipeline.py tests/unit/test_statedb.py tests/integration/test_closed_sets.py tests/integration/test_vocabularies.py
```

## Definition of rejected
- Review waits, parks as `provider_drought`, or fails when a matching-vendor candidate is available and differing-vendor candidates are held or absent.
- Non-review surfaces (`implement`, `diagnose`, `triage`, `author`, `requisition_review`) change candidate ordering or emit `review_vendor` signals.
- `ProviderLLM.admitted_call` breaks sessions without `.journal` (such as `tests/unit/test_panel_member_keys.py`) or emits `review_vendor` on replay.
- `state.duckdb` bumps `SCHEMA_VERSION` or alters existing table columns.
- New tests are placed in any of the seven hot test files, or unit tests touch repo files, subprocesses, or network outside `tmp_path`/fakes.
- Any file outside `## Scope fence` is modified.

## Time budget
- expected: 15m
- stuck: 30m
