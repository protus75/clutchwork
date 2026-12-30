"""Workspace projection, service reads and checkout-independent MCP snapshots."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the workspace dashboard snapshot: queue and ticket ordering, project filtering, service reads pinned to a revision, service outage handling, and MCP snapshot tools that work without a checkout.
# relates: [clutch/help.py, clutch/mcp.py, clutch/observe.py, clutch/service.py]
# owner: engine
# verified: 3ac49019
# hash: cd870d75d4d80a4683906d9ad1ca72b71068b31d688c43907addf5d0ce40f51d

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from clutch import mcp, observe
from clutch.help import TOPICS
from clutch.service import ServiceUnavailable

PROJECTS = [dict(id=k, slug=f"proj-{k}", root_path=f"/{k}") for k in "ba"]
TICKETS = [
    dict(ticket_id=k, project_id=k, stem="shared", current_rev=3, source_kind=source, priority=priority, state="confirmed")
    for k, source, priority in [("a", "roadmap", "P0"), ("b", "impromptu", "P2")]
]
ROWS = [
    dict(project_id=k, stem="shared" if n >= 3 else f"other-{n}", row_id=n, state=state, priority="P1", content=f"task {n}")
    for k, n, state in [("a", 4, "confirmed"), ("b", 1, "merged"), ("b", 3, "confirmed"), ("b", 2, "confirmed")]
]
REV = dict(spec={"goal": "ship"}, fence=["src/"], review_status="approve", base_sha="base")
PAYLOADS = {
    "run_record": dict(outcome="ok", summary="implemented", verification_ran=["unit"]),
    "checks": dict(passed=False, commands=[dict(argv=["lint"], rc=1)], fence_findings=["outside"]),
    "review": dict(verdict="rma", findings=["missing test"]),
    "diagnosis": dict(action="retry", lessons=["pin time"]),
    "rework": dict(valid=True, summary="updated"),
}
HANDOFFS = [dict(stage=k, attempt_no=2, payload=v, created_at="today", evidence_call_id="call") for k, v in PAYLOADS.items()]


def test_order_and_links():
    ws = observe.workspace_snapshot(PROJECTS, ROWS, ROWS, TICKETS)
    # Wrong: trust registration order, drop the all-project choice or order by priority alone.
    assert [c["value"] for c in ws["projectChoices"]] == ["", "proj-a", "proj-b"]
    assert ws["queueOrder"] == ["impromptu", "roadmap"]
    assert [t["ticketId"] for t in ws["tickets"]] == ["b", "a"]
    # Wrong: link by bare stem, keep insertion order, or put completed work first.
    for rows in ws["queues"].values():
        assert [(r["rowId"], r["ticketId"]) for r in rows] == [(2, None), (3, "b"), (4, "a"), (1, None)]
    # Wrong: link the queue to legacy section help.
    assert {TOPICS[k]["doc"] for k in ("queue.impromptu", "queue.roadmap")} == {"docs/workspace-mcp-plan.md"}


@pytest.mark.parametrize("project", ["proj-b", "b"])
def test_filter(project):
    ws = observe.workspace_snapshot(PROJECTS, ROWS, ROWS, TICKETS, project=project)
    # Wrong: pass through an opaque id, filter just one queue, or leak another project's tickets.
    assert ws["selectedProject"] == "proj-b"
    for rows in [*ws["queues"].values(), ws["tickets"]]:
        assert {r["project"] for r in rows} == {"proj-b"}


def test_unknown_project():
    # Wrong: unknown selector silently widens to all projects.
    with pytest.raises(ValueError, match="Unknown project: missing"):
        observe.workspace_snapshot(PROJECTS, ROWS, ROWS, TICKETS, project="missing")


class Client:
    def __init__(self):
        self.reads = []

    async def call(self, method, params, *, ensure_started):
        if params:
            self.reads.append((method, params, ensure_started))
        return {
            "project.list": PROJECTS,
            "ticket.list": TICKETS,
            "impromptu.list": ROWS,
            "roadmap.list": ROWS,
            "ticket.revision": REV,
            "ticket.attempts": [dict(attempt_no=2, branch_sha="head", stage="rework", status="completed")],
            "handoff.list": HANDOFFS,
        }[method]


def test_fetch():
    client = Client()
    ws = asyncio.run(observe.fetch_workspace_snapshot(client, project="proj-b"))
    # Wrong: read every project's artifacts, start a service, or read an unpinned revision.
    assert client.reads == [
        (method, params, False) for method, params in [("ticket.revision", dict(ticket_id="b", rev=3)), ("ticket.attempts", dict(ticket_id="b")), ("handoff.list", dict(ticket_id="b"))]
    ]
    (ticket,) = ws["tickets"]
    # Wrong: copy the last attempt status into all five badges or lose the artifact payload.
    assert [(a["stage"], a["status"], a["payload"], a["branchSha"]) for a in ticket["artifacts"]] == [
        (k, s, v, "head") for (k, v), s in zip(PAYLOADS.items(), ["ok", "snag", "rma", "retry", "ok"], strict=True)
    ]
    # Wrong: show just summaries or skip the current revision.
    sections = {p["heading"]: p["text"] for p in ticket["detail"]}
    assert [sections[k] for k in ("Goal / Why", "Review status", "Scope fence", "Base SHA")] == ["ship", "approve", "src/", "base"]
    for stage, values in [("Run Record", ["unit"]), ("Checks", ["lint", "outside"]), ("Review", ["missing test"]), ("Diagnosis", ["pin time"]), ("Rework", ["updated"])]:
        assert all(v in sections[f"Attempt 2 · {stage}"] for v in values)


def test_service_errors():
    class Offline:
        async def call(self, *args, **kwargs):
            raise ServiceUnavailable()

    # Wrong: propagate a socket outage or swallow a bad selector as an outage.
    assert asyncio.run(observe.fetch_workspace_snapshot(Offline())) is None
    with pytest.raises(ValueError, match="Unknown project: missing"):
        asyncio.run(observe.fetch_workspace_snapshot(Client(), project="missing"))


@pytest.mark.parametrize("help_data", [{"lock.commit": {}}, {"lock.engine": {}}])
def test_shell(help_data):
    # Wrong: always include retired commit fields or always strip them.
    snap = observe.workspace_only_snapshot({"selectedProject": "proj-b"}, now=datetime(2026, 1, 1, tzinfo=UTC), help_data=(help_data, []))
    assert ("commitLock" in snap, "commit" in snap["headerHelp"]) == ("lock.commit" in help_data,) * 2


@pytest.mark.parametrize("name", ["clutch_app_snapshot", "clutch_snapshot"])
def test_server(tmp_path, monkeypatch, name):
    monkeypatch.setattr(observe, "help_payload", lambda: ({}, []))
    monkeypatch.setattr(mcp, "version", lambda _: "test")
    server = mcp.ClutchMCPServer(default_cwd=tmp_path, last_repo_path=tmp_path / "last", service_client=Client(), clock=lambda: datetime(2026, 1, 1, tzinfo=UTC))

    def call(tool, **args):
        return server.dispatch("tools/call", dict(name=tool, arguments=args))["structuredContent"]

    # Wrong: require a checkout, ignore a project or leak the raw ValueError.
    opened = call("clutch_open_dashboard", project="proj-b")
    assert opened["ready"] and opened["workspace"]["tickets"] == 1
    assert call(name, project="missing")["code"] == "unknown_project"
    snap = call(name, project="proj-b")
    assert snap["root"] is None and snap["workspace"]["selectedProject"] == "proj-b"
    (tmp_path / "tickets").mkdir()
    cfg = SimpleNamespace(state_dir=tmp_path, snapshot_merged_limit=1, snapshot_resolved_box_limit=2, snapshot_steps_limit=3)
    checkout = SimpleNamespace(repo=tmp_path, config=cfg, fs=SimpleNamespace(read_bytes=None, size=None))
    monkeypatch.setattr(server, "checkout", lambda repo: (checkout, None))
    legacy = {"root": "checkout"}
    monkeypatch.setattr(observe, "snapshot", lambda *a, **kw: legacy)
    # Wrong: omit the attachment or mutate the shared snapshot and contaminate later legacy reads.
    assert call(name, project="proj-b")["workspace"]["selectedProject"] == "proj-b"
    server._client = None
    assert call(name) == {"root": "checkout"}
