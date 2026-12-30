---
state: confirmed
source: human
priority: P0
kind: feature
---

## Depends on
- workspace-impromptu-roadmap-store

## Context
- docs/workspace-mcp-plan.md#3.6
- docs/workspace-mcp-plan.md#3.8
- docs/workspace-mcp-plan.md#4.
- clutch/tickets.py::_parse_ticket
- clutch/tickets.py::parse_ticket
- clutch/tickets.py::validate_ticket
- clutch/tickets.py::lint_findings
- clutch/statedb.py::_SCHEMA
- clutch/statedb.py::StateDB
- clutch/service.py::ERROR_CODES
- clutch/service.py::ServiceDispatcher
- clutch/mcp.py::TOOLS
- clutch/mcp.py::ClutchMCPServer
- tests/unit/test_mcp_tools.py::test_schemas_and_prompts
- tests/unit/test_mcp_app_dashboard.py::test_dashboard_tools

## Goal / Why
Deliver the storage, pure in-memory ticket lint, RPC, and MCP worker-handoff foundation for Phase 3 of `docs/workspace-mcp-plan.md` (`docs/roadmap.md` row 238, part 1 of 2; paired with `fileless-ticket-handoff-pipeline` which builds the stage runner on top): make `clutch/tickets.py` lint tickets purely in memory against target repositories with zero `tickets/` directory, add transactional revision/attempt/stage-handoff query and merge-completion methods to `clutch/statedb.py` and `clutch/service.py`, and expose `clutch_worker_handoff` via `clutch/mcp.py`.

Today `clutch/tickets.py` reads `repo / "tickets"` during `validate_ticket` and `parse_ticket`, `StateDB` can write `ticket_revisions` and `stage_handoffs` but has no read/query or merge-completion methods, and `clutch/mcp.py` does not yet expose `clutch_worker_handoff` for clean-worktree workers to submit structured run records directly into DuckDB. Delivering this foundation first keeps all existing v1 file-based pipeline tests green while unblocking the fileless stage runner in `fileless-ticket-handoff-pipeline`.

## Boundary contract
### Pure in-memory ticket validation and lint (`clutch/tickets.py`)
- disposition: extend
- owner: clutch/tickets.py
- consumers: `clutch/pipeline.py` (in `fileless-ticket-handoff-pipeline`), `clutch/tickets.py` v1 callers, and unit tests
- observable change: Add optional `known_stems: Collection[str] | None = None` to `_parse_ticket`, `parse_ticket`, and `validate_ticket` so `Depends on` and `Runs before` validate against in-memory stems without reading `repo / "tickets"` when `known_stems` is supplied, and add `lint_memory(stem, text, repo, *, known_stems=(), graphs=({}, {}), evidence=False) -> tuple[Ticket | None, list[Finding]]` returning `(ticket, lint_findings)` on grammar-valid input or `(None, findings)` on `TicketInvalid` without requiring a `tickets/` directory in `repo`.
- compatibility: Default `known_stems=None` and `evidence=True` preserve exact v1 on-disk `tickets/` validation for all existing callers.
- acceptance: `lint_memory` validates a ticket against a target repo containing zero `tickets/` files, checks `Depends on`/`Runs before` against `known_stems` and `graphs` (detecting unknown stems and cycles), and runs `lint_findings` without creating or reading `repo / "tickets"`.
- tests: `tests/unit/test_fileless_handoff_store.py`
- post-merge source of truth: `clutch/tickets.py`

### Ticket revision, handoff query, and merge-completion transactions (`clutch/statedb.py::StateDB`)
- disposition: extend
- owner: clutch/statedb.py
- consumers: `clutch/service.py`, `clutch/pipeline.py` (in `fileless-ticket-handoff-pipeline`), and unit tests
- observable change: Add `UnknownTicketError(StateDBError)`. Update `record_handoff` to raise `UnknownTicketError` when `ticket_id` is absent. Add `get_ticket(*, ticket_id=None, project_id=None, stem=None)`, `get_ticket_revision(*, ticket_id, rev=None)`, `list_ticket_revisions(*, ticket_id)`, `list_attempts(*, ticket_id)`, `list_stage_handoffs(*, ticket_id, attempt_no=None, stage=None)`, and `mark_ticket_merged(*, ticket_id, merged_sha, request_id=None)` over the existing 15-table schema (`SCHEMA_VERSION` stays `1`, `TABLES` unchanged). `get_ticket_revision` and `list_ticket_revisions` include decoded `spec`, `fence`, and `boundary` fields; `list_stage_handoffs` includes decoded `payload`; `mark_ticket_merged` marks the ticket `merged` and, when `source_kind` is `"impromptu"` or `"roadmap"` with a non-null `source_row_id`, marks that queue row `merged` with `merged_sha` in the same transaction.
- compatibility: Existing 15-table schema, `SCHEMA_VERSION == 1`, and all Phase 1–2 `StateDB` methods remain unchanged.
- acceptance: Revision and handoff reads round-trip decoded JSON payloads in order, `record_handoff` and `mark_ticket_merged` refuse unknown tickets via `UnknownTicketError`, `mark_ticket_merged` atomically updates linked queue rows and supports idempotent `request_id` replay, and `clutch/statedb.py` stays at or above the 90% unit coverage floor.
- tests: `tests/unit/test_fileless_handoff_store.py`, `tests/unit/test_statedb.py`
- post-merge source of truth: `clutch/statedb.py`

