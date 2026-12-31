"""Exercise the bundled browser client with real loopback responses."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end check of the StateService loopback HTTP viewer: it serves the bundled dashboard, manifest, health, snapshot and artifact routes, rejects writes and foreign hosts, keeps local paths out of responses, and renders the result in node.
# relates: [clutch/service.py, dev.py]
# owner: engine
# verified: 3a651bf0
# hash: 59dd08a3548e3254893df59d8288c35e9b661907e1d1550a0a69b5d262941b71

import asyncio
import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import dev
from clutch.service import ServiceClient, StateService

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_remote_dashboard(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bundle = dev.build_ui_bundle(root=ROOT, out=tmp_path / "dashboard.html")
    service = StateService(tmp_path / "state.duckdb", Path("viewer.sock"), http_addr="127.0.0.1:0", ui_html_path=bundle)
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
        tid = ticket["ticket_id"]
        for stage, payload in [
            ("run_record", dict(summary="built feature", outcome="ok")),
            ("checks", dict(passed=True, commands=["verify build"])),
            ("review", dict(verdict="approve", summary="reviewed build")),
        ]:
            db.record_handoff(ticket_id=tid, attempt_no=1, rev=1, worktree_path=tmp_path, branch_sha="branch", stage=stage, status="completed", rung="default", payload=payload)
        url = urlsplit((await ServiceClient(service.socket_path, db_path=db.path).ping())["http_url"])

        async def request(path, method="GET", host=url.netloc):
            reader, writer = await asyncio.open_connection(url.hostname, url.port)
            writer.write(f"{method} {path} HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
            head, body = (await reader.read()).split(b"\r\n\r\n")
            writer.close()
            await writer.wait_closed()
            return int(head.split()[1]), body

        routes = ["/", "/manifest.webmanifest", "/api/health", "/api/snapshot", "/api/snapshot?project=proj-b", f"/api/tickets/{tid}/artifacts"]
        results = [await request(path) for path in routes]
        # Wrong: route everything to HTML, allow writes or trust arbitrary hostnames.
        assert [code for code, _ in results] + [(await request("/api/snapshot", "POST"))[0], (await request("/api/snapshot", host="evil.example"))[0]] == [200] * 6 + [405, 403]
        html, manifest, health, all_projects, selected, artifacts = [body for _, body in results]
        # Wrong: serve the unmodified bundle, expose service paths or omit DB artifacts.
        assert (
            b'name="viewport"' in html,
            b'rel="manifest"' in html,
            json.loads(manifest)["start_url"],
            json.loads(health),
            sorted(a["stage"] for a in json.loads(artifacts)["artifacts"]),
            str(tmp_path).encode() in b"".join([all_projects, selected, artifacts]),
        ) == (True, True, "/", {"status": "ok"}, ["checks", "review", "run_record"], False)
    finally:
        await service.stop()
    subprocess.run(["node", str(ROOT / "tests/http_viewer_dashboard.js"), str(bundle)], input=b"[" + all_projects + b"," + selected + b"]", check=True, timeout=20)
