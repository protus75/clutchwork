"""Exercise explicit document folds over the real workspace socket."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end test of the clutch_roadmap_fold MCP tool over a real workspace service socket. It covers routing rows across projects, document provenance hashes, rendering the workspace roadmap view, marking tickets stale_plan after a doc edit, and requiring a second review before refresh.
# relates: [clutch/fold.py, clutch/mcp.py, clutch/pipeline.py, clutch/service.py, clutch/unified_serve.py, clutch/workspace.py, tests/git_fake.py]
# owner: engine
# verified: 30698958
# hash: d2fb33d5f6d2250c8b07297ddf71bd439070647dbc6e170fd566c3b534ae28eb

import asyncio
import hashlib
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import duckdb
import pytest

from clutch import pipeline
from clutch.fold import load_facet, load_trigger
from clutch.mcp import ClutchMCPServer
from clutch.service import ServiceClient, StateService
from clutch.unified_serve import UnifiedServe
from clutch.workspace import check_digest
from tests.git_fake import GitFake
from tests.unit.test_unified_serve import DRAFT


@pytest.mark.asyncio
async def test_workspace_fold(tmp_path, monkeypatch):
    # Catch a missing shipped alias or single-project-only roadmap instructions.
    assert "phase" in load_facet("type/plan").body and "Multi-project workspace routing" in load_facet("type/roadmap").body and load_trigger("fold").metadata["aliases"] == ["fold"]
    monkeypatch.chdir(tmp_path)
    a, b, ws = [tmp_path / name for name in ("proj-a", "proj-b", "workspace")]
    for root in (a, b, ws):
        (root / "docs").mkdir(parents=True)
    (a / "app.py").write_text("source")
    (a / ".clutch").mkdir()
    index = a / ".clutch/index.duckdb"
    with duckdb.connect(str(index)) as conn:
        conn.execute("CREATE TABLE files AS SELECT 'app.py' path")
        conn.execute("CREATE TABLE chunks AS SELECT 'app.py' path,'app.py::payload' selector,'Webhooks' text")
    index.chmod(0o444)
    webhook = a / "docs/webhook-plan.md"
    ui = b / "docs/ui-plan.md"
    cross = ws / "docs/cross-plan.md"
    header = "| # | Stem | Phase | Kind | P | Depends on | Content |\n|---|---|---|---|---|---|---|\n"
    webhook.write_text("# Webhooks\n" + header + "| 7 | webhook-payload | Launch | feature | P1 | | send body |\n")
    ui.write_text("# UI\n" + header + "| 7 | display | Launch | feature | P1 | proj-a:webhook-payload | render body |\n")
    cross.write_text("""# Launch
| # | Project | Stem | Owner | Kind | P | Depends on | Runs before | Content |
|---|---|---|---|---|---|---|---|---|
| 8 | proj-b | rollout | ops | chore | P2 | display | | enable |
""")
    # Relative socket keeps the Unix address short even with a long pytest base directory.
    service = StateService(tmp_path / "state.duckdb", Path("fold.sock"), workspace_dir=ws)
    await service.start()
    try:
        client = ServiceClient(service.socket_path)
        server = ClutchMCPServer(service_client=client)
        for root in (a, b):
            await client.call("project.register", dict(slug=root.name, root_path=str(root)))

        async def call(*paths):
            response = await asyncio.to_thread(server.dispatch, "tools/call", dict(name="clutch_roadmap_fold", arguments=dict(paths=list(map(str, paths)))))
            return response["structuredContent"]

        await call(webhook, ui, cross)
        rows = await client.call("roadmap.list")
        # Reject collapsing equal local numbers or routing workspace work to the first project.
        assert [(r["project_slug"], r["stem"], r["depends_on"]) for r in rows] == [
            ("proj-a", "webhook-payload", []),
            ("proj-b", "display", ["proj-a:webhook-payload"]),
            ("proj-b", "rollout", ["display"]),
        ]
        sources = await client.call("doc_provenance.list")
        # Catch hashes attached to the wrong project, heading or row.
        assert [(s["row_id"], s["doc_path"], s["heading"], s["content_hash"]) for s in sources] == [
            (r["row_id"], str(path), title, hashlib.sha256(path.read_bytes()).hexdigest()) for r, path, title in zip(rows, (webhook, ui, cross), ("Webhooks", "UI", "Launch"))
        ]
        view = ws / "roadmap.md"
        # A clean digest alone could describe an empty view.
        assert (check_digest(view, "roadmap")["status"], "proj-a:webhook-payload" in view.read_text()) == ("clean", True)
        row = rows[0]
        review = AsyncMock(return_value=pipeline.RequisitionResult(verdict="approve", summary="valid"))
        git = GitFake(rev_parse="base")
        author = AsyncMock(return_value=DRAFT)
        ticket = await pipeline.author_and_review(
            db=service.db, git=git, project_id=row["project_id"], stem=row["stem"], source_kind="roadmap", source_row_id=row["row_id"], author_fn=author, review_fn=review, state="confirmed"
        )
        webhook.write_text(webhook.read_text().replace("send body", "send signed body"))
        await call(webhook)
        changed = (await client.call("roadmap.list"))[0]
        tid = ticket["ticket_id"]
        stale = await client.call("ticket.revision", dict(ticket_id=tid))
        # Reject stale render, row replacement or relying on a git diff for invalidation.
        assert (changed["row_id"], "send signed body" in view.read_text(), stale["review_status"]) == (row["row_id"], True, "stale_plan")
        serve = UnifiedServe(db=service.db, git=git, exec_=Mock(), worktrees_root=tmp_path, author_fn=author, req_review_fn=review, implement_fn=AsyncMock(), code_review_fn=AsyncMock())
        await serve.refresh_revision(tid)
        fresh = await client.call("ticket.revision", dict(ticket_id=tid))
        # An in-place approval without a second review must fail.
        assert (review.await_count, fresh["rev"], fresh["review_status"]) == (2, 2, "approve")
    finally:
        await service.stop()
