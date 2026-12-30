# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end check of unified serve against a real git repo: an impromptu row preempts the queue while a run is active, stale revisions are refreshed onto the new base, and all three tickets merge cleanly onto main.
# relates: [clutch/git.py, clutch/lockfile.py, clutch/pipeline.py, clutch/seams.py, clutch/statedb.py, clutch/unified_serve.py]
# owner: engine
# verified: 86e3c09f
# hash: 3773afd54a9df59ba780989194b1bfbc3aebd090a3f0f59d3f0a5593fb848ae2
import asyncio
import os
from datetime import UTC, datetime

import pytest

from clutch import pipeline as p
from clutch.git import Git
from clutch.lockfile import CommitLock
from clutch.seams import SubprocessExec
from clutch.statedb import StateDB
from clutch.unified_serve import UnifiedServe
from tests.unit.test_fileless_handoff_store import TEXT


@pytest.mark.asyncio
async def test_fileless_preemption_and_refresh(tmp_path):
    repo = tmp_path / "target"
    repo.mkdir()
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(tmp_path),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Worker",
        GIT_AUTHOR_EMAIL="worker@example.org",
        GIT_COMMITTER_NAME="Engine",
        GIT_COMMITTER_EMAIL="engine@example.org",
    )
    exec_ = SubprocessExec()
    git = Git(exec_, env=env, timeout=30, commit_lock=CommitLock(tmp_path, clock=lambda: datetime.now(UTC), sleep=asyncio.sleep))
    await git.init(repo, branch="main")
    (repo / "a.py").write_text("value = 0\n")
    await git.add(repo, ["a.py"])
    base = await git.commit(repo, "initial")
    entered, release = asyncio.Event(), asyncio.Event()
    authored = []
    implemented = []

    async def author(stem, **kwargs):
        authored.append(stem)
        return TEXT.replace("- earlier\n## Runs before\n- later", "none").replace("app.py", f"{stem[0]}.py").replace(f"## Context\n- {stem[0]}.py", "## Context\n- a.py")

    async def req(**kwargs):
        return p.RequisitionResult(verdict="approve", summary="ready")

    async def implement(ticket, revision, worktree, context, **kwargs):
        assert not (worktree / "tickets").exists()
        stem = ticket["stem"]
        if stem == "charlie":
            # A dispatch-only check would leave beta approved until its own turn.
            beta = db.get_ticket(project_id=pid, stem="beta")
            assert db.get_ticket_revision(ticket_id=beta["ticket_id"])["review_status"] == "needs_refresh"
        implemented.append((stem, revision["rev"], revision["base_sha"], context))
        if stem == "alpha":
            entered.set()
            await release.wait()
        (worktree / f"{stem[0]}.py").write_text("value = 1\n")
        await git.add(worktree, [f"{stem[0]}.py"])
        await git.commit(worktree, "worker")
        return p.WorkerHandoffPayload(outcome="ok", summary="changed", rejected_simpler_approach="unchanged value")

    async def review(**kwargs):
        return p.ReviewResult(verdict="approve", summary="checked")

    with StateDB(tmp_path / "state.duckdb") as db:
        pid = db.register_project(slug="demo", root_path=repo)["id"]
        for stem in ["alpha", "beta"]:
            db.upsert_roadmap_row(project="demo", stem=stem, milestone="now", content=f"{stem[0]}.py")
        serve = UnifiedServe(db=db, git=git, exec_=exec_, worktrees_root=tmp_path / "trees", author_fn=author, req_review_fn=req, implement_fn=implement, code_review_fn=review, max_runs=1)
        assert (await serve.step()).dispatched
        await entered.wait()
        db.add_impromptu_row(project="demo", stem="charlie", content="c.py")
        await serve.step()
        # The spare author slot is available even with a full execution slot.
        assert authored == ["alpha", "beta", "charlie"]
        release.set()
        results = await serve.run_until_idle()
        assert [(o.stem, o.state) for o in results] == [("alpha", "merged"), ("charlie", "merged"), ("beta", "merged")]
        a, c, b = [o.merged_sha for o in results]
        # Reject a stale checkout, a full re-author, or refreshing before c lands.
        assert implemented == [("alpha", 1, base, ["value = 0\n"]), ("charlie", 2, a, ["value = 1\n"]), ("beta", 2, c, ["value = 1\n"])]
        tid = db.get_ticket(project_id=pid, stem="beta")["ticket_id"]
        assert [(r["review_status"], r["base_sha"]) for r in db.list_ticket_revisions(ticket_id=tid)] == [("needs_refresh", base), ("approve", c)]
        assert [(r["stem"], r["state"]) for r in db.list_roadmap_rows() + db.list_impromptu_rows()] == [("alpha", "merged"), ("beta", "merged"), ("charlie", "merged")]
        # Check main's entire ancestry, not just the commits with ticket trailers.
        assert [await git.rev_parse(repo, f"main~{i}") for i in range(4)] == [b, c, a, base]
        assert await git.merged_tickets(repo) == [(a, "demo:alpha"), (c, "demo:charlie"), (b, "demo:beta")]
        assert {f.name for f in repo.iterdir()} == {".git", "a.py", "b.py", "c.py"}
        assert await git.status_porcelain(repo) == ""
