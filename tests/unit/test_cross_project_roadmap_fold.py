# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for cross-project document folding. They cover facet and trigger loading, deciding which project owns a document, read-only index queries, dry-run previews, rejecting invalid rows, keeping merged and in-flight rows unchanged, invalidating stale_plan tickets, and the fold paths in the service, MCP and CLI, including after a service restart.
# relates: [clutch/__main__.py, clutch/fold.py, clutch/mcp.py, clutch/pipeline.py, clutch/service.py, clutch/statedb.py, clutch/unified_serve.py]
# owner: engine
# verified: 1ebfe501
# hash: 470e25be4c28b761aaa7526a4582e78315320b608f755b56ca0c42d382c299a0
import asyncio
import hashlib
import json
from functools import partial
from unittest.mock import AsyncMock, Mock

import duckdb
import pytest

from clutch import fold, pipeline, service
from clutch.__main__ import main
from clutch.mcp import ClutchMCPServer
from clutch.statedb import StateDB
from clutch.unified_serve import UnifiedServe
from tests.git_fake import GitFake
from tests.unit.test_unified_serve import DRAFT

TABLE = """| # | Stem | Phase | Kind | P | Depends on | Discriminating check |
|---|---|---|---|---|---|---|
| 83 | `base-api` | Launch | feature | P0 | | first |
"""
CROSS = """| # | Project | Stem | Kind | P | Depends on | Runs before | Content |
|---|---|---|---|---|---|---|---|
| 1 | proj-b | client | chore | P2 | proj-a:base-api | later | second |
"""


@pytest.fixture
def plans(tmp_path):
    for folder in ("proj-a", "proj-b", "ws"):
        (tmp_path / folder / "docs").mkdir(parents=True)
    a, b, w = [tmp_path / p / "docs/plan.md" for p in ("proj-a", "proj-b", "ws")]
    a.write_text("# Protocol\n" + TABLE)
    b.write_text(TABLE.replace("base-api", "later"))
    w.write_text(CROSS)
    specs = tmp_path / "specs"
    for field, key in [("facet", "type/plan"), ("facet", "type/roadmap"), ("trigger", "revise")]:
        path = specs / (field + "s") / (key + ".md")
        path.parent.mkdir(parents=True, exist_ok=True)
        applies = "doc_fold" if field == "trigger" else "create, derive"
        path.write_text(f'---\n{field}: {key}\nversion: "1.0"\nsummary: Guide\naliases: []\napplies_to: [{applies}]\n---\nGuide for {key}')
    with StateDB(tmp_path / "db", connect=lambda _: duckdb.connect(":memory:")) as db:
        for slug in ["proj-a", "proj-b"]:
            db.register_project(slug=slug, root_path=tmp_path / slug)
        yield db, a, b, w, dict(db=db, workspace_dir=tmp_path / "ws", specs_dir=specs)


def test_keys_and_scope(plans, tmp_path):
    db, a, b, w, kw = plans
    specs = kw["specs_dir"]
    # Catch alias drift and reading the same file for both facets.
    assert [fold.load_facet(k, specs_dir=specs).body for k in ("type/plan", "type/roadmap")] + [fold.load_trigger(k, specs_dir=specs).body for k in ("revise", "fold")] == [
        "Guide for type/plan",
        "Guide for type/roadmap",
        "Guide for revise",
        "Guide for revise",
    ]
    with pytest.raises(fold.FoldError, match="type/plan.*type/roadmap"):
        fold.load_facet("type/unknown")
    with pytest.raises(fold.FoldError, match="revise.*fold"):
        fold.load_trigger("unknown")
    with pytest.raises(fold.FoldError, match="frontmatter"):
        fold.load_trigger("fold", specs_dir=tmp_path)
    # A common docs suffix cannot identify which repo owns the plan.
    assert [fold.resolve_doc_scope(p, db.list_projects(), kw["workspace_dir"]) for p in (a, b, w)] == ["proj-a", "proj-b", None]
    outside = tmp_path / "outside.md"
    outside.write_text(TABLE)
    a.with_suffix(".txt").write_text(TABLE)
    link = a.parent / "link.md"
    link.symlink_to(outside)
    # Test scope directly so a later project validation error cannot mask an escape.
    for path in (outside, link, a.with_suffix(".txt"), a.parent / "missing.md"):
        with pytest.raises(fold.FoldError):
            fold.resolve_doc_scope(path, db.list_projects(), kw["workspace_dir"])
    with pytest.raises(fold.FoldError, match="at least one"):
        fold.fold_documents(paths=[], **kw)