### Ticket query and worker handoff RPCs (`clutch/service.py`)
- disposition: extend
- owner: clutch/service.py
- consumers: `clutch/mcp.py`, `clutch/pipeline.py` (in `fileless-ticket-handoff-pipeline`), and service clients
- observable change: Add `"UNKNOWN_TICKET"` to `ERROR_CODES` and map `UnknownTicketError` in `ServiceDispatcher.dispatch`. Register RPC methods `ticket.get`, `ticket.revision`, `ticket.revisions`, `ticket.attempts`, `handoff.list`, `worker.handoff`, and `ticket.mark_merged` on `ServiceDispatcher`. `worker.handoff` validates structured run-record fields (`ticket_id`, `attempt_no`, `rev`, `worktree_path`, `branch_sha`, `outcome`, `summary`, `rejected_simpler_approach`, `verification_ran`, optional `findings`, `second_problems`, `evidence_call_id`, `rung`) and delegates to `db.record_handoff` with `stage="run_record"`.
- compatibility: All Phase 1–2 RPC methods, lock semantics, socket protocol, and workspace view rendering remain unchanged.
- acceptance: All seven new RPCs execute cleanly through `ServiceDispatcher`, unknown ticket IDs return `error.code == "UNKNOWN_TICKET"` (not `"INTERNAL_ERROR"`), invalid `worker.handoff` outcomes or blank summaries return `"INVALID_REQUEST"`, and `clutch/service.py` stays at or above the 90% unit coverage floor.
- tests: `tests/unit/test_fileless_handoff_store.py`, `tests/unit/test_service.py`
- post-merge source of truth: `clutch/service.py`

### Worker handoff MCP tool (`clutch/mcp.py::ClutchMCPServer`)
- disposition: extend
- owner: clutch/mcp.py
- consumers: `clutch mcp serve` stdio clients and clean-worktree worker sessions
- observable change: Add strict `WorkerHandoff` Pydantic model (`ConfigDict(extra="forbid")`) and register `clutch_worker_handoff` in `TOOLS` with visibility `("model", "app")` (growing the tool catalog from 36 to 37). Route `clutch_worker_handoff` in `ClutchMCPServer.call_tool()` before `self.checkout()` through `self._service_client().call("worker.handoff", args.model_dump(exclude_none=True))` without opening DuckDB directly.
- compatibility: All 36 existing MCP tools, prompts, resources, and repo resolution remain unchanged.
- acceptance: `clutch_worker_handoff` appears in `tools/list` with visibility `["model", "app"]`, proxies through `ServiceClient` before `checkout()`, maps `ServiceError` (including `UNKNOWN_TICKET`) to structured `isError: True` responses, and keeps `clutch/mcp.py` at or above the 90% unit coverage floor.
- tests: `tests/unit/test_fileless_handoff_store.py`, `tests/unit/test_mcp_tools.py`, `tests/unit/test_mcp_surface_contract.py`, `tests/unit/test_mcp_app_dashboard.py`
- post-merge source of truth: `clutch/mcp.py`

## Scope in / Scope out
In:
- `clutch/tickets.py`:
  - Add optional `known_stems: Collection[str] | None = None` to `_parse_ticket`, `parse_ticket`, and `validate_ticket`.
  - When `known_stems is not None`: validate `Depends on` and `Runs before` stems against `known_stems` (still checking `STEM.fullmatch` and self-edges) without touching `repo / "tickets"`, and in `validate_ticket` default `graphs` to `({}, {})` instead of calling `_graph(repo)`.
  - Add `lint_memory(stem: str, text: str, repo: Path, *, known_stems: Collection[str] = (), graphs: tuple[Mapping[str, Sequence[str]], Mapping[str, Sequence[str]]] = ({}, {}), evidence: bool = False) -> tuple[Ticket | None, list[Finding]]`: parses via `_parse_ticket(..., evidence=evidence, known_stems=known_stems)`, checks `Depends on` and `Runs before` cycles against `graphs`, runs `lint_findings(ticket, repo)`, and returns `(ticket, findings)` or `(None, exc.findings)` on `TicketInvalid`.
