"""Drive the bundled app with snapshots obtained from the real workspace service."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration test that builds workspace snapshots from a real StateService through the MCP clutch_app_snapshot tool, for all projects and for one selected project, then drives the bundled dashboard app with them in node.
# relates: [clutch/mcp.py, clutch/service.py, dev.py]
# owner: engine
# verified: 3ac49019
# hash: f22e16751dcad02807e3be1e79b8d86791e22dfa1ef2ba8429c4077eb419b59c

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

import dev
from clutch.mcp import ClutchMCPServer
from clutch.service import ServiceClient, StateService

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_workspace_dashboard(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    service = StateService(tmp_path / "state.duckdb", Path("dashboard.sock"))
    await service.start()
    try:
        db = service.db
        for slug in ("proj-a", "proj-b"):
            project = db.register_project(slug=slug, root_path=tmp_path / slug)
            row = db.add_impromptu_row(project=slug, stem="urgent", content="first")
            db.upsert_roadmap_row(project=slug, milestone="later", stem="planned", content="second")
        ticket = db.upsert_ticket(
            project_id=project["id"],
            stem="urgent",
            source_kind="impromptu",
            source_row_id=row["row_id"],
            kind="feature",
            priority="P1",
            base_sha="base",
            spec={"goal": "deliver"},
            fence=["src"],
            boundary={},
        )
        for stage, payload in [
            ("run_record", dict(summary="built feature", outcome="ok")),
            ("checks", dict(passed=True, commands=["verify build"])),
            ("review", dict(verdict="approve", summary="reviewed build")),
        ]:
            db.record_handoff(ticket_id=ticket["ticket_id"], attempt_no=1, rev=1, worktree_path=tmp_path, branch_sha="branch", stage=stage, status="completed", rung="default", payload=payload)
        server = ClutchMCPServer(default_cwd=tmp_path, last_repo_path=tmp_path / "last", service_client=ServiceClient(service.socket_path, db_path=db.path))
        snapshots = []
        for selector in (None, "proj-b"):
            reply = await asyncio.to_thread(server.dispatch, "tools/call", dict(name="clutch_app_snapshot", arguments=dict(project=selector)))
            snapshots.append(reply["structuredContent"])
            ws = snapshots[-1]["workspace"]
            # Wrong: reverse the queue order, stick to one project, or omit the recorded stages.
            assert ws["queueOrder"] == ["impromptu", "roadmap"]
            assert [r["project"] for r in ws["queues"]["impromptu"]] == (["proj-b"] if selector else ["proj-a", "proj-b"])
            assert {a["stage"] for a in ws["tickets"][0]["artifacts"]} == {"run_record", "checks", "review"}
    finally:
        await service.stop()
    bundle = dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")
    subprocess.run(["node", str(ROOT / "tests/mcp_app_dashboard_workspace.js"), str(bundle)], input=json.dumps(snapshots), text=True, check=True, timeout=20)