def test_index_and_preview(plans, tmp_path):
    db, a, b, w, kw = plans
    root = tmp_path / "proj-a"
    path = root / ".clutch/index.duckdb"
    path.parent.mkdir()
    # A missing index must not be created and invalid bytes must not block a fold.
    assert (fold.query_project_index(root, ["Protocol"]), path.exists()) == ([], False)
    path.write_bytes(b"broken")
    assert fold.query_project_index(root, ["Protocol"]) == []
    path.unlink()
    with duckdb.connect(str(path)) as conn:
        conn.execute("CREATE TABLE files AS SELECT 'src' path")
        conn.execute("CREATE TABLE chunks AS SELECT * FROM (VALUES ('src','other','noise'), ('src','src::send','protocol')) t(path,selector,text)")
    before = path.read_bytes()
    db.add_impromptu_row(project="proj-a", stem="urgent", content="urgent change")
    db.upsert_roadmap_row(project="proj-b", stem="planned", content="planned change", milestone="previous")
    db.upsert_roadmap_row(project="proj-b", stem="past", content="finished task", milestone="previous", state="merged")

    def synthesize(data):
        prompt = fold.build_fold_prompt(data)
        # Reject missing source hashes, missing context or inclusion of settled work.
        assert (
            all(
                token in prompt
                for token in ["Guide for revise", "Guide for type/plan", "Guide for type/roadmap", hashlib.sha256(a.read_bytes()).hexdigest(), "src::send", "urgent change", "planned change"]
            )
            and "finished task" not in prompt
        )
        return fold.default_synthesize(data)

    connect = Mock(wraps=duckdb.connect)
    events = db.list_events()
    result = fold.fold_documents(paths=[a, b, w], dry_run=True, synthesize_fn=synthesize, index_connect=connect, **kw)
    # Opening writable can leave identical bytes on a quiet DB.
    connect.assert_called_once_with(str(path), read_only=True)
    # Reject using source numbers, losing the phase or treating a qualified edge as local.
    assert [(r["row_id"], r["project_slug"], r["milestone"], r["depends_on"], r["runs_before"]) for r in result["rows"]] == [
        (3, "proj-a", "Launch", [], []),
        (4, "proj-b", "Launch", [], []),
        (5, "proj-b", "default", ["proj-a:base-api"], ["later"]),
    ]
    # Reject a preview that commits the proposed rows or rewrites the view/index.
    assert (result["inserted"], db.list_events(), len(db.list_roadmap_rows()), db.list_doc_provenance(), (tmp_path / "ws/roadmap.md").exists(), path.read_bytes() == before) == (
        3,
        events,
        2,
        [],
        False,
        True,
    )


def test_invalid(plans):
    db, a, b, w, kw = plans
    for bad in [
        CROSS.replace("proj-b", ""),
        CROSS.replace("proj-b", "unknown"),
        CROSS.replace("chore", "invalid"),
        CROSS.replace("P2", "P7"),
        CROSS.replace("proj-a:base-api", "unknown:api"),
        CROSS.replace("second |", ""),
    ]:
        w.write_text(bad)
        with pytest.raises(fold.FoldError):
            fold.fold_documents(paths=[a, w], **kw)
    a.write_bytes(b"\xff")
    with pytest.raises(fold.FoldError, match="UTF-8"):
        fold.fold_documents(paths=[a], **kw)

    # Bad source metadata from an injected synthesizer must never persist.
    def forged(data):
        rows = fold.default_synthesize(data)
        rows[0].provenance = []
        return rows

    with pytest.raises(fold.FoldError, match="Trace"):
        fold.fold_documents(paths=[b], synthesize_fn=forged, **kw)


