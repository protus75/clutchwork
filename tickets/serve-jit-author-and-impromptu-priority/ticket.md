---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- fileless-ticket-handoff-pipeline

## Context
- docs/workspace-mcp-plan.md#3.3
- docs/workspace-mcp-plan.md#3.7
- docs/workspace-mcp-plan.md#4.
- clutch/pipeline.py
- clutch/statedb.py::StateDB
- clutch/statedb.py::UnknownTicketError
- clutch/statedb.py::RevisionConflictError
- clutch/tickets.py::in_fence
- clutch/tickets.py::lint_memory
- clutch/tickets.py::PRIORITIES
- clutch/workspace.py::WorkspaceConfig
- clutch/drain.py::chain
- clutch/drain.py::_soft_edges
- test-gate.toml
- tests/integration/conftest.py::REAL_IO_TESTS

## Goal / Why
Deliver the native fileless `serve` scheduler and loop (`clutch/unified_serve.py`) for the first half of `docs/workspace-mcp-plan.md` Phase 4 (`docs/roadmap.md` row 240): pull unsettled work natively from `impromptu_rows` and `roadmap_rows` in `StateDB`, maintain a bounded `author_ahead` lookahead window (default `3`, backing off to `2` after a drift `premise_failed` until quiescence), detect and incrementally refresh stale confirmed-unrun revisions whose `Context` or `Scope fence` was touched by an upstream merge before dispatching `Implement`, and enforce strict Tier 0 / Tier 1 (`impromptu`) over Tier 2 (`roadmap`) preemption with spare-slot backfill and zero mid-stage kills.

Today `clutch/pipeline.py` runs one ticket at a time from Author through Squash-Merge (`run_fileless_ticket`), while legacy `clutch/serve.py` still drives v1 file-based `tickets/<stem>/` and Suggestion Box loops. Building `clutch/unified_serve.py` over `StateDB` and `clutch/pipeline.py` decouples just-in-time authoring from execution, enforces impromptu priority without aborting in-flight work, and provides the clean scheduler foundation that `docs/roadmap.md` row 241 (`multi-project-parallel-dispatch-merge`) extends with per-project merge queues and host locks.

## Boundary contract
### Unified fileless serve scheduler (`clutch/unified_serve.py`)
- disposition: create
- owner: clutch/unified_serve.py
- consumers: `docs/roadmap.md` row 241 (`multi-project-parallel-dispatch-merge`), unit tests, and E2E integration tests
- closest existing: `clutch/serve.py` and `clutch/scheduler.py` (coupled to v1 `Journal`, `Lockfile`, `tickets/<stem>/` intake, and single-repo `Ticket` objects)
- earning reason: Native Phase 4 orchestration boundary pulling from DuckDB `impromptu_rows` and `roadmap_rows`, enforcing `author_ahead` lookahead + drift backoff, pre-dispatch stale revision refresh, and Tier 1 over Tier 2 preemption with spare-slot backfill over `StateDB` and `clutch/pipeline.py` without disturbing legacy v1 `clutch/serve.py`.
- observable change: Create `clutch/unified_serve.py` exporting `SETTLED_STATES`, strict Pydantic v2 models (`QueueItem`, `DispatchCandidate`, `ServeStepSummary`), pure helpers (`normalize_ref`, `extract_target_paths`, `context_paths`, `paths_overlap`, `revision_touched_by_diff`, `current_milestone`, `row_chain_length`, `order_candidates`, `select_dispatch`), and the async `UnifiedServe` loop (`effective_author_ahead`, `mark_stale_revisions`, `refresh_revision`, `author_frontier`, `step`, `run_until_idle`, `run`) with the exact contracts in `## Scope in / Scope out`.
- compatibility: Purely additive module; legacy v1 `clutch/serve.py`, `clutch/scheduler.py`, and `clutch/drain.py` remain untouched.
- acceptance: `UnifiedServe` authors at most `author_ahead` (default 3) confirmed-unrun tickets in strict Tier 0 -> Tier 1 (`impromptu`) -> Tier 2 (`roadmap`, current milestone) order, skips rows with unsettled `Depends on` or target paths overlapping active/confirmed-unrun fences, backs off `effective_author_ahead` to 2 after a `premise_failed` outcome and restores it at quiescence, marks confirmed-unrun revisions `needs_refresh` when an upstream merge touches `Context` or `Scope fence` (leaving untouched revisions `approve` with their original `base_sha`, relying on `merge_squash` rebase), refreshes `needs_refresh` revisions against new `HEAD` before dispatching `Implement`, preempts queued roadmap rows when an impromptu row arrives without cancelling running stages, and backfills spare `max_runs` slots with non-conflicting Tier 2 tickets that do not overlap running or waiting Tier 0/1 fences.
- tests: `tests/unit/test_unified_serve.py`, `tests/integration/test_unified_serve_e2e.py`
- post-merge source of truth: `clutch/unified_serve.py`

