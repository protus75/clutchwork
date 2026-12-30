---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- fileless-ticket-handoff-pipeline-store

## Context
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#3.8
- docs/workspace-mcp-plan.md#4.
- clutch/tickets.py::lint_memory
- clutch/tickets.py::lint_findings
- clutch/tickets.py::in_fence
- clutch/tickets.py::render_context
- clutch/tickets.py::Ticket
- clutch/tickets.py::Frontmatter
- clutch/statedb.py::StateDB
- clutch/statedb.py::RevisionConflictError
- clutch/stages.py::run_stages
- clutch/service.py::ServiceDispatcher
- clutch/service.py::ServiceClient
- clutch/mcp.py::ClutchMCPServer
- clutch/mcp.py::WorkerHandoff
- clutch/evidence/store.py::EvidenceStore
- clutch/git.py::Git
- clutch/git.py::RebaseRefused
- clutch/providers.py::ENGINE_ENV_VARS
- test-gate.toml
- tests/integration/conftest.py::REAL_IO_TESTS

## Goal / Why
Deliver the fileless stage execution and single-squash-merge pipeline (`clutch/pipeline.py`) completing Phase 3 of `docs/workspace-mcp-plan.md` (`docs/roadmap.md` row 238, part 2 of 2, building on `fileless-ticket-handoff-pipeline-store`): run pure in-memory Author and Requisition Review writing `ticket_revisions` to DuckDB, execute Implement in a clean worktree with zero Clutch files via `clutch_worker_handoff`, run memory-backed Check, Review, Diagnose, and Rework recording `stage_handoffs` in DuckDB (with raw blobs in `EvidenceStore`), and land a single clean squash-merge commit with trailers on the target repository's `main`.

Today `clutch/stages.py` and `clutch/merge.py` still depend on on-disk `tickets/<stem>/` files and `lift` commits on `main`, which `serve` continues to use until row 239 (`retire-host-core-and-file-intake`). Adding `clutch/pipeline.py` as a clean, testable, 90%-covered module proves the entire fileless Phase 3 lifecycle end-to-end against external target repos with zero Clutch files while keeping existing v1 paths green.

## Boundary contract
### Fileless stage execution and squash-merge pipeline (`clutch/pipeline.py`)
- disposition: create
- owner: clutch/pipeline.py
- consumers: Phase 4 unified `serve` scheduler (`docs/roadmap.md` rows 240–241), unit tests, and E2E integration tests
- closest existing: `clutch/stages.py` and `clutch/merge.py` (coupled to on-disk `tickets/<stem>/`, outbox `lift` commits, `CommitLock`, and per-repo `config.yaml`)
- earning reason: Orchestration boundary for the fileless multi-project DuckDB pipeline (`Author -> Requisition Review -> Implement -> Check -> Review -> Diagnose/Rework -> Squash-Merge`) operating over `StateDB`, `EvidenceStore`, and `Git` with zero target-repo `tickets/` files, keeping legacy v1 `stages.py` untouched while `serve` runs on `main` prior to row 239.
- observable change: Create `clutch/pipeline.py` with `PipelineError`, Pydantic v2 result models (`RequisitionResult`, `WorkerHandoffPayload`, `ReviewResult`, `DiagnosisResult`, `ReworkResult`, `PipelineOutcome`), helpers (`worktree_dir`, `branch_name`, `squash_commit_message`, `target_env`, `check_fence_files`, `revision_spec`), and async stage functions (`author_and_review`, `run_implement`, `run_check`, `run_review`, `run_diagnose`, `run_rework`, `merge_squash`, `settle_already_satisfied`, `run_fileless_ticket`) whose injected callbacks and persisted revision JSON follow the layouts in `## Scope in / Scope out`.
- compatibility: Purely additive module; existing v1 `clutch/stages.py`, `clutch/merge.py`, and `clutch/mergequeue.py` remain untouched.
- acceptance: In-memory authoring and requisition review write `ticket_revisions` with the defined `spec`/`fence`/`boundary` layout without touching the target repo, and a malformed draft raises `PipelineError` writing nothing; clean worktrees contain zero Clutch files and clean up leftover worktrees/branches before creation; `run_implement` renders `Context` from the worktree at `base_sha` and accepts handoffs submitted via `clutch_worker_handoff` (callback returns `None`) or returned structurally; `run_check` enforces the revision fence with zero `tickets/` exemptions and runs project `check_profile` commands with `ENGINE_ENV_VARS` stripped; `run_review`, `run_diagnose`, and `run_rework` persist all artifacts to `stage_handoffs` and raw blobs to `EvidenceStore` (with `run_rework` enforcing `expected_rev` optimistic concurrency and never advancing `current_rev` for revised text that fails lint); `merge_squash` translates `RebaseRefused` to `PipelineError`, lands exactly 1 squash commit with `Clutch-Ticket`, optional `Clutch-Row`, and `Clutch-Reviewed-Sha` trailers, and leaves target `main` clean with zero `tickets/` files; an `already_satisfied` handoff proven by a green Check on an empty diff settles via `settle_already_satisfied` with no Review and no squash merge, removing the worktree and `clutch/<stem>` branch and returning `PipelineOutcome(state="already_satisfied", merged_sha=None)`.
- tests: `tests/unit/test_fileless_pipeline.py`, `tests/integration/test_fileless_pipeline_e2e.py`
- post-merge source of truth: `clutch/pipeline.py`