def test_commit_and_refresh(plans, tmp_path):
    db, a, b, w, kw = plans
    for stem in ("closed", "busy", "deleted", "edited"):
        a.write_text(a.read_text() + f"# {stem}\n" + TABLE.replace("base-api", stem))
    fold.fold_documents(paths=[a, w], **kw)
    old = db.list_roadmap_rows()
    # Reject dependencies only present in the preview, or provenance for the wrong document.
    assert (old[-1]["depends_on"], db.list_doc_provenance(row_id=old[-1]["row_id"], doc_path=str(w))[0]["content_hash"]) == (["proj-a:base-api"], hashlib.sha256(w.read_bytes()).hexdigest())
    (tmp_path / "proj-a/app.py").write_text("source")
    ids = {}
    for r in old:
        stem = r["stem"]
        ids[stem] = db.upsert_ticket(
            project_id=r["project_id"],
            stem=stem,
            source_kind="roadmap",
            source_row_id=r["row_id"],
            kind="feature",
            priority="P0",
            state="confirmed",
            base_sha="base",
            spec={"markdown": DRAFT},
            fence=[],
            boundary=[],
            review_status="needs_refresh" if stem == "deleted" else "approve",
        )["ticket_id"]
    db.record_handoff(ticket_id=ids["busy"], attempt_no=1, rev=1, worktree_path="tree", branch_sha="sha", stage="implement", status="running", rung="impl", payload={})
    db.upsert_roadmap_row(project="proj-a", stem="closed", state="merged", content="locked", milestone="Launch")
    protected = db.list_roadmap_rows()[1:3]
    a.write_text("# Protocol\nnew note\n" + TABLE + "".join(f"# {s}\n" + TABLE.replace("base-api", s).replace("first", "changed") for s in ("edited", "busy", "closed")))
    result = fold.fold_documents(paths=[a], **kw)
    rows = db.list_roadmap_rows()
    # Reject renumbering on reorder, overwriting running or merged rows, and appending provenance.
    assert (rows[1:3], rows[4]["row_id"], rows[4]["content"], len(db.list_doc_provenance()), result["preserved_merged"], result["preserved_in_flight"]) == (
        protected,
        old[4]["row_id"],
        "changed",
        6,
        ["proj-a:closed"],
        ["proj-a:busy"],
    )
    # Distinguish unchanged row with changed prose, lost heading, revised row, and unrelated doc.
    assert {s: db.get_ticket_revision(ticket_id=t)["review_status"] for s, t in ids.items()} == dict(
        {"base-api": "stale_plan"}, closed="approve", busy="approve", deleted="stale_plan", edited="stale_plan", client="approve"
    )
    review = AsyncMock(return_value=pipeline.RequisitionResult(verdict="approve", summary="valid"))
    serve = UnifiedServe(db=db, git=GitFake(rev_parse="base"), exec_=Mock(), worktrees_root=tmp_path, author_fn=AsyncMock(), req_review_fn=review, implement_fn=AsyncMock(), code_review_fn=AsyncMock())
    tid = ids["base-api"]
    # A stale revision must stay eligible and cannot bypass review at unchanged HEAD.
    waiting = serve._frontier()[3]
    asyncio.run(serve.refresh_revision(tid))
    assert (waiting["proj-a", "base-api"]["review_status"], review.await_count, db.get_ticket_revision(ticket_id=tid)["review_status"]) == ("stale_plan", 1, "approve")


def test_service(plans, monkeypatch):
    db, a, b, w, kw = plans
    monkeypatch.setattr(service, "fold_documents", partial(fold.fold_documents, specs_dir=kw["specs_dir"]))
    dispatcher = service.ServiceDispatcher(db, workspace_dir=w.parents[1])

    def call(i, path, **opts):
        return dispatcher.dispatch(dict(id=i, method="roadmap.fold", params=dict(paths=[str(path)], **opts)))

    view = w.parents[1] / "roadmap.md"
    # A service preview must not render even an empty snapshot.
    preview = call(2, a, dry_run=True)
    assert (preview["result"]["inserted"], view.exists()) == (1, False)
    result = call(1, a)["result"]
    # Catch rendering stale rows or treating an invalid path as a generic request failure.
    assert (result["render"]["status"], "base-api" in view.read_text(), call(3, a.parent)["error"]["code"]) == ("rendered", True, "FOLD_ERROR")


def test_clients(tmp_path, capsys):
    client = AsyncMock()
    client.call.return_value = {"updated": 7}
    server = ClutchMCPServer(service_client=client, default_cwd=tmp_path)
    server.dispatch("tools/call", dict(name="clutch_roadmap_fold", arguments=dict(paths=["one.md"])))
    # Reject misrouting through roadmap.upsert or dropping paths.
    client.call.assert_awaited_once_with("roadmap.fold", dict(paths=["one.md"], dry_run=False))
    args = ["roadmap", "fold", "docs/p.md", "--dry-run", "--milestone", "Next", "--workspace", "ws"]
    status = main(args, cwd=tmp_path, service_client=client)
    # Catch resolving against the process cwd or losing CLI flags and service output.
    client.call.assert_awaited_with("roadmap.fold", dict(paths=[str(tmp_path / "docs/p.md")], dry_run=True, milestone="Next", workspace=str(tmp_path / "ws")))
    client.call.side_effect = service.ServiceError("bad")
    assert (status, json.loads(capsys.readouterr().out), main(args, cwd=tmp_path, service_client=client)) == (0, {"updated": 7}, 2)


