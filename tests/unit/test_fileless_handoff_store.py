# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests fileless ticket handoff: in-memory ticket linting without disk inventory, StateDB ticket selectors, revisions, atomic merge marking, handoff refusals, worker.handoff RPC validation and ordering, and the clutch_worker_handoff MCP tool.
# relates: [clutch/mcp.py, clutch/service.py, clutch/statedb.py, clutch/tickets.py]
# owner: engine
# verified: f026bb52
# hash: 7c4b85be859c9a299f5f5ec4ad4aaa5ed7d6a84a278b171f6b33bace2d96e89d
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import mcp, tickets
from clutch.service import ServiceDispatcher, ServiceError
from clutch.statedb import StateDB, UnknownTicketError

TEXT = """---
state: confirmed
source: human
priority: P1
kind: feature
---
## Depends on
- earlier
## Runs before
- later
## Context
- app.py
## Goal / Why
Return the project name.
## Scope in / Scope out
Change app only.
## Scope fence
- app.py
## Acceptance criteria
1. `app.py` returns the project name.
## Verification
```
python app.py
```
## Definition of rejected
Missing project name.
## Time budget
- expected: 10m
- stuck: 20m
"""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text("name = 'project'")
    stat = Path.stat

    def guard(path, *args, **kwargs):
        if path.is_relative_to(tmp_path / "tickets"):
            pytest.fail("consulted on-disk ticket inventory")
        return stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", guard)
    monkeypatch.setattr(tickets, "_graph", lambda *args: pytest.fail("read disk graph"))
    return tmp_path


def test_memory(repo):
    known = {"earlier", "later"}
    ticket, findings = tickets.lint_memory("middle", TEXT, repo, known_stems=known)
    # Wrong: silently discard either edge, load disk graphs, or create a tickets directory.
    assert (ticket.depends, ticket.runs_before, findings, set(repo.iterdir())) == (("earlier",), ("later",), [], {repo / "app.py"})
    assert tickets.validate_ticket("middle", TEXT, repo, known_stems=known, _settled=True) == ticket


@pytest.mark.parametrize("section,edge,index", [("Depends on", "earlier", 0), ("Runs before", "later", 1)])
@pytest.mark.parametrize("cycle", [False, True])
def test_memory_errors(repo, section, edge, index, cycle):
    known = {"earlier", "later"}
    graphs = ({}, {})
    if cycle:
        graphs[index][edge] = ["middle"]
    else:
        known.remove(edge)
    ticket, findings = tickets.lint_memory("middle", TEXT, repo, known_stems=known, graphs=graphs)
    # Wrong: accept unknown neighbors or check the other graph.
    reason = "closes a cycle" if cycle else "does not resolve"
    assert ticket is None and section in findings[0].message and reason in findings[0].message


def test_memory_lint(repo):
    ticket, findings = tickets.lint_memory("middle", TEXT.replace("20m", "25m"), repo, known_stems=["earlier", "later"])
    # Wrong: stop after grammar or discard a parseable ticket on authoring findings.
    assert ticket.stuck_minutes == 25 and "not twice expected" in findings[0].message


@pytest.fixture
def store(tmp_path):
    ticks = iter(range(100))
    with StateDB(tmp_path / "db", clock=lambda: datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=next(ticks))) as db:
        pid = db.register_project(slug="project", root_path=tmp_path)["id"]
        args = dict(project_id=pid, source_kind="manual", kind="feature", priority="P1", base_sha="base", fence=["app.py"], boundary={"owner": "app"})
        db.upsert_ticket(**args, stem="other", spec={"name": "other"})
        db.upsert_ticket(**args, stem="middle", spec={"name": "old"})
        ticket = db.upsert_ticket(**args, stem="middle", spec={"name": "current"})
        yield db, ticket