### No-op ticket settlement (`clutch/statedb.py::StateDB.mark_ticket_already_satisfied`)
- disposition: extend
- owner: clutch/statedb.py
- consumers: `clutch/pipeline.py::settle_already_satisfied`, unit tests
- closest existing: `clutch/statedb.py::StateDB.mark_ticket_merged` (requires a non-blank `merged_sha`, so it cannot record a no-op settlement)
- earning reason: `already_satisfied` is a settled terminal state (`clutch/status.py::SETTLED`, `clutch/stages.py::run_stages`) with no merge SHA; no existing `StateDB` method records it for the ticket and its source row.
- observable change: Add `StateDB.mark_ticket_already_satisfied(*, ticket_id, request_id=None)` using `_mutation("ticket.mark_already_satisfied", request_id)`: raises `UnknownTicketError` for an unknown ticket, sets `tickets.state='already_satisfied'`, and when `source_kind in ("impromptu", "roadmap")` and `source_row_id is not None` sets that row's `state='already_satisfied'` leaving `merged_sha` NULL; response carries `ticket_id`, `project_id`, `state="already_satisfied"`.
- compatibility: Additive method; `mark_ticket_merged` and every existing `StateDB` method and schema remain unchanged.
- acceptance: The ticket and its impromptu or roadmap source row read back `state == "already_satisfied"` with `merged_sha` NULL; idempotent replay with the same `request_id` returns the first response.
- tests: `tests/unit/test_statedb_already_satisfied.py`
- post-merge source of truth: `clutch/statedb.py`

### Real-I/O integration test allowlist (`tests/integration/conftest.py::REAL_IO_TESTS`)
- disposition: extend
- owner: tests/integration/conftest.py
- consumers: `tests/integration/conftest.py` I/O guard hooks and `tests/integration/test_disk_io_skip_list.py`
- observable change: Add `"test_fileless_pipeline_e2e.py"` to `REAL_IO_TESTS` in `tests/integration/conftest.py`.
- compatibility: All existing `REAL_IO_TESTS` entries and I/O guard enforcement remain unchanged.
- acceptance: `tests/integration/test_fileless_pipeline_e2e.py` runs real git worktrees, rebase, squash-merge, `EvidenceStore`, and Unix-socket `StateService` under `tmp_path`, and `tests/integration/test_disk_io_skip_list.py` passes unchanged.
- tests: `tests/integration/test_fileless_pipeline_e2e.py`, `tests/integration/test_disk_io_skip_list.py`
- post-merge source of truth: `clutch/pipeline.py`, `tests/integration/conftest.py`