- `clutch/statedb.py`:
  - Add `UnknownTicketError(StateDBError)`.
  - Update `record_handoff` to raise `UnknownTicketError(ticket_id)` when `ticket_id` is not found in `tickets`.
  - Add `get_ticket(*, ticket_id=None, project_id=None, stem=None) -> dict | None` (requiring either `ticket_id` alone or both `project_id` and `stem`, raising `ValueError` otherwise).
  - Add `get_ticket_revision(*, ticket_id, rev=None) -> dict | None` (defaulting `rev` to `tickets.current_rev`, returning `None` when absent, and adding decoded `spec`, `fence`, `boundary` keys).
  - Add `list_ticket_revisions(*, ticket_id) -> list[dict]` (ordered by `rev ASC`, each with decoded `spec`, `fence`, `boundary`).
  - Add `list_attempts(*, ticket_id) -> list[dict]` (ordered by `attempt_no ASC`).
  - Add `list_stage_handoffs(*, ticket_id, attempt_no=None, stage=None) -> list[dict]` (ordered by `attempt_no ASC, created_at ASC`, each with decoded `payload`).
  - Add `mark_ticket_merged(*, ticket_id, merged_sha, request_id=None) -> dict` using `_mutation("ticket.mark_merged", request_id)`: validates non-blank `merged_sha`, raises `UnknownTicketError(ticket_id)` when missing, sets `tickets.state = 'merged'`, and when `source_kind in ("impromptu", "roadmap")` and `source_row_id is not None`, updates that row's `state = 'merged'` and `merged_sha = merged_sha` in the same transaction.
- `clutch/service.py`:
  - Add `"UNKNOWN_TICKET"` to `ERROR_CODES` and map `UnknownTicketError` to `"UNKNOWN_TICKET"` in `ServiceDispatcher.dispatch`.
  - Register `ticket.get`, `ticket.revision`, `ticket.revisions`, `ticket.attempts`, `handoff.list`, `worker.handoff`, and `ticket.mark_merged` on `ServiceDispatcher` (defaulting `request_id` to `str(identity)` for `worker.handoff` and `ticket.mark_merged`).
  - Implement `_worker_handoff` on `ServiceDispatcher`: validate `outcome in ("ok", "already_satisfied", "premise_failed", "incomplete")`, non-blank `summary` and `rejected_simpler_approach`, `verification_ran` as list of strings, optional `findings` (list), `second_problems` (list), `evidence_call_id` (str | None), `rung` (str, default `"implement"`), and call `self.db.record_handoff(ticket_id=..., attempt_no=..., rev=..., worktree_path=..., branch_sha=..., stage="run_record", status="completed" if outcome in ("ok", "already_satisfied") else outcome, rung=rung, payload={...}, evidence_call_id=evidence_call_id, request_id=request_id)`.
- `clutch/mcp.py`:
  - Add `WorkerHandoff(BaseModel)` with `ConfigDict(extra="forbid")`: `ticket_id: str`, `attempt_no: int = Field(ge=1)`, `rev: int = Field(ge=1)`, `worktree_path: str`, `branch_sha: str`, `outcome: Literal["ok", "already_satisfied", "premise_failed", "incomplete"]`, `summary: str`, `rejected_simpler_approach: str`, `verification_ran: list[str] = []`, `findings: list[dict[str, Any]] = []`, `second_problems: list[str] = []`, `evidence_call_id: str | None = None`, `rung: str = "implement"`.
  - Register `"clutch_worker_handoff": ToolSpec(WorkerHandoff, ("model", "app"))` in `TOOLS`.
  - Route `"clutch_worker_handoff": "worker.handoff"` through `self._service_client()` before `self.checkout()` in `ClutchMCPServer.call_tool()`.
- `tests/unit/test_mcp_tools.py`:
  - Add `"clutch_worker_handoff"` to the exact tool-name set in `test_schemas_and_prompts` (nothing else changes).
- `tests/unit/test_mcp_app_dashboard.py`:
  - Update only line 65 from `assert len(catalog) == 36` to `assert len(catalog) == 37`.