def test_selectors(store):
    db, ticket = store
    # Wrong: select the first ticket or accept ambiguous selectors.
    assert db.get_ticket(ticket_id=ticket["ticket_id"]) == ticket
    assert db.get_ticket(project_id=ticket["project_id"], stem="middle") == ticket
    with pytest.raises(ValueError):
        db.get_ticket(ticket_id=ticket["ticket_id"], stem="middle")


def test_revisions(store):
    db, ticket = store
    tid = ticket["ticket_id"]
    # Wrong: return raw JSON, combine tickets, reverse revisions or ignore explicit rev.
    revisions = db.list_ticket_revisions(ticket_id=tid)
    assert [(r["rev"], r["spec"], r["fence"], r["boundary"]) for r in revisions] == [(i, {"name": name}, ["app.py"], {"owner": "app"}) for i, name in enumerate(["old", "current"], 1)]
    assert db.get_ticket_revision(ticket_id=tid) == revisions[1]
    assert db.get_ticket_revision(ticket_id=tid, rev=1) == revisions[0]
    assert db.get_ticket_revision(ticket_id=tid, rev=3) is None


@pytest.mark.parametrize("queue", ["impromptu", "roadmap"])
def test_merge(store, queue, monkeypatch):
    db, ticket = store
    args = dict(project="project", stem="linked", content="merge this")
    row = db.add_impromptu_row(**args) if queue == "impromptu" else db.upsert_roadmap_row(**args, milestone="first")
    linked = db.upsert_ticket(
        project_id=ticket["project_id"], stem="linked", source_kind=queue, source_row_id=row["row_id"], kind="feature", priority="P1", base_sha="abc", spec={}, fence=[], boundary={}
    )
    tid = linked["ticket_id"]
    read_rows = db.list_impromptu_rows if queue == "impromptu" else db.list_roadmap_rows
    # Wrong: commit either side before the event and replay key are durable.
    with monkeypatch.context() as patch:
        patch.setattr(db, "_event", Mock(side_effect=RuntimeError("event failed")))
        with pytest.raises(RuntimeError, match="event failed"):
            db.mark_ticket_merged(ticket_id=tid, merged_sha="aborted", request_id="merge")
    assert (db.get_ticket(ticket_id=tid), read_rows()) == (linked, [row])
    first = db.mark_ticket_merged(ticket_id=tid, merged_sha="def", request_id="merge")
    replay = db.mark_ticket_merged(ticket_id=tid, merged_sha="changed", request_id="merge")
    rows = read_rows()
    # Wrong: merge just one side, overwrite the SHA on replay or merge every ticket.
    assert (replay, db.get_ticket(ticket_id=tid)["state"], rows[0]["state"], rows[0]["merged_sha"], db.get_ticket(ticket_id=ticket["ticket_id"])) == (first, "merged", "merged", "def", ticket)


def test_refusals(store):
    db, ticket = store
    # Wrong: permit orphan attempts, report success on a missing ticket or store whitespace.
    with pytest.raises(UnknownTicketError):
        db.record_handoff(ticket_id="absent", attempt_no=1, rev=1, worktree_path="work", branch_sha="abc", stage="review", status="completed", rung="review", payload={})
    with pytest.raises(UnknownTicketError):
        db.mark_ticket_merged(ticket_id="absent", merged_sha="abc")
    with pytest.raises(ValueError):
        db.mark_ticket_merged(ticket_id=ticket["ticket_id"], merged_sha=" ")


RECORD = dict(
    attempt_no=3,
    rev=2,
    worktree_path="work",
    branch_sha="abc",
    outcome="ok",
    summary="shipped",
    rejected_simpler_approach="disk requires a checkout",
    verification_ran=["check"],
    findings=[{"line": 4}],
    second_problems=["typo"],
    rung="retry",
)