def test_fold_after_handoff(plans, monkeypatch):
    db, a, b, w, kw = plans
    monkeypatch.setattr(service, "fold_documents", partial(fold.fold_documents, specs_dir=kw["specs_dir"]))
    dispatcher = service.ServiceDispatcher(db)

    def rpc(method, **params):
        return dispatcher.dispatch(dict(id=str(params), method=method, params=params))

    row = rpc("roadmap.fold", paths=[str(a)])["result"]["rows"][0]
    ticket = rpc(
        "ticket.upsert",
        project_id=db.get_project(slug="proj-a")["id"],
        stem=row["stem"],
        source_kind="roadmap",
        source_row_id=row["row_id"],
        kind="feature",
        priority="P1",
        state="confirmed",
        base_sha="base",
        spec={},
        fence=[],
        boundary=[],
        review_status="approve",
    )["result"]
    tid = ticket["ticket_id"]
    args = dict(ticket_id=tid, attempt_no=1, rev=1, worktree_path="tree", branch_sha="base")
    rpc("handoff.record", **args, stage="implement", status="running", rung="implement", payload={})
    args.update(outcome="ok", summary="done", rejected_simpler_approach="needed", verification_ran=["test"])
    for bad in [dict(outcome="bad"), dict(attempt_no=0), dict(summary=" "), dict(verification_ran="test"), dict(findings="bad"), dict(evidence_call_id=1)]:
        # Invalid worker messages cannot release a running row for replacement.
        assert rpc("worker.handoff", **(args | bad))["error"]["code"] == "INVALID_REQUEST"
    a.write_text(a.read_text().replace("first", "after"))
    preview = rpc("roadmap.fold", paths=[str(a)], dry_run=True)["result"]
    rpc("worker.handoff", **args)
    committed = rpc("roadmap.fold", paths=[str(a)], milestone="Next")["result"]
    # A completed attempt must not protect a row forever.
    assert (preview["preserved_in_flight"], committed["updated"], committed["stale_plan_tickets"], committed["rows"][0]["milestone"]) == (["proj-a:base-api"], 1, [tid], "Next")


@pytest.mark.asyncio
async def test_fold_service_restart(plans, tmp_path, monkeypatch):
    db, a, b, w, kw = plans
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(service, "fold_documents", partial(fold.fold_documents, specs_dir=kw["specs_dir"]))
    socket = tmp_path / "socket"
    runner = service.StateService(tmp_path / "state", socket, server_factory=AsyncMock(return_value=Mock(wait_closed=AsyncMock())), chmod=Mock())
    runner.db.connect = lambda _: duckdb.connect(":memory:")

    async def transport(path, line, timeout):
        if runner.stopping.is_set():
            raise service.ServiceUnavailable()
        return runner.dispatcher.dispatch_line(line)

    client = service.ServiceClient(socket, transport=transport)
    ready = asyncio.Event()
    runner.chmod.side_effect = lambda *_: ready.set()
    task = asyncio.create_task(runner.run())
    await ready.wait()
    installer = AsyncMock()
    installer.run.return_value = (0, "", "")

    async def restart(path, line, timeout):
        return service.ServiceDispatcher(db).dispatch_line(line)

    async def spawn_after_drain(delay):
        await task

    def start(*args, **kwargs):
        client.transport = restart

    client.spawn = start
    socket.touch()
    args = dict(service_client=client, source="1.2.3", exec_=installer, env={}, socket_path=socket, sleep=spawn_after_drain)
    try:
        result = await service.upgrade_self(**args)
        preview = await client.call("roadmap.fold", dict(paths=[str(a)], dry_run=True))
        # Reject directing a fold to the drained service with no registered projects.
        assert (result["was_running"], result["target"], preview["rows"][0]["content"]) == (True, "clutchwork==1.2.3", "first")
    finally:
        runner.stopping.set()
        await task
    with pytest.raises(service.ServiceError, match="Timed out"):
        await service.upgrade_self(**args, drain_timeout=0)
    client.call = AsyncMock(side_effect=service.ServiceUnavailable())
    installer.run.return_value = (1, "", "offline")
    with pytest.raises(service.ServiceError, match="offline"):
        await service.upgrade_self(**(args | dict(source=str(tmp_path))))