## Scope in / Scope out
In:
- Create `clutch/pipeline.py` (never naming `dev.py` anywhere in code or docstrings; all I/O flows through injected `StateDB`, `Git`, `ProcessExec`, and `EvidenceStore` seams so unit fakes in `tests/unit/test_fileless_pipeline.py` cover all branches and satisfy the existing `[coverage] default = 90` floor in `test-gate.toml` with no `test-gate.toml` edit needed):
  - Define `PipelineError(Exception)` (carrying an optional `findings: list[dict[str, Any]]` attribute) and strict Pydantic v2 models (`ConfigDict(extra="forbid", frozen=True)`):
    - `RequisitionResult(verdict: Literal["approve", "snag", "rma"], summary: str, findings: list[dict[str, Any]] = [], provider: str | None = None, model: str | None = None, raw_output: bytes = b"")`
    - `WorkerHandoffPayload(outcome: Literal["ok", "already_satisfied", "premise_failed", "incomplete"], summary: str, rejected_simpler_approach: str, verification_ran: list[str] = [], findings: list[dict[str, Any]] = [], second_problems: list[str] = [], raw_output: bytes = b"")`
    - `ReviewResult(verdict: Literal["approve", "snag", "rma"], summary: str, findings: list[dict[str, Any]] = [], provider: str | None = None, model: str | None = None, raw_output: bytes = b"")`
    - `DiagnosisResult(root_cause: str, action: Literal["rework", "retry", "escalate"], summary: str, lessons: list[str] = [], raw_output: bytes = b"")`
    - `ReworkResult(ticket_text: str, summary: str, raw_output: bytes = b"")`
    - `PipelineOutcome(ticket_id: str, stem: str, state: Literal["merged", "already_satisfied", "snag", "rma", "escalated", "premise_failed", "incomplete"], attempts: int, merged_sha: str | None = None, summary: str = "")`
  - Injected callback contract. Every callback is an `async def` taking keyword-only arguments exactly as listed; tests drive each with fakes using these exact signatures, and a callback returning the wrong type raises `PipelineError`:
    - `author_fn(*, project: dict, stem: str, base_sha: str, source_kind: str, source_row_id: int | None, sibling_stems: list[str]) -> str`: returns complete ticket Markdown (frontmatter plus body).
    - `review_fn` / `req_review_fn(*, project: dict, stem: str, base_sha: str, ticket_text: str) -> RequisitionResult`.
    - `implement_fn(*, ticket: dict, revision: dict, attempt_no: int, worktree: Path, branch: str, context: list[str], lessons: list[str]) -> WorkerHandoffPayload | None`: returns `None` only after submitting its run record via `clutch_worker_handoff` / `worker.handoff`; when it returns `None` and no `"run_record"` handoff exists for `(ticket_id, attempt_no)`, `run_implement` raises `PipelineError`.
    - `code_review_fn` (passed to `run_review` as `review_fn`) `(*, ticket: dict, revision: dict, run_record: dict, checks: dict, diff: str, branch_sha: str) -> ReviewResult`.
    - `diagnose_fn(*, ticket: dict, revision: dict, handoffs: list[dict], worktree: Path, branch_sha: str) -> DiagnosisResult`.
    - `rework_fn(*, ticket: dict, revision: dict, handoffs: list[dict], diagnosis: dict, worktree: Path, branch_sha: str) -> ReworkResult`.
  - Revision storage layout written by `author_and_review` and `run_rework` through `db.upsert_ticket(...)`, built by the pure helper `revision_spec(text: str, ticket: Ticket, findings: Sequence[Finding], requisition: Mapping[str, Any] | None) -> tuple[dict, list[str], dict]` returning `(spec, fence, boundary)`:
    - `spec`: `{"markdown": <full ticket text>, "goal": <Goal / Why section>, "depends": list(ticket.depends), "runs_before": list(ticket.runs_before), "context": list(ticket.context), "on_demand": list(ticket.on_demand), "verification": [list(argv) for argv in ticket.verification], "lint_findings": [finding dicts], "requisition": {"verdict", "summary", "findings", "provider", "model", "evidence_ref"} or null}`.
    - `fence`: `list(ticket.scope_fence)`.
    - `boundary`: `{"markdown": <Boundary contract section text>}`.
    - `kind` and `priority` passed to `upsert_ticket` come from `ticket.frontmatter`; `evidence_ref` is the `EvidenceStore.put_blob(raw_output)` reference, or null when no `evidence` is supplied.
    - Every `db.record_handoff(...)` call by the pipeline passes `rung="default"` and `rev=ticket["current_rev"]`, and payloads that carry raw output store its `evidence_ref` the same way.
  - Pure helpers:
    - `worktree_dir(worktrees_root: Path, project_slug: str, stem: str) -> Path`: returns `worktrees_root / project_slug / stem`.
    - `branch_name(stem: str) -> str`: returns `f"clutch/{stem}"`, used consistently by `run_implement`, `merge_squash`, and `settle_already_satisfied` when creating, rebasing, squash-merging, and deleting the ticket branch.
    - `squash_commit_message(project_slug: str, stem: str, goal: str, reviewed_sha: str, *, source_kind: str | None = None, source_row_id: int | None = None) -> str`: formats `clutch(<project_slug>:<stem>): <first non-blank goal line>\n\nClutch-Ticket: <project_slug>:<stem>\n` plus `Clutch-Row: <source_kind>#<source_row_id>\n` when `source_kind in ("impromptu", "roadmap")` and `source_row_id is not None`, plus `Clutch-Reviewed-Sha: <reviewed_sha>\n`.
    - `target_env(base_env: Mapping[str, str], check_profile: Mapping[str, Any]) -> dict[str, str]`: strips `ENGINE_ENV_VARS` (`VIRTUAL_ENV`, `PYTHONPATH`) from `base_env` and overlays `check_profile.get("env", {})`.
    - `check_fence_files(changed_files: Sequence[str], fence: Sequence[str]) -> list[dict[str, Any]]`: returns finding dicts for any path starting with `tickets/` (zero `tickets/` exemptions) and any path outside `in_fence(path, fence)`.
  - Async stage functions (taking `db: StateDB`, `git: Git`, `exec_: ProcessExec`, optional `evidence: EvidenceStore | None = None`, optional `env: Mapping[str, str] | None = None`):
    - `author_and_review(*, db, git, project_id, stem, source_kind="impromptu", source_row_id=None, author_fn, review_fn, evidence=None) -> dict`: resolves `project` and `base_sha = await git.rev_parse(repo, project["default_branch"])`, gathers `known_stems` and the `(depends, runs_before)` graphs from `db.list_tickets(project_id=project_id)` + `db.get_ticket_revision(...)` `spec["depends"]` / `spec["runs_before"]` without reading `repo / "tickets"`, calls `author_fn`, and lints with `tickets.lint_memory(stem, text, repo, known_stems=..., graphs=...)`. Malformed draft (`lint_memory` returns `(None, findings)`): raise `PipelineError(findings=...)`, call no `review_fn`, and write no ticket or revision (no kind or priority is invented). Parseable draft with lint findings: `upsert_ticket` with `review_status="snag"`, `spec["requisition"] = null`, without calling `review_fn`. Clean draft: call `review_fn`, store `raw_output` via `evidence.put_blob(...)` when provided, and `upsert_ticket` with `review_status` equal to the requisition verdict. Returns the `upsert_ticket` response.
    - `run_implement(*, db, git, worktrees_root, ticket_id, attempt_no, implement_fn, evidence=None) -> dict`: loads ticket, current revision, project, and prior `"diagnosis"` handoffs (their `lessons` become `lessons`) from `StateDB`; computes `branch = branch_name(ticket["stem"])` and `worktree = worktree_dir(worktrees_root, project["slug"], ticket["stem"])`; cleanly removes any leftover worktree (`git.worktree_remove(repo, worktree)`) and leftover branch (`git.branch_delete(repo, branch)`) before creating `worktree` at `revision["base_sha"]` via `git.worktree_add(repo, worktree, branch, revision["base_sha"])`; renders `Context` slices via `tickets.render_context(worktree, entry)` for each `revision["spec"]["context"]` entry, reading exclusively from `worktree` at `base_sha` (never reading or writing files in the target repo checkout); calls `implement_fn`; reads `branch_sha = await git.rev_parse(worktree, "HEAD")`; on a `None` return reuses the `"run_record"` handoff recorded via `clutch_worker_handoff` (raising `PipelineError` if absent), otherwise stores `raw_output` in `evidence` (when provided) and writes `"run_record"` via `db.record_handoff(...)`.
    - `run_check(*, db, git, exec_, ticket_id, attempt_no, worktree, env=None) -> dict`: computes `branch_sha` and `changed_files = await git.diff_names(worktree, revision["base_sha"], "HEAD")`; runs `check_fence_files(changed_files, revision["fence"])`; when the `"run_record"` outcome is `already_satisfied` and `changed_files` is non-empty, adds a finding (an `already_satisfied` claim commits nothing; reply `ok` for a branch with changes) and fails, matching `clutch/stages.py`; executes `check_profile` commands (`test_argv` when non-empty and each entry in `gate_argv`) via `exec_.run` with `target_env`; persists `"checks"` payload (`passed`, `branch_sha`, `changed_files`, `fence_findings`, `commands`) in `stage_handoffs`.
    - `run_review(*, db, git, ticket_id, attempt_no, worktree, review_fn, evidence=None) -> dict`: loads revision, `"run_record"`, `"checks"`, and `git.diff(worktree, revision["base_sha"], "HEAD")`; calls `review_fn`; stores `raw_output` in `evidence` when provided; persists `"review"` payload (`verdict`, `reviewed_sha=branch_sha`, `summary`, `findings`, `provider`, `model`, `evidence_ref`) in `stage_handoffs`.
    - `run_diagnose(*, db, ticket_id, attempt_no, worktree, branch_sha, diagnose_fn, evidence=None) -> dict`: reads all `stage_handoffs` for `(ticket_id, attempt_no)`, calls `diagnose_fn`, stores `raw_output` in `evidence` when provided, and persists `"diagnosis"` (`root_cause`, `action`, `summary`, `lessons`, `evidence_ref`) in `stage_handoffs`.
    - `run_rework(*, db, git, ticket_id, attempt_no, worktree, branch_sha, rework_fn, evidence=None) -> dict`: reads current revision and `stage_handoffs`, calls `rework_fn`, stores `raw_output` in `evidence` when provided, and validates revised `ticket_text` via `tickets.lint_memory`. Valid text: writes `rev + 1` via `db.upsert_ticket(..., spec/fence/boundary from revision_spec, base_sha=revision["base_sha"], expected_rev=ticket["current_rev"])` (propagating `RevisionConflictError` if `expected_rev` is stale), then persists `"rework"` with `status="ok"` and payload `{"valid": true, "rev": <new rev>, "summary", "lint_findings": [], "evidence_ref"}`. Invalid text (`lint_memory` returns `None` or any finding): leaves `current_rev` unchanged (no `upsert_ticket` call), persists `"rework"` with `status="snag"` and payload `{"valid": false, "rev": <unchanged rev>, "summary", "lint_findings": [finding dicts], "evidence_ref"}`, and returns that payload without raising.
    - `merge_squash(*, db, git, ticket_id, attempt_no, worktree) -> dict`: computes `branch = branch_name(ticket["stem"])`, verifies `"review"` handoff has `verdict == "approve"` and `reviewed_sha == await git.rev_parse(worktree, "HEAD")` (raising `PipelineError` on mismatch or missing approval), verifies zero `tickets/` paths in diff, rebases `worktree` onto `project["default_branch"]` (catching `RebaseRefused` and raising `PipelineError` without merging or marking merged), runs `git.merge_squash(repo, branch, squash_commit_message(...))` using `revision["spec"]["goal"]`, cleans up via `git.worktree_remove(repo, worktree)` and `git.branch_delete(repo, branch)`, and calls `db.mark_ticket_merged(ticket_id=ticket_id, merged_sha=merged_sha)`.
    - `settle_already_satisfied(*, db, git, ticket_id, attempt_no, worktree) -> dict`: verifies the `"checks"` handoff for `attempt_no` has `passed is True` and empty `changed_files` (raising `PipelineError` otherwise), cleans up via `git.worktree_remove(repo, worktree)` and `git.branch_delete(repo, branch_name(ticket["stem"]))`, and calls `db.mark_ticket_already_satisfied(ticket_id=ticket_id)`; never calls `review_fn`, `git.rebase`, or `git.merge_squash`.
    - `run_fileless_ticket(*, db, git, exec_, worktrees_root, project_id, stem, source_kind="impromptu", source_row_id=None, author_fn, req_review_fn, implement_fn, code_review_fn, diagnose_fn=None, rework_fn=None, evidence=None, env=None, max_attempts=2) -> PipelineOutcome`: runs the full Author -> Implement -> Check -> Review -> (Diagnose -> Rework -> retry) -> Squash-Merge loop. A malformed draft propagates `PipelineError` from `author_and_review`; a requisition `snag`/`rma` or lint snag returns `state="snag"`/`"rma"` without Implement. When the `"run_record"` outcome is `already_satisfied` and Check passes on an empty diff, it stops before Review, calls `settle_already_satisfied`, and returns `PipelineOutcome(state="already_satisfied", merged_sha=None)`. A `premise_failed` or `incomplete` run record returns that state. A diagnosis `action == "escalate"`, missing `diagnose_fn`/`rework_fn`, or exhausted `max_attempts` returns `state="escalated"`. A `run_rework` result with `valid == false` returns `PipelineOutcome(state="snag")` immediately and never calls `implement_fn` again.
