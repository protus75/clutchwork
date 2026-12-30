# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: End-to-end check that UnifiedServe runs tickets from several real git projects in parallel, unlocks a cross-project dependent only after its dependency merges, and leaves each main clean with correct squash-merge trailers, treating the clutch checkout as an ordinary target.
# relates: [clutch/git.py, clutch/lockfile.py, clutch/pipeline.py, clutch/seams.py, clutch/service.py, clutch/statedb.py, clutch/unified_serve.py]
# owner: engine
# verified: 882808aa
# hash: 98d7e46a52ec743196cd71f791935ceec2f8785e987d6aa8a5f744bd5b7a56f7
import asyncio
import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from clutch import pipeline, service
from clutch.git import Git
from clutch.lockfile import CommitLock
from clutch.seams import SubprocessExec
from clutch.statedb import StateDB
from clutch.unified_serve import UnifiedServe
from tests.unit.test_unified_serve import DRAFT


@pytest.mark.asyncio
async def test_parallel_projects(tmp_path, monkeypatch):
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(tmp_path),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Worker",
        GIT_AUTHOR_EMAIL="worker@example.org",
        GIT_COMMITTER_NAME="Engine",
        GIT_COMMITTER_EMAIL="engine@example.org",
    )
    implementing = asyncio.Event()
    workers = set()
    paths = {"base-api": "api.py", "independent": "ui.py", "consumer": "consumer.py", "branch-change": "clutch/__init__.py"}
    projects = {"base-api": "proj-a", "independent": "proj-b", "consumer": "proj-b", "branch-change": "clutch-dev"}

    class Executor(SubprocessExec):
        async def run(self, argv, **kwargs):
            if argv[0] not in ("git", "true"):
                pytest.fail(f"unexpected service or upgrade command {argv}")
            return await super().run(argv, **kwargs)

    executor = Executor()
    monkeypatch.setattr(SubprocessExec, "replace", AsyncMock())
    monkeypatch.setattr(service, "upgrade_self", AsyncMock())
    monkeypatch.setattr(service.ServiceClient, "ping", AsyncMock())
    git = Git(executor, env=env, timeout=30, commit_lock=CommitLock(tmp_path, clock=lambda: datetime.now(UTC), sleep=asyncio.sleep))
    with StateDB(tmp_path / "state.duckdb") as db:
        ids = {}
        for slug in sorted(set(projects.values())):
            repo = tmp_path / slug
            repo.mkdir()
            await git.init(repo, branch="main")
            (repo / "app.py").touch()
            files = ["app.py"]
            if slug == "clutch-dev":
                (repo / "clutch").mkdir()
                (repo / "clutch/__init__.py").write_text("old = True\n")
                (repo / "pyproject.toml").write_text('[project]\nname = "clutchwork"\n')
                files.extend(["clutch/__init__.py", "pyproject.toml"])
            await git.add(repo, files)
            await git.commit(repo, "initial")
            ids[slug] = db.register_project(slug=slug, root_path=repo, check_profile={"test_argv": ["true"]})["id"]
        for stem, slug in projects.items():
            db.add_impromptu_row(project=slug, stem=stem, content=paths[stem], depends_on=["proj-a:base-api"] if stem == "consumer" else [])

        async def author(stem, **kwargs):
            draft = DRAFT.replace("## Scope fence\n- app.py", "## Scope fence\n- " + paths[stem])
            if stem == "consumer":
                # A row becoming confirmed is too early to unlock its dependent.
                assert db.get_ticket(project_id=ids["proj-a"], stem="base-api")["state"] == "merged"
                return draft.replace("none", "- proj-a:base-api")
            return draft

        reviewed = {}

        async def implement(ticket, worktree, **kwargs):
            stem = ticket["stem"]
            if stem in ("base-api", "independent"):
                workers.add(stem)
                if len(workers) == 2:
                    implementing.set()
                await implementing.wait()
                assert db.get_ticket(project_id=ids["proj-b"], stem="consumer") is None
            (worktree / paths[stem]).write_text(f'name = "{stem}"\n')
            await git.add(worktree, [paths[stem]])
            reviewed[stem] = await git.commit(worktree, "worker")
            return pipeline.WorkerHandoffPayload(outcome="ok", summary="changed", rejected_simpler_approach="missing name")

        serve = UnifiedServe(
            db=db,
            git=git,
            exec_=executor,
            env=env,
            worktrees_root=tmp_path / "trees",
            author_fn=author,
            implement_fn=implement,
            max_runs=3,
            req_review_fn=AsyncMock(return_value=pipeline.RequisitionResult(verdict="approve", summary="ready")),
            code_review_fn=AsyncMock(return_value=pipeline.ReviewResult(verdict="approve", summary="checked")),
        )
        async with asyncio.timeout(30):
            outcomes = await serve.run_until_idle()
        # Reject skipped work, stale queue state and duplicate merges.
        rows = db.list_impromptu_rows()
        assert sorted((r["stem"], r["state"]) for r in rows) == [(s, "merged") for s in sorted(paths)], outcomes
        assert workers == {"base-api", "independent"}
        consumer = db.get_ticket(project_id=ids["proj-b"], stem="consumer")
        assert db.get_ticket_revision(ticket_id=consumer["ticket_id"])["spec"]["depends"] == ["proj-a:base-api"]
        for slug in ids:
            repo = tmp_path / slug
            expected = [row for row in rows if row["project_slug"] == slug]
            # Validate main itself, including ancestry and trailers, not just the worktrees.
            assert await git.status_porcelain(repo) == "" and not (repo / "tickets").exists()
            assert (await git._run(repo, "rev-list", "--count", "main")).strip() == str(len(expected) + 1)
            for row in expected:
                stem = row["stem"]
                assert (repo / paths[stem]).read_text() == f'name = "{stem}"\n'
                body = await git._run(repo, "show", "-s", "--format=%B", row["merged_sha"])
                assert body.splitlines()[2:5] == [f"Clutch-Ticket: {slug}:{stem}", f"Clutch-Row: impromptu#{row['row_id']}", f"Clutch-Reviewed-Sha: {reviewed[stem]}"]
        # The Clutch checkout is just another target.
        executor.replace.assert_not_called()
        service.upgrade_self.assert_not_called()
        service.ServiceClient.ping.assert_not_called()
