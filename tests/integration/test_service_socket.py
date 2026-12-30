# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Integration test that auto-starts the state service over a Unix socket, runs concurrent RPCs for two projects, kills and restarts it, and checks recovery, persisted state and untouched repos.
# relates: [clutch/seams.py, clutch/service.py, clutch/statedb.py]
# owner: engine
# verified: 078d4c5d
# hash: d52b97e72125db18e1af86566972a89518f6997a1b52da53c7c526fbb9265a37
import asyncio
import os
import signal
import stat
from pathlib import Path

import pytest

from clutch.seams import spawn_detached
from clutch.service import ServiceClient
from clutch.statedb import StateDB


@pytest.mark.asyncio
async def test_restart(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    repos = [tmp_path / "repo_a", tmp_path / "repo_b"]
    for repo in repos:
        repo.mkdir()
        assert sorted(p.relative_to(repo) for p in repo.rglob("*")) == []
    db = tmp_path / "state.duckdb"
    socket = Path("s.sock")
    pid = None

    def spawn(argv, **kwargs):
        nonlocal pid
        pid = spawn_detached(argv, **kwargs)
        return pid

    client = ServiceClient(socket, db_path=db, spawn=spawn)

    async def work(repo, status):
        rpc = ServiceClient(socket, db_path=db)
        project = await rpc.call("project.register", dict(slug=repo.name, root_path=str(repo)))
        ticket = await rpc.call("ticket.upsert", dict(project_id=project["id"], stem="shared", source_kind="row", priority="P1", kind="bug", spec={}, fence=[], boundary={}, base_sha=repo.name))
        tid = ticket["ticket_id"]
        await rpc.call(
            "handoff.record", dict(ticket_id=tid, attempt_no=2, rev=1, worktree_path=str(tmp_path / "work"), branch_sha="abc", stage="review", status=status, rung="high", payload={"repo": repo.name})
        )
        verdict = await rpc.call("verdict.apply", dict(project_id=project["id"], ticket_id=tid, expected_rev=1, action="confirm"))
        return project, tid, verdict["verdict_id"]

    try:
        ping = await client.ping(ensure_started=True)
        assert ping["pid"] == pid
        assert ping["status"] == "ok"
        assert stat.S_IMODE(socket.stat().st_mode) == 0o600
        results = await asyncio.gather(work(repos[0], "running"), work(repos[1], "completed"))
        events = await client.call("events.list")
        assert len(events) == 9
        os.kill(pid, signal.SIGKILL)
        await asyncio.to_thread(os.waitpid, pid, 0)
        pid = None
        assert socket.exists()
        restarted = await client.ping(ensure_started=True)
        assert restarted["pid"] == pid
        assert restarted["recovery"] == {"interrupted_attempts": 1, "last_event_seq": 10}
        assert await client.call("project.list") == [row[0] for row in results]
        for project, tid, _ in results:
            (ticket,) = await client.call("ticket.list", dict(project_id=project["id"]))
            assert (ticket["ticket_id"], ticket["state"]) == (tid, "confirmed")
        after = await client.call("events.list")
        assert after[:-1] == events
        assert after[-1]["event_type"] == "service_recovered"
    finally:
        if pid:
            try:
                await client.call("shutdown", ensure_started=False)
            except Exception:
                os.kill(pid, signal.SIGKILL)
                raise
            finally:
                await asyncio.to_thread(os.waitpid, pid, 0)
    with StateDB(db) as state, state.transaction() as conn:
        assert dict(conn.execute("SELECT ticket_id,status FROM attempts").fetchall()) == {results[0][1]: "interrupted", results[1][1]: "completed"}
        assert dict(conn.execute("SELECT ticket_id,verdict_id FROM verdicts").fetchall()) == {row[1]: row[2] for row in results}
    for repo in repos:
        assert sorted(p.relative_to(repo) for p in repo.rglob("*")) == []