- Create `tests/unit/test_fileless_handoff_store.py` (using only `tmp_path` and fakes, zero real sockets or subprocesses):
  - `clutch/tickets.py`: `lint_memory` on a repo with zero `tickets/` dir, valid `known_stems` edges, unknown stem rejection, cycle rejection via `graphs`, and `lint_findings` findings returned without touching `repo / "tickets"`.
  - `clutch/statedb.py`: `get_ticket` (by `ticket_id`, by `(project_id, stem)`, invalid selector `ValueError`), `get_ticket_revision` (default current and explicit rev, absent returns `None`), `list_ticket_revisions`, `list_attempts`, `list_stage_handoffs` (filtered by `attempt_no` and `stage`, decoded `payload`), `record_handoff` raising `UnknownTicketError`, and `mark_ticket_merged` updating both `tickets` and linked `impromptu_rows`/`roadmap_rows` with idempotent `request_id` replay and `UnknownTicketError` / blank-SHA refusal.
  - `clutch/service.py`: `ServiceDispatcher` tests for `ticket.get`, `ticket.revision`, `ticket.revisions`, `ticket.attempts`, `handoff.list`, `worker.handoff` (ok, premise_failed, invalid outcome/blank summary -> `INVALID_REQUEST`, unknown ticket -> `UNKNOWN_TICKET`), and `ticket.mark_merged`.
  - `clutch/mcp.py`: `ClutchMCPServer` routing for `clutch_worker_handoff` via injected fake `ServiceClient` without invoking `checkout()`, plus `ServiceError` (`UNKNOWN_TICKET`) mapping to `isError: True`.

Out:
- Fileless Author -> Implement -> Check -> Review -> Diagnose/Rework -> Squash-Merge pipeline orchestration (`clutch/pipeline.py`) and real-git E2E test (delivered by `fileless-ticket-handoff-pipeline`).
- Retiring `clutch/hostfiles.py`, `CoreDriftGate`, `tickets.intake`, `lift` commits, and `CommitLock` (covered by `docs/roadmap.md` row 239).
- Unified multi-project `serve` scheduler changes (covered by `docs/roadmap.md` rows 240–241).
- Altering `SCHEMA_VERSION`, `TABLES`, or any existing v1 file-based ticket intake/stage behavior.

## Scope fence
- clutch/tickets.py
- clutch/statedb.py
- clutch/service.py
- clutch/mcp.py
- tests/unit/test_mcp_tools.py
- tests/unit/test_mcp_app_dashboard.py
- tests/unit/test_fileless_handoff_store.py

## Acceptance criteria
1. `clutch/tickets.py::lint_memory` validates ticket markdown against a target repo with zero `tickets/` directory, resolving `Depends on` and `Runs before` against `known_stems` and `graphs` (rejecting unknown stems and cycles rather than reading `repo / "tickets"` or accepting cycles) and returning `(ticket, findings)` or `(None, findings)` while keeping v1 `parse_ticket`/`validate_ticket` unchanged, checked by `./dev.py test tests/unit/test_fileless_handoff_store.py`.
2. `clutch/statedb.py` and `clutch/service.py` expose `get_ticket`, `get_ticket_revision`, `list_ticket_revisions`, `list_attempts`, `list_stage_handoffs`, `mark_ticket_merged`, and RPCs `ticket.get`, `ticket.revision`, `ticket.revisions`, `ticket.attempts`, `handoff.list`, `worker.handoff`, and `ticket.mark_merged` over the unchanged 15-table schema (`SCHEMA_VERSION == 1`), returning `UNKNOWN_TICKET` (not `INTERNAL_ERROR`) for missing ticket IDs and atomically marking linked queue rows `merged`, checked by `./dev.py test tests/unit/test_fileless_handoff_store.py tests/unit/test_statedb.py tests/unit/test_service.py`.
3. `clutch/mcp.py` registers `clutch_worker_handoff` with visibility `("model", "app")` (bringing the tool catalog from 36 to 37) and routes it through `ServiceClient` to `worker.handoff` before `checkout()` without opening DuckDB directly, checked by `./dev.py test tests/unit/test_fileless_handoff_store.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_app_dashboard.py tests/integration/test_engine_text_verbs.py`.

## Verification
```
./dev.py test tests/unit/test_fileless_handoff_store.py tests/unit/test_statedb.py tests/unit/test_service.py tests/unit/test_mcp_tools.py tests/unit/test_mcp_surface_contract.py tests/unit/test_mcp_app_dashboard.py
./dev.py test tests/integration/test_engine_text_verbs.py
```

## Definition of rejected
- `lint_memory` requires or creates a `tickets/` directory in the target repo.
- `clutch/statedb.py` changes `SCHEMA_VERSION` or `TABLES`, breaking `tests/unit/test_statedb.py`.
- `clutch/mcp.py` imports `StateDB` or opens `state.duckdb` directly for `clutch_worker_handoff`.
- `clutch/statedb.py`, `clutch/service.py`, or `clutch/mcp.py` drops below the 90% unit coverage floor in `test-gate.toml`.
- `tests/unit/test_mcp_app_dashboard.py` changes anything beyond the catalog count on line 65.
- Any file under `clutch/` mentions `dev.py`, failing `tests/integration/test_engine_text_verbs.py`.
- Any test in `tests/unit/test_fileless_handoff_store.py` opens a real socket, spawns a subprocess, or reads/writes outside `tmp_path`.
- Any file outside the scope fence is modified.

## Time budget
- expected: 15m
- stuck: 30m