### Pipeline execution entrypoint and state override (`clutch/pipeline.py`)
- disposition: extend
- owner: clutch/pipeline.py
- consumers: `clutch/unified_serve.py`, `clutch/pipeline.py::run_fileless_ticket`, unit tests
- observable change: Add optional keyword parameter `state: str | None = None` to `author_and_review` (default `None` preserves `draft.frontmatter.state`, while `state="confirmed"` stores operator/fold-authorized `impromptu` and `roadmap` rows as `confirmed`), and extract `execute_fileless_ticket(*, db, git, exec_, worktrees_root, ticket_id, implement_fn, code_review_fn, diagnose_fn=None, rework_fn=None, evidence=None, env=None, max_attempts=2) -> PipelineOutcome` from `run_fileless_ticket` so `UnifiedServe` executes already-authored tickets without re-running `author_and_review`.
- compatibility: All existing `author_and_review` and `run_fileless_ticket` call signatures and return values remain unchanged.
- acceptance: `author_and_review(..., state="confirmed")` stores `tickets.state == "confirmed"` even when draft frontmatter has `state: draft`; `execute_fileless_ticket` executes an already-authored approved ticket through Implement -> Check -> Review -> Squash-Merge (or `already_satisfied`), returns `PipelineOutcome(state=verdict, attempts=0)` for `snag`/`rma` revisions, and raises `PipelineError` if `review_status` is `pending` or `needs_refresh`; `run_fileless_ticket` delegates to `author_and_review` + `execute_fileless_ticket` with existing tests passing unchanged.
- tests: `tests/unit/test_unified_serve.py`, `tests/unit/test_fileless_pipeline.py`
- post-merge source of truth: `clutch/pipeline.py`

### Revision review-status and ticket state mutations (`clutch/statedb.py`)
- disposition: extend
- owner: clutch/statedb.py
- consumers: `clutch/unified_serve.py`, unit tests
- observable change: Add closed vocabularies `VALID_REVIEW_STATUSES = frozenset({"pending", "approve", "snag", "rma", "needs_refresh"})` and `VALID_TICKET_STATES = frozenset({"draft", "confirmed", "rejected", "merged", "already_satisfied", "snag", "rma", "escalated", "premise_failed", "incomplete"})`, plus two transactional idempotent methods on `StateDB`: `set_revision_review_status(*, ticket_id, rev, review_status, request_id=None)` (updating `ticket_revisions.review_status` for `(ticket_id, rev)` and logging `ticket.revision_status`) and `set_ticket_state(*, ticket_id, state, request_id=None)` (updating `tickets.state` and `updated_at` and logging `ticket.set_state`).
- compatibility: Purely additive methods and constants; existing `StateDB` schema, tables, `upsert_ticket`, and all other existing methods remain unchanged.
- acceptance: Both new methods reject values outside their closed vocabularies with `ValueError`, reject unknown `ticket_id` (or unknown `(ticket_id, rev)` for `set_revision_review_status`) with `UnknownTicketError`, persist the updated column and `events_log` entry, and replay idempotently on repeated `request_id`.
- tests: `tests/unit/test_statedb_serve_state.py`
- post-merge source of truth: `clutch/statedb.py`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_unified_serve_e2e.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries and I/O guard enforcement remain unchanged.
- acceptance: `tests/integration/test_unified_serve_e2e.py` runs real git worktrees, merges, and `StateDB` under `tmp_path`, and `tests/integration/test_disk_io_skip_list.py` passes unchanged.
- tests: `tests/integration/test_unified_serve_e2e.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `clutch/unified_serve.py`, `tests/integration/conftest.py`

## Scope in / Scope out
In:
- `clutch/statedb.py`:
  - Add `VALID_REVIEW_STATUSES` and `VALID_TICKET_STATES` as specified in `## Boundary contract`.
  - Add `StateDB.set_revision_review_status(*, ticket_id, rev, review_status, request_id=None)` using `_mutation("ticket.revision_status", request_id)`: validates `review_status in VALID_REVIEW_STATUSES` (`ValueError` otherwise), checks the ticket and `(ticket_id, rev)` revision exist (`UnknownTicketError` otherwise), updates `ticket_revisions SET review_status=? WHERE ticket_id=? AND rev=?`, and returns `{"ticket_id", "project_id", "rev", "review_status"}`.
  - Add `StateDB.set_ticket_state(*, ticket_id, state, request_id=None)` using `_mutation("ticket.set_state", request_id)`: validates `state in VALID_TICKET_STATES` (`ValueError` otherwise), checks the ticket exists (`UnknownTicketError` otherwise), updates `tickets SET state=?, updated_at=? WHERE ticket_id=?`, and returns `{"ticket_id", "project_id", "state"}`.
  - Nothing else changes in `clutch/statedb.py`.