- `clutch/statedb.py`:
  - Add `StateDB.mark_ticket_already_satisfied(*, ticket_id, request_id=None)` as specified in the Boundary contract (and nothing else in `statedb.py`).
- Create `tests/unit/test_statedb_already_satisfied.py` (using `tmp_path` only): `test_mark_ticket_already_satisfied_settles_ticket_and_impromptu_row` (ticket and `impromptu_rows` row read `state == "already_satisfied"`, `merged_sha` NULL), `test_mark_ticket_already_satisfied_settles_roadmap_row`, `test_mark_ticket_already_satisfied_unknown_ticket_raises`, and `test_mark_ticket_already_satisfied_request_id_replay`.
- Create `tests/unit/test_fileless_pipeline.py` (using only `tmp_path` and in-memory fakes for `Git`, `ProcessExec`, and `EvidenceStore`, zero real git processes or sockets, async fake callbacks with the exact keyword signatures above, covering all branches of `clutch/pipeline.py` to >= 90%):
  - `squash_commit_message` with/without `source_row_id`, `branch_name` formatting `clutch/<stem>`, `target_env` stripping `VIRTUAL_ENV`/`PYTHONPATH` and applying profile env overrides, `check_fence_files` rejecting both out-of-fence paths and `tickets/` paths, and `revision_spec` producing the `spec`/`fence`/`boundary` layout above.
  - `author_and_review`: valid ticket approved and stored in `ticket_revisions` (asserting `spec` keys, `fence`, `boundary`, and `requisition.evidence_ref`) + `EvidenceStore`; `test_author_and_review_parseable_lint_failure_stores_snag` (frontmatter `kind`/`priority` used, `review_fn` not called); `test_author_and_review_malformed_draft_raises_and_writes_nothing` (`PipelineError` with findings, no ticket row, `review_fn` not called).
  - `run_implement`: clean worktree creation at `base_sha` with `tickets.render_context` reading from `worktree`, prior diagnosis lessons forwarded, both pre-recorded `clutch_worker_handoff` reuse (`implement_fn` returns `None`) and direct `WorkerHandoffPayload` recording, `test_run_implement_none_without_handoff_raises`, plus `test_run_implement_cleans_leftover_worktree_and_branch` verifying leftover worktree and `clutch/<stem>` branch removal before `worktree_add`.
  - `run_check`: passes on in-fence changes + passing `check_profile` commands; fails on out-of-fence or `tickets/` paths, failing command exit code, or an `already_satisfied` claim with a non-empty diff (`test_run_check_already_satisfied_with_diff_fails`).
  - `run_review`, `run_diagnose`, `run_rework`: failure -> diagnosis -> rework (`rev` increments 1 -> 2) -> retry -> approve -> `merge_squash` (verifying approval/SHA check, `tickets/` rejection, rebase, squash trailers, worktree/branch cleanup, and `mark_ticket_merged`), plus `test_merge_squash_rebase_refused_raises_pipeline_error` verifying `RebaseRefused` raises `PipelineError` without merging or marking merged, `test_run_rework_stale_expected_rev_raises_revision_conflict` verifying `RevisionConflictError` on stale `expected_rev`, and `test_run_rework_invalid_text_keeps_rev_and_stops_before_implement` (both malformed and parseable-with-findings revised text: `current_rev` unchanged, `"rework"` handoff `status == "snag"` with `valid` false, and `run_fileless_ticket` returns `state == "snag"` with `implement_fn` called exactly once).
  - `run_fileless_ticket`: happy path, diagnose+rework+retry-to-merge path, escalation/premise_failed/snag stop paths, and `test_run_fileless_ticket_already_satisfied_settles_without_review_or_merge` (green Check on an empty diff; worktree and `clutch/<stem>` branch removed; `review_fn` and `git.merge_squash` never called; ticket and source row state `already_satisfied`; outcome `state == "already_satisfied"` with `merged_sha is None`).