def test_worker(store):
    db, ticket = store
    tid = ticket["ticket_id"]
    rpc = ServiceDispatcher(db, clock=db.clock)

    def call(method, identity=1, **params):
        return rpc.dispatch(dict(id=identity, method=method, params=dict(ticket_id=tid, **params)))["result"]

    # Wrong: misroute reads or expose only current revision.
    assert (call("ticket.get"), call("ticket.revision")["spec"], [r["rev"] for r in call("ticket.revisions")]) == (ticket, {"name": "current"}, [1, 2])
    call("worker.handoff", **RECORD, evidence_call_id="trace")
    call("worker.handoff", **{**RECORD, "summary": "replayed"})
    call("worker.handoff", 2, **{**RECORD, "attempt_no": 2, "outcome": "premise_failed"})
    # Wrong: sort by insertion, mark failure completed, or omit worker metadata.
    assert [(a["attempt_no"], a["status"], a["rung"]) for a in call("ticket.attempts")] == [(2, "premise_failed", "retry"), (3, "completed", "retry")]
    db.record_handoff(ticket_id=tid, attempt_no=2, rev=2, worktree_path="work", branch_sha="abc", stage="checks", status="completed", rung="check", payload={"passed": True})
    # Wrong: order only by timestamp or stage, drop payload fields, or repeat a write on retry.
    rows = call("handoff.list")
    assert [(r["attempt_no"], r["stage"]) for r in rows] == [(2, "run_record"), (2, "checks"), (3, "run_record")]
    assert (rows[2]["payload"], rows[2]["evidence_call_id"]) == (
        {k: RECORD[k] for k in ("outcome", "summary", "verification_ran", "rejected_simpler_approach", "findings", "second_problems")},
        "trace",
    )
    # Wrong: apply only one of two independent filters.
    assert call("handoff.list", attempt_no=2, stage="run_record") == rows[:1]
    call("ticket.mark_merged", 3, merged_sha="final")
    # Wrong: fail to default the request ID on merge.
    assert call("ticket.mark_merged", 3, merged_sha="duplicate")["merged_sha"] == "final"


def test_rpc_errors(store):
    db, ticket = store
    rpc = ServiceDispatcher(db, clock=db.clock)
    # Wrong: send malformed records to storage or leak internal errors.
    for invalid in (
        dict(outcome="done"),
        dict(summary=" "),
        dict(rejected_simpler_approach=""),
        dict(attempt_no=0),
        dict(verification_ran=[1]),
        dict(findings={}),
        dict(second_problems="oops"),
        dict(evidence_call_id=1),
    ):
        params = {**RECORD, "ticket_id": ticket["ticket_id"], **invalid}
        assert rpc.dispatch(dict(id=1, method="worker.handoff", params=params))["error"]["code"] == "INVALID_REQUEST"
    for method, params in [("worker.handoff", RECORD), ("ticket.mark_merged", {"merged_sha": "abc"}), ("ticket.get", {}), ("handoff.list", {})]:
        assert rpc.dispatch(dict(id=2, method=method, params=dict(ticket_id="missing", **params)))["error"]["code"] == "UNKNOWN_TICKET"


def test_worker_tool(tmp_path, monkeypatch):
    client = Mock(call=AsyncMock(return_value={"status": "completed"}))
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, service_client=client)
    monkeypatch.setattr(server, "checkout", lambda *args: pytest.fail("worker needs no checkout"))
    args = dict(ticket_id="worker", **RECORD)
    params = dict(name="clutch_worker_handoff", arguments=args)
    # Wrong: require checkout, route to raw handoff.record, or forward absent evidence.
    assert server.dispatch("tools/call", params)["structuredContent"] == {"status": "completed"}
    client.call.assert_awaited_once_with("worker.handoff", args)
    client.call.side_effect = ServiceError("worker", code="UNKNOWN_TICKET")
    error = server.dispatch("tools/call", params)
    # Wrong: lose the service error code or treat refusal as success.
    assert error["isError"] and error["structuredContent"]["code"] == "UNKNOWN_TICKET"