- `clutch/pipeline.py`:
  - Add optional keyword parameter `state: str | None = None` to `author_and_review`, passing `state=state or draft.frontmatter.state` to `db.upsert_ticket(...)`.
  - Add `execute_fileless_ticket(*, db: StateDB, git: Git, exec_: ProcessExec, worktrees_root, ticket_id, implement_fn, code_review_fn, diagnose_fn=None, rework_fn=None, evidence: EvidenceStore | None = None, env: Mapping[str, str] | None = None, max_attempts=2) -> PipelineOutcome`: loads `ticket` and current `revision` from `db`, checks `verdict = revision["review_status"]` (returning `PipelineOutcome(ticket_id=ticket_id, stem=ticket["stem"], state=verdict, attempts=0)` when `verdict in ("snag", "rma")`, raising `PipelineError("Revision must be approved before execution")` when `verdict != "approve"`), and runs the existing Implement -> Check -> Review -> Diagnose/Rework -> Squash-Merge / `already_satisfied` loop.
  - Have `run_fileless_ticket` call `author_and_review(...)` and then delegate to `execute_fileless_ticket(...)`.
  - Never name `dev.py` in `clutch/pipeline.py`, and keep unit coverage >= 90%. Nothing else changes in `clutch/pipeline.py`.
- Create `clutch/unified_serve.py` (never naming `dev.py` anywhere in code or docstrings; all I/O flows through injected `StateDB`, `Git`, `ProcessExec`, and `EvidenceStore` seams so unit fakes cover >= 90% satisfying `[coverage] default = 90` in `test-gate.toml` with no `test-gate.toml` edit):
  - Constants and strict Pydantic v2 models (`ConfigDict(extra="forbid", frozen=True)`):
    - `SETTLED_STATES = frozenset({"merged", "already_satisfied"})`
    - `QueueItem(queue: Literal["impromptu", "roadmap"], row_id: int, project_id: str, project_slug: str, stem: str, priority: str, depends_on: tuple[str, ...] = (), runs_before: tuple[str, ...] = (), milestone: str | None = None, content: str = "", target_paths: tuple[str, ...] = ())`
    - `DispatchCandidate(ticket_id: str, project_id: str, project_slug: str, stem: str, queue: Literal["impromptu", "roadmap"], tier: int, priority: str, row_id: int, fence: tuple[str, ...] = (), runs_before: tuple[str, ...] = ())`
    - `ServeStepSummary(authored: list[str] = [], refreshed: list[str] = [], dispatched: list[str] = [], completed: list[PipelineOutcome] = [], author_ahead_effective: int = 3, drift_backoff: bool = False)`
  - Pure scheduling and staleness helpers:
    - `normalize_ref(project_slug: str, ref: str) -> tuple[str, str]`: splits `"other:stem"` into `("other", "stem")` and maps bare `"stem"` to `(project_slug, "stem")`.
    - `extract_target_paths(content: str) -> list[str]`: extracts distinct candidate repo-relative paths from backticked spans or whitespace-delimited tokens containing `/` (or known file extensions like `.py`, `.md`, `.toml`, `.yaml`, `.json`, `.ts`, `.js`, `.css`, `.html`), stripping trailing punctuation and `::...`/`#...` selectors.
    - `context_paths(entries: Sequence[str]) -> list[str]`: strips `::...` and `#...` selectors from each `Context` entry, returning distinct file paths in order.
    - `paths_overlap(paths_a: Sequence[str], paths_b: Sequence[str], shared_paths: Sequence[str] = ()) -> bool`: returns `True` iff any `x in paths_a` and `y in paths_b` satisfy `in_fence(x, [y])` or `in_fence(y, [x])` and the deeper path is not in `shared_paths` (`not in_fence(deeper, shared_paths)`).
    - `revision_touched_by_diff(revision: Mapping[str, Any], changed_files: Sequence[str]) -> bool`: returns `True` iff any path in `changed_files` overlaps (`in_fence`) `revision["fence"]` or `context_paths(revision["spec"].get("context", ()))`.
    - `current_milestone(roadmap_rows: Sequence[Mapping[str, Any]]) -> str | None`: returns the `milestone` of the first unsettled (`state not in SETTLED_STATES`) row in `row_id` order, or `None` when all rows are settled.
    - `row_chain_length(key: tuple[str, str], unsettled: Mapping[tuple[str, str], Mapping[str, Any]]) -> int`: counts distinct unsettled rows waiting behind `key` via `depends_on` or `runs_before` (normalized with `normalize_ref`).
    - `order_candidates(items: Sequence[QueueItem], unsettled_roadmap: Mapping[tuple[str, str], Mapping[str, Any]], *, tier0_keys: Collection[tuple[str, str]] = ()) -> list[QueueItem]`: assigns tier `0` when `(item.project_slug, item.stem) in tier0_keys`, `1` for `impromptu`, and `2` for `roadmap`; within each tier sorts by `(PRIORITIES.index(item.priority), -row_chain_length(...) if tier == 2 else 0, item.row_id)` and applies cycle-safe soft-edge topological ordering on `runs_before` within that tier (matching `clutch/drain.py::_soft_edges`).
    - `select_dispatch(ordered: Sequence[DispatchCandidate], flying: Sequence[DispatchCandidate], free_slots: int, shared_paths: Mapping[str, Sequence[str]] | Sequence[str] = ()) -> list[DispatchCandidate]`: iterates `ordered` in strict tier order up to `free_slots`. Maintains per-project `occupied` fences seeded from `flying`. When a candidate's fence overlaps any fence in `occupied[candidate.project_id]` (outside that project's `shared_paths`): if `candidate.tier <= 1`, appends `candidate` to `occupied[candidate.project_id]` as a waiter barrier so lower-tier backfill never contends with waiting Tier 0/1 fences, and skips it; if `candidate.tier >= 2`, skips it. Otherwise selects `candidate` and adds it to `occupied[candidate.project_id]`.
  - Async `UnifiedServe` class:
    - Constructor takes keyword-only `db: StateDB`, `git: Git`, `exec_: ProcessExec`, `worktrees_root: Path`, `author_fn`, `req_review_fn`, `implement_fn`, `code_review_fn`, optional `diagnose_fn=None`, `rework_fn=None`, `refresh_rework_fn=None`, `evidence: EvidenceStore | None = None`, `env: Mapping[str, str] | None = None`, `max_runs: int = 2`, `author_ahead: int = 3`, `shared_paths: Mapping[str, Sequence[str]] | Sequence[str] = ()`, `tier0_fn: Callable[[], Collection[tuple[str, str]]] = lambda: ()`, `target_paths_fn: Callable[[Mapping[str, Any]], Sequence[str]] | None = None`, `max_attempts: int = 2`, `poll_interval: float = 0.05`.
    - `refresh_rework_fn` contract when supplied: `async def refresh_rework_fn(*, project: dict, ticket: dict, revision: dict, base_sha: str, findings: list[dict]) -> ReworkResult`.
    - `effective_author_ahead` property: `min(self.author_ahead, 2)` when `self.drift_backoff` is `True`, else `self.author_ahead`.
    - `mark_stale_revisions(project_id: str) -> list[str]`: reads `head_sha = await git.rev_parse(repo, project["default_branch"])`, checks every confirmed-unrun ticket in `project_id` (not in `self.flying`, `state == "confirmed"`, `review_status == "approve"`, `revision["base_sha"] != head_sha`), computes `changed = await git.diff_names(repo, revision["base_sha"], head_sha)`, marks `needs_refresh` via `db.set_revision_review_status(...)` whenever `revision_touched_by_diff(revision, changed)` is `True` (leaving untouched revisions `approve` with their original `base_sha`, relying on `merge_squash` rebase), and returns marked `ticket_id`s.
    - `refresh_revision(ticket_id: str) -> bool`: loads `ticket`, `revision`, and `project`, reads `head_sha = await git.rev_parse(repo, project["default_branch"])`. If `revision["review_status"] == "approve"` and `revision["base_sha"] != head_sha`, checks `revision_touched_by_diff`: when untouched, keeps `review_status == "approve"` and the existing `base_sha` unchanged and returns `True` immediately without calling `req_review_fn`; when touched, marks `needs_refresh` via `db.set_revision_review_status(...)`. When `review_status == "needs_refresh"`:
      - Re-lints `text = revision["spec"]["markdown"]` via `tickets.lint_memory` against `repo`; if clean, calls `req_result = await req_review_fn(project=project, stem=ticket["stem"], base_sha=head_sha, ticket_text=text)`.
      - If lint fails or `req_result.verdict != "approve"`, and `refresh_rework_fn` is provided: calls `rework = await refresh_rework_fn(project=project, ticket=ticket, revision=revision, base_sha=head_sha, findings=...)`, re-lints `text = rework.ticket_text` against `repo`, and if clean calls `req_result = await req_review_fn(project=project, stem=ticket["stem"], base_sha=head_sha, ticket_text=text)`.
      - On final clean lint and `req_result.verdict == "approve"`: builds `(spec, fence, boundary)` via `pipeline.revision_spec(text, draft, findings, requisition)` and writes `rev + 1` via `db.upsert_ticket(project_id=ticket["project_id"], stem=ticket["stem"], source_kind=ticket["source_kind"], source_row_id=ticket["source_row_id"], kind=draft.frontmatter.kind, priority=draft.frontmatter.priority, state="confirmed", base_sha=head_sha, spec=spec, fence=fence, boundary=boundary, review_status="approve", expected_rev=ticket["current_rev"])` and returns `True`.
      - On any failure (lint failure without repair, non-`approve` verdict without `refresh_rework_fn`, or failed rework / re-review): leaves `current_rev` unchanged (no `upsert_ticket` call), sets `verdict = req_result.verdict if req_result and req_result.verdict in ("snag", "rma") else "snag"`, calls `db.set_revision_review_status(ticket_id=ticket_id, rev=ticket["current_rev"], review_status=verdict)` and `db.set_ticket_state(ticket_id=ticket_id, state=verdict)`, and returns `False`.
    - `author_frontier() -> list[str]`: loads active projects, unsettled `impromptu_rows`, unsettled `roadmap_rows` in `current_milestone`, and existing `tickets`. Computes `settled_keys` across `impromptu_rows`, `roadmap_rows`, and `tickets`. Counts `confirmed_unrun` tickets (`state == "confirmed"`, `review_status in ("approve", "needs_refresh")`, not in `self.flying`, project active). Authors up to `max(0, self.effective_author_ahead - len(confirmed_unrun))` eligible rows in `order_candidates` order (skipping rows that already have a ticket in `tickets`, rows in `self.failed_authors`, rows with any unsettled `depends_on`, or rows whose `target_paths` overlap any flying or confirmed-unrun ticket's fence in the same project outside `shared_paths`). Calls `pipeline.author_and_review(..., state="confirmed")`; if `PipelineError` is raised (malformed draft), records the row key in `self.failed_authors` and continues without crashing or spinning; if requisition returns `snag`/`rma`, records `db.set_ticket_state(..., state=verdict)`. Returns newly authored `ticket_id`s.
    - `step() -> ServeStepSummary`:
      1. Harvests completed `self.flying` tasks (never cancelling still-running tasks): for each completed `PipelineOutcome`, calls `mark_stale_revisions(project_id)` when `outcome.state == "merged"`, sets `self.drift_backoff = True` when `outcome.state == "premise_failed"`, and calls `db.set_ticket_state(ticket_id=outcome.ticket_id, state=outcome.state)` when `outcome.state not in SETTLED_STATES`.
      2. Calls `await self.author_frontier()`.
      3. Builds ready confirmed-unrun `DispatchCandidate`s (active project, `state == "confirmed"`, `review_status in ("approve", "needs_refresh")`, not in `self.flying`, all `depends_on` settled, roadmap rows restricted to `current_milestone`), orders them with `order_candidates`, and selects up to `max(0, self.max_runs - len(self.flying))` via `select_dispatch`.
      4. For each selected candidate: calls `await self.refresh_revision(candidate.ticket_id)`; if `False`, skips dispatch; if `True`, spawns an `asyncio.Task` running `pipeline.execute_fileless_ticket(...)` and stores it in `self.flying`.
      5. Quiescence reset: when `not self.flying`, no confirmed-unrun tickets remain, and nothing was authored or dispatched in this step, resets `self.drift_backoff = False`.
      6. Returns `ServeStepSummary`.
    - `run_until_idle(*, max_steps: int | None = None) -> list[PipelineOutcome]` and `run(stop_event: asyncio.Event) -> list[PipelineOutcome]`: loop `step()` awaiting `FIRST_COMPLETED` on `self.flying` (or `stop_event`/`poll_interval` in `run`), draining all in-flight tasks cleanly on `stop_event` with zero task cancellations.
- Create `tests/unit/test_statedb_serve_state.py` (using `tmp_path` only): tests `set_revision_review_status` and `set_ticket_state` for happy paths, `events_log` entries, `ValueError` on invalid status/state, `UnknownTicketError` on unknown ticket or revision, and idempotent `request_id` replay, covering all added lines in `clutch/statedb.py`.
- Create `tests/unit/test_unified_serve.py` (using `tmp_path` and in-memory fakes only, zero real subprocesses or sockets, covering >= 90% of `clutch/unified_serve.py` and the new lines in `clutch/pipeline.py`):
  - Pure helper tests: `normalize_ref`, `extract_target_paths`, `context_paths`, `paths_overlap` (including `shared_paths`), `revision_touched_by_diff`, `current_milestone`, `row_chain_length`, `order_candidates` (Tier 0 > Tier 1 > Tier 2, `runs_before` soft edges + cycle safety, priority `P0`–`P3`, roadmap chain length tiebreaker), and `select_dispatch` (preemption, spare-slot backfill, and Tier 1 waiter barrier blocking overlapping Tier 2 backfill).
  - `test_author_and_review_state_override_stores_confirmed`: verifies `pipeline.author_and_review(..., state="confirmed")` writes `tickets.state == "confirmed"` even when draft frontmatter has `state: draft`.
  - `author_ahead` window bound (default 3 from 5 queued rows), skipping rows with unsettled `Depends on` or target paths overlapping active/confirmed-unrun fences, malformed-draft isolation (`failed_authors`), and drift backoff (`premise_failed` reduces `effective_author_ahead` to 2 until quiescence, then restores to 3).
  - `test_non_merged_terminal_outcomes_persist_state_and_stop_redispatch`: verifies `premise_failed`, `incomplete`, and `escalated` outcomes persist `tickets.state` via `db.set_ticket_state` (never leaving `tickets.state == "confirmed"`) and are not re-dispatched on subsequent `step()` calls.
  - Pre-dispatch stale revision refresh: upstream merge touching `Context` or `Scope fence` marks revision `needs_refresh`, incremental `req_review_fn` approves -> `rev` increments `1 -> 2` pinned to new `base_sha` with `state="confirmed"` before `Implement`; `test_unrelated_upstream_merge_keeps_base_sha_and_skips_refresh` verifies an unrelated upstream merge keeps `review_status == "approve"` and the original `base_sha` with zero `req_review_fn` calls; lint/review failure invokes `refresh_rework_fn` to repair and approve; unrepairable refresh leaves `current_rev` unchanged, sets revision and ticket to `snag`/`rma`, and never calls `implement_fn`.
  - Tier 1 (`impromptu`) over Tier 2 (`roadmap`) preemption with zero mid-stage kills: while a roadmap ticket is paused inside `implement_fn` via an `asyncio.Event`, an `impromptu` row is inserted; the running roadmap task is NOT cancelled and completes normally, while the `impromptu` row authors and dispatches ahead of remaining queued roadmap rows; spare-slot backfill dispatches a disjoint roadmap ticket when a queued `impromptu` row waits on an in-flight `impromptu` fence, while blocking a roadmap ticket that overlaps the waiting `impromptu` fence.
  - `test_execute_fileless_ticket_already_satisfied_and_review_guards`: verifies `pipeline.execute_fileless_ticket` settles `already_satisfied` on a green Check with an empty diff (no Review or `merge_squash`, `merged_sha is None`), returns `PipelineOutcome(state=verdict, attempts=0)` for `snag`/`rma`, and raises `PipelineError` for `pending` or `needs_refresh`.
  - `run(stop_event)` clean drain of in-flight tasks without cancellation.
- Create `tests/integration/test_unified_serve_e2e.py` (using `tmp_path`, never `/tmp`):
  - Initializes a real target git repo under `tmp_path` with zero Clutch files and a real `StateDB`, registers the project, seeds 2 roadmap rows (one touching `a.py`, one touching `b.py` with `Context: a.py`), and runs `UnifiedServe`:
    1. Inside `implement_fn`, asserts zero `tickets/` files exist in each worktree.
    2. While roadmap row 1 is paused mid-`Implement` (via an `asyncio.Event`), inserts an `impromptu` row targeting `c.py`; verifies roadmap row 1 finishes and squash-merges untouched (zero mid-stage kill), and the `impromptu` row authors and merges ahead of roadmap row 2.
    3. Verifies that after roadmap row 1 merges changes to `a.py`, already-authored roadmap row 2 (whose `Context` names `a.py`) is automatically marked `needs_refresh`, refreshed against the new `HEAD` (`rev` 1 -> 2 with updated `base_sha`), and then executed and squash-merged cleanly on `main`.
    4. Asserts target `main` has 3 clean squash-merge commits, zero `tickets/` files, clean `git status --porcelain`, and all rows marked `merged` in `StateDB`.
- `tests/integration/conftest.py`:
  - Add `"test_unified_serve_e2e.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).

Out:
- Per-project `MergeQueue`, per-project `host_command_lock`, concurrent 2+ project execution tests, and `clutch self upgrade` (covered by `docs/roadmap.md` row 241 `multi-project-parallel-dispatch-merge`).
- Cross-project `clutch_roadmap_fold`, MCP `InitializeResult.instructions`, and dashboard UI updates (covered by `docs/roadmap.md` rows 242–244).
- Wiring `clutch/unified_serve.py` into CLI `clutch engine serve` or retiring legacy `clutch/serve.py` (legacy `clutch/serve.py` and `clutch/__main__.py` stay untouched).
- Exposing `set_revision_review_status` or `set_ticket_state` over `clutch/service.py` RPC or `clutch/mcp.py`.
- Modifying `test-gate.toml`, `tests/unit/test_fileless_pipeline.py`, `tests/integration/test_disk_io_skip_list.py`, `tests/integration/test_engine_text_verbs.py`, or any of the 7 hot test files.

## Scope fence
- clutch/unified_serve.py
- clutch/pipeline.py
- clutch/statedb.py
- tests/unit/test_unified_serve.py
- tests/unit/test_statedb_serve_state.py
- tests/integration/test_unified_serve_e2e.py
- tests/integration/conftest.py

## Acceptance criteria
1. The two new methods `StateDB.set_revision_review_status` and `StateDB.set_ticket_state` persist valid updates and `events_log` entries, reject values outside `VALID_REVIEW_STATUSES` / `VALID_TICKET_STATES` with `ValueError`, reject unknown tickets or revisions with `UnknownTicketError`, and replay idempotently on `request_id` (existing `upsert_ticket` behavior is unchanged), checked by `./dev.py test tests/unit/test_statedb_serve_state.py`.
2. `clutch/unified_serve.py` enforces strict Tier 0 -> Tier 1 (`impromptu`) -> Tier 2 (`roadmap`, current milestone) ordering with `Depends on` gating and `Runs before` / priority / chain-length ordering, bounds confirmed-unrun authoring to `author_ahead` (default `3`, not authoring all queued rows at once) while skipping rows whose target paths overlap active or confirmed-unrun fences, backs off `effective_author_ahead` to `2` after a `premise_failed` outcome and restores `3` only at quiescence, persists non-merged terminal outcomes (`premise_failed`, `incomplete`, `escalated`) via `db.set_ticket_state` so they are never re-dispatched, and stores authored queue tickets as `confirmed` via `pipeline.author_and_review(..., state="confirmed")` (also covering `execute_fileless_ticket`'s `already_satisfied` path and review-status guards), checked by `./dev.py test tests/unit/test_unified_serve.py`.
3. Upstream merges touching an already-authored unrun ticket's `Context` or `Scope fence` mark its revision `needs_refresh` (while unrelated-file merges keep `review_status == "approve"` and the original `base_sha` with zero `req_review_fn` calls, relying on `merge_squash` rebase); before dispatching `Implement`, `UnifiedServe` runs incremental `req_review_fn` (and `refresh_rework_fn` when lint or review fails) against new `HEAD` to advance `rev` pinned to the new `base_sha` with `state="confirmed"`, or leaves `current_rev` unchanged and marks revision and ticket `snag`/`rma` without dispatching `Implement` when refresh fails, checked by `./dev.py test tests/unit/test_unified_serve.py`.
4. Adding an `impromptu` row while a `roadmap` ticket is mid-`Implement` never cancels or kills the running task (it finishes normally), preempts unstarted `roadmap` rows at the next authoring and dispatch boundary, and backfills spare `max_runs` slots with a ready Tier 2 ticket only when its fence overlaps neither any running ticket nor any waiting Tier 0/1 ticket (blocking overlapping Tier 2 backfill), checked by `./dev.py test tests/unit/test_unified_serve.py`.
5. Unit coverage of `clutch/unified_serve.py` and `clutch/pipeline.py` under in-memory fakes is at least 90% (satisfying `[coverage] default = 90` in `test-gate.toml` with no `test-gate.toml` edit, while `tests/unit/test_statedb_serve_state.py` covers all new lines in `clutch/statedb.py` and repo-wide `clutch coverage gate` enforces all files during Check), and standing pin `tests/integration/test_engine_text_verbs.py` passes unchanged, checked by `./dev.py test tests/unit/test_unified_serve.py tests/unit/test_fileless_pipeline.py --cov=clutch.unified_serve --cov=clutch.pipeline --cov-branch --cov-fail-under=90` and `./dev.py test tests/integration/test_engine_text_verbs.py`.
6. Over a real git repository with zero Clutch files and a real `StateDB` under `tmp_path`, `UnifiedServe` runs worktrees with zero `tickets/` files, completes an in-flight roadmap ticket without mid-stage cancellation when an `impromptu` row arrives, preempts queued roadmap work with the `impromptu` row, detects and refreshes (`rev` 1 -> 2 at updated `base_sha`) a stale confirmed-unrun roadmap ticket whose `Context` was modified by the upstream merge, lands 3 clean squash-merge commits with zero `tickets/` files and clean `git status`, and standing pin `tests/integration/test_disk_io_skip_list.py` passes unchanged, checked by `./dev.py test tests/integration/test_unified_serve_e2e.py tests/integration/test_disk_io_skip_list.py`.

## Verification
```
./dev.py test tests/unit/test_statedb_serve_state.py
./dev.py test tests/unit/test_unified_serve.py tests/unit/test_fileless_pipeline.py --cov=clutch.unified_serve --cov=clutch.pipeline --cov-branch --cov-fail-under=90
./dev.py test tests/integration/test_unified_serve_e2e.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- An `impromptu` arrival cancels or kills an in-flight stage task instead of letting it finish.
- `UnifiedServe` authors more than `author_ahead` confirmed-unrun tickets ahead (or more than `2` while `drift_backoff` is active), or fails to restore `author_ahead` after quiescence.
- A spare-slot Tier 2 backfill dispatches a roadmap ticket whose fence overlaps a running ticket or a waiting Tier 0/1 ticket.
- An upstream merge touching a confirmed-unrun ticket's `Context` or `Scope fence` dispatches `Implement` on the stale revision without marking `needs_refresh` and refreshing against the new `HEAD`, or an unrelated merge triggers an unnecessary refresh.
- A non-merged terminal outcome (`premise_failed`, `incomplete`, `escalated`, `snag`, `rma`) leaves `tickets.state == "confirmed"` and causes infinite re-dispatch.
- Any `tickets/` file is created in the target repo or worktree, or `clutch/unified_serve.py` / `clutch/pipeline.py` mentions `dev.py` or fails the default 90% unit coverage floor in `test-gate.toml`.
- Any test in `tests/unit/test_unified_serve.py` or `tests/unit/test_statedb_serve_state.py` spawns a real subprocess, opens a real socket, or reads/writes outside `tmp_path`, or any integration test writes under `/tmp`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m