- Create `tests/integration/test_fileless_pipeline_e2e.py` (using `tmp_path`, never `/tmp`):
  - Initializes a real target git repo under `tmp_path` with zero Clutch files (no `tickets/`, no `config.yaml`, no agent rule markers), starts a real `StateService` on a short Unix socket under `tmp_path`, registers the project and adds an `impromptu` row, and creates an `EvidenceStore` under `tmp_path / "state"`.
  - Runs `run_fileless_ticket` where attempt 1's worker submits its run record via real `ClutchMCPServer` (`clutch_worker_handoff` over the Unix socket) and returns `None`, with a deliberate test failure -> Check fails -> Diagnose + Rework bumps `ticket_revisions` to `rev=2` -> attempt 2's worker fixes the code, commits in the clean worktree (asserting zero `tickets/` files exist in the worktree), submits `clutch_worker_handoff` over MCP -> Check passes -> Review approves -> `merge_squash` lands on target `main`.
  - Asserts: target `main` advanced by **exactly 1** commit with `Clutch-Ticket: <slug>:<stem>`, `Clutch-Row: impromptu#1`, and `Clutch-Reviewed-Sha: <sha>` trailers; target `main` has zero `tickets/` files and clean `git status --porcelain`; worktree and `clutch/<stem>` branch are removed; `ticket_revisions` (rev 1 and 2), `stage_handoffs` (`run_record`, `checks`, `review`, `diagnosis`, `rework`), `EvidenceStore` blobs, and `impromptu_rows` (`state == "merged"`) are all recorded and inspectable via service RPCs.
