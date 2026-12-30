# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end test of a fileless ticket run against a real git repo and state service: the first attempt fails checks, then diagnosis, rework, a passing retry and a single squash merge with no leftover bookkeeping.
# relates: [clutch/evidence/store.py, clutch/git.py, clutch/lockfile.py, clutch/mcp.py, clutch/pipeline.py, clutch/seams.py, clutch/service.py]
# owner: engine
# verified: cbd550a3
# hash: 5cd03006dcfdcbda44b57dfc5f4895afddc953f536501d61ce398723a8183d67
import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from clutch import pipeline as p
from clutch.evidence.store import EvidenceStore
from clutch.git import Git, GitError
from clutch.lockfile import CommitLock
from clutch.mcp import ClutchMCPServer
from clutch.seams import LocalFileSystem, SubprocessExec
from clutch.service import ServiceClient, StateService
from clutch.workspace import CheckProfile
from tests.unit.test_fileless_handoff_store import TEXT


@pytest.mark.asyncio
async def test_fileless_retry(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    repo = tmp_path / "target"
    repo.mkdir()
    state = tmp_path / "state"
    state.mkdir()
    fs = LocalFileSystem()
    evidence = EvidenceStore(state, fs, fs.read_bytes, fs.size, str)
    exec_ = SubprocessExec()
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(tmp_path),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Worker",
        GIT_AUTHOR_EMAIL="worker@example.org",
        GIT_COMMITTER_NAME="Engine",
        GIT_COMMITTER_EMAIL="engine@example.org",
    )
    git = Git(exec_, env=env, timeout=30, commit_lock=CommitLock(state, clock=lambda: datetime.now(UTC), sleep=asyncio.sleep))
    await git.init(repo, branch="main")
    (repo / "app.py").write_text("name = 'original'\n")
    (repo / "check.py").write_text("from app import name\nassert name == 'project'\n")
    await git.add(repo, ["app.py", "check.py"])
    base = await git.commit(repo, "initial")
    service = StateService(state / "state.duckdb", Path("s.sock"))
    await service.start()
    try:
        client = ServiceClient(service.socket_path, db_path=service.db.path)
        server = ClutchMCPServer(service_client=client)
        project = await client.call("project.register", dict(slug="demo", root_path=str(repo), check_profile=CheckProfile(gate_argv=[sys.executable, "-B", "check.py"]).model_dump()))
        row = await client.call("impromptu.add", dict(project="demo", stem="name", content="Return project name"))
        draft = TEXT.replace("- earlier\n## Runs before\n- later", "none").replace("python app.py", "python check.py")
        heads = []

        async def author(*, project, stem, base_sha, source_kind, source_row_id, sibling_stems):
            return draft

        async def req(*, project, stem, base_sha, ticket_text):
            return p.RequisitionResult(verdict="approve", summary="ready", raw_output=b"request")

        async def worker(*, ticket, revision, attempt_no, worktree, branch, context, lessons):
            # Detect leaked bookkeeping and a retry based on the failed branch.
            assert {f.name for f in worktree.iterdir()} == {".git", "app.py", "check.py"}
            assert context == ["name = 'original'\n"]
            name = "project" if lessons == ["use full name"] else "proj"
            (worktree / "app.py").write_text(f"name = {name!r}\n")
            await git.add(worktree, ["app.py"])
            heads.append(await git.commit(worktree, "worker edit"))
            args = dict(
                ticket_id=ticket["ticket_id"],
                attempt_no=attempt_no,
                rev=revision["rev"],
                worktree_path=str(worktree),
                branch_sha=heads[-1],
                outcome="ok",
                summary=name,
                rejected_simpler_approach="constant original fails",
            )
            reply = await asyncio.to_thread(server.dispatch, "tools/call", dict(name="clutch_worker_handoff", arguments=args))
            # Reject an MCP error response before reading a missing record.
            assert reply["structuredContent"]["stage"] == "run_record"

        async def diagnose(*, ticket, revision, handoffs, worktree, branch_sha):
            return p.DiagnosisResult(root_cause="abbreviated", action="rework", summary="wrong name", lessons=["use full name"], raw_output=b"cause")

        async def rework(*, ticket, revision, handoffs, diagnosis, worktree, branch_sha):
            return p.ReworkResult(ticket_text=draft.replace("Return the", "Return the full"), summary="clarified", raw_output=b"edit")

        async def review(*, ticket, revision, run_record, checks, diff, branch_sha):
            return p.ReviewResult(verdict="approve", summary="correct", raw_output=b"approval")

        result = await p.run_fileless_ticket(
            db=service.db,
            git=git,
            exec_=exec_,
            worktrees_root=state / "trees",
            project_id=project["id"],
            stem="name",
            source_row_id=row["row_id"],
            author_fn=author,
            req_review_fn=req,
            implement_fn=worker,
            diagnose_fn=diagnose,
            rework_fn=rework,
            code_review_fn=review,
            evidence=evidence,
            env=env,
        )
        # Exactly one single-parent commit with the second worker's reviewed SHA.
        main = await git.rev_parse(repo, "main")
        assert (result.state, result.attempts, result.merged_sha, await git._run(repo, "show", "-s", "--format=%P", "main")) == ("merged", 2, main, base + "\n")
        assert (await git._run(repo, "show", "-s", "--format=%B", "main")).strip().splitlines()[-3:] == ["Clutch-Ticket: demo:name", "Clutch-Row: impromptu#1", f"Clutch-Reviewed-Sha: {heads[1]}"]
        # Clean status alone misses committed bookkeeping and a discarded fix.
        assert (await git.status_porcelain(repo), set(await git.ls_files(repo)), (repo / "app.py").read_text()) == ("", {"app.py", "check.py"}, "name = 'project'\n")
        assert not (repo / "tickets").exists() and not (state / "trees" / "demo" / "name").exists()
        with pytest.raises(GitError):
            await git.rev_parse(repo, "refs/heads/clutch/name")
        selector = dict(ticket_id=result.ticket_id)
        revisions = await client.call("ticket.revisions", selector)
        # Detect overwritten revisions, dropped handoffs, premature review or stale evidence.
        assert [(r["rev"], r["base_sha"]) for r in revisions] == [(1, base), (2, base)]
        records = {(r["attempt_no"], r["stage"]): r["payload"] for r in await client.call("handoff.list", selector)}
        assert set(records) == {(1, "run_record"), (1, "checks"), (1, "diagnosis"), (1, "rework"), (2, "run_record"), (2, "checks"), (2, "review")}
        assert [(records[i, "run_record"]["summary"], records[i, "checks"]["passed"]) for i in (1, 2)] == [("proj", False), ("project", True)]
        refs = [revisions[0]["spec"]["requisition"], records[1, "diagnosis"], records[1, "rework"], records[2, "review"]]
        assert [evidence.get_blob(item["evidence_ref"]) for item in refs] == [b"request", b"cause", b"edit", b"approval"]
        (saved,) = await client.call("impromptu.list")
        assert (saved["state"], saved["merged_sha"]) == ("merged", main)
    finally:
        await service.stop()