- `tests/integration/conftest.py`:
  - Add `"test_fileless_pipeline_e2e.py"` to `REAL_IO_TESTS` (and nothing else in `conftest.py`).
- Run standing pin tests `tests/integration/test_engine_text_verbs.py` and `tests/integration/test_disk_io_skip_list.py` unchanged (neither file needs any edit).

Out:
- Retiring `clutch/hostfiles.py`, `CoreDriftGate`, `tickets.intake`, `lift` commits, and `CommitLock` (covered by `docs/roadmap.md` row 239).
- Unified multi-project `serve` scheduler loop and JIT authoring (covered by `docs/roadmap.md` rows 240–241).
- Real provider-backed callbacks; this ticket defines the callback interfaces and drives them only with test fakes.
- Exposing `mark_ticket_already_satisfied` over `clutch/service.py` RPC or `clutch/mcp.py` (the pipeline takes `StateDB` directly).
- Modifying `test-gate.toml` (no per-file coverage override is added; `clutch/pipeline.py` meets the default 90% floor), `tests/integration/test_engine_text_verbs.py`, `tests/integration/test_disk_io_skip_list.py`, `clutch/stages.py`, `clutch/merge.py`, `clutch/mergequeue.py`, or any existing v1 pipeline test.

## Scope fence
- clutch/pipeline.py
- clutch/statedb.py
- tests/unit/test_fileless_pipeline.py
- tests/unit/test_statedb_already_satisfied.py
- tests/integration/test_fileless_pipeline_e2e.py
- tests/integration/conftest.py

## Acceptance criteria
1. `clutch/pipeline.py` runs pure in-memory `author_and_review` (writing the defined `spec`/`fence`/`boundary` layout, storing a parseable lint failure as `snag`, and raising `PipelineError` with nothing written for a malformed draft), clean-worktree `run_implement` (cleaning leftover worktrees/branches named `clutch/<stem>`, rendering `Context` from the worktree at `base_sha`, and accepting `clutch_worker_handoff` with a `None` callback return or a structured payload), `run_check` (rejecting any `tickets/` path or out-of-fence path rather than exempting `tickets/`, rejecting an `already_satisfied` claim with a non-empty diff, and stripping `VIRTUAL_ENV`/`PYTHONPATH` in `target_env`), `run_review`, `run_diagnose`, `run_rework` (incrementing `ticket_revisions`, raising `RevisionConflictError` on stale `expected_rev`, and keeping `current_rev` with a `snag` rework handoff for invalid revised text so Implement never reruns), and `merge_squash` (refusing unapproved or mismatched `reviewed_sha` heads and raising `PipelineError` without merging when `git.rebase` raises `RebaseRefused`), all driven through async callbacks with the specified keyword signatures, with named unit tests covering leftover-worktree cleanup, malformed and lint-failing drafts, invalid rework, rebase refusal, stale `expected_rev`, all stages, and `run_fileless_ticket` outcomes, and standing pin `tests/integration/test_engine_text_verbs.py` passing unchanged, checked by `./dev.py test tests/unit/test_fileless_pipeline.py tests/integration/test_engine_text_verbs.py`.
2. Unit coverage of `clutch/pipeline.py` under in-memory fakes is at least 90% (satisfying `[coverage] default = 90` in `test-gate.toml` with no `test-gate.toml` edit, failing if coverage drops below 90%), checked by `./dev.py test tests/unit/test_fileless_pipeline.py --cov=clutch.pipeline --cov-branch --cov-fail-under=90` (and enforced repo-wide during Check by `clutch coverage gate`).
3. Over a real git repository with zero Clutch files, a real `StateService` Unix socket, `ClutchMCPServer` (`clutch_worker_handoff`), and `EvidenceStore` under `tmp_path`, `run_fileless_ticket` executes a full failure -> diagnose -> rework -> retry -> approve -> squash-merge lifecycle that lands exactly 1 commit on target `main` (not multiple lift commits) with `Clutch-Ticket`, `Clutch-Row`, and `Clutch-Reviewed-Sha` trailers, leaves `git status` clean with zero `tickets/` files, removes the worktree and `clutch/<stem>` branch, and records inspectable revisions, handoffs, evidence blobs, and merged row state, with standing pin `tests/integration/test_disk_io_skip_list.py` passing unchanged, checked by `./dev.py test tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_disk_io_skip_list.py`.
4. An `already_satisfied` handoff with a green Check on an empty diff makes `run_fileless_ticket` stop before Review, remove the worktree and `clutch/<stem>` branch, never call `review_fn` or `git.merge_squash`, settle the ticket and its source row to `already_satisfied` via `StateDB.mark_ticket_already_satisfied` with `merged_sha` left NULL, and return `PipelineOutcome(state="already_satisfied", merged_sha=None)`, checked by `./dev.py test tests/unit/test_fileless_pipeline.py::test_run_fileless_ticket_already_satisfied_settles_without_review_or_merge tests/unit/test_statedb_already_satisfied.py`.

## Verification
```
./dev.py test tests/unit/test_fileless_pipeline.py --cov=clutch.pipeline --cov-branch --cov-fail-under=90
./dev.py test tests/unit/test_statedb_already_satisfied.py
./dev.py test tests/integration/test_fileless_pipeline_e2e.py tests/integration/test_disk_io_skip_list.py tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- Any `tickets/` directory or Clutch bookkeeping file is created in the target repo worktree or committed to target `main`.
- `merge_squash` lands more than 1 commit on target `main`, omits `Clutch-Ticket` / `Clutch-Row` / `Clutch-Reviewed-Sha` trailers, or leaves the worktree or branch behind.
- An `already_satisfied` run calls Review or `git.merge_squash`, records a `merged_sha`, leaves the worktree or branch behind, or settles despite a non-empty diff.
- `run_check` exempts `tickets/` paths from the scope fence or leaks `VIRTUAL_ENV` / `PYTHONPATH` into target project commands.
- A malformed draft writes a ticket or revision, or an invalid rework advances `current_rev` or reaches Implement.
- `clutch/pipeline.py` mentions `dev.py` or fails the default 90% unit coverage floor (`test-gate.toml` `[coverage] default = 90`) during Check.
- Any test in `tests/unit/test_fileless_pipeline.py` or `tests/unit/test_statedb_already_satisfied.py` spawns a real subprocess, opens a real socket, or reads/writes outside `tmp_path`, or any integration test writes under `/tmp`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 20m
- stuck: 40m