"""Fileless candidate selection with in-memory handoffs and simulated worktrees."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for best-of-N Implement panel selection on fileless tickets, covering member worktree and branch naming, ranking by check pass, soft findings and inserted lines, dropped or failed members, cleanup of losing worktrees, panel size limits, and merge-queue integration.
# relates: [clutch/git.py, clutch/pipeline.py, clutch/providers.py, clutch/seams.py, clutch/statedb.py, clutch/unified_serve.py, tests/git_fake.py]
# owner: engine
# verified: e95c344b
# hash: 64848724725e8e42ae0dd077cfa49329460c2a020df4acda0c9719f61bdb52bf

from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import pipeline as p
from clutch.git import GitError
from clutch.providers import ProviderCallError
from clutch.seams import ProcessExec
from clutch.statedb import StateDB
from clutch.unified_serve import UnifiedServe
from tests.git_fake import GitFake

ROOT = Path("worktrees")
TREE = ROOT / "demo" / "fix"
pytestmark = pytest.mark.asyncio


async def test_helpers():
    # Both names must distinguish members, including rejection of negative slots.
    assert p.worktree_dir(ROOT, "demo", "fix", member=2) == TREE.with_name("fix-m2")
    assert p.branch_name("fix", member=2) == "clutch/fix-m2"
    with pytest.raises(ValueError):
        p.worktree_dir(ROOT, "demo", "fix", member=-1)
    with pytest.raises(ValueError):
        p.branch_name("fix", member=-1)
    # Counting headers or ignoring literal ++ content changes these totals.
    assert p.count_inserted_lines("+++ b/a\n+one\n+two") == 2
    assert p.count_inserted_lines("--- a/a\n+++ b/a\n@@ -1 +1,2 @@\n--- old\n+++ text\n+two\n--- a/b\n+++ b/b\n@@ -0,0 +1 @@\n+three") == 3


class Rig:
    def __init__(self, db):
        self.db = db
        self.pid = db.register_project(slug="demo", root_path="/repo", check_profile={"test_argv": ["test"]})["id"]
        db.add_impromptu_row(project="demo", stem="fix", content="change app")
        self.tid = db.upsert_ticket(
            project_id=self.pid,
            stem="fix",
            source_kind="impromptu",
            source_row_id=1,
            kind="feature",
            priority="P1",
            state="confirmed",
            base_sha="base",
            spec={"context": [], "goal": "fix app"},
            fence=["app"],
            boundary={},
            review_status="approve",
        )["ticket_id"]
        self.trees = set()
        self.branches = set()
        self.created = []
        self.failed = set()
        self.outcomes = ["ok"] * 3
        self.soft = [3, 1, 1]
        self.lines = [1, 4, 2]
        self.git = GitFake(
            worktree_add=self.add,
            worktree_remove=self.remove,
            branch_delete=lambda repo, branch: self.branches.remove(branch),
            rev_parse=self.rev,
            diff=lambda tree, base, head: "+a\n" * self.lines[self.slot(tree)],
            diff_names=lambda tree, base, head: [] if not self.lines[self.slot(tree)] else ["app"],
            merge_squash="merged-sha",
        )
        self.exec = Mock(spec=ProcessExec)
        self.exec.run.side_effect = lambda argv, *, cwd, **kw: (int(self.slot(cwd) in self.failed), "", "")
        self.review = AsyncMock(return_value=p.ReviewResult(verdict="approve", summary="approved"))
        self.args = dict(db=db, git=self.git, exec_=self.exec, worktrees_root=ROOT, implement_fn=self.implement)

    def add(self, repo, tree, branch, base):
        self.created.append((tree, branch))
        self.trees.add(tree)
        self.branches.add(branch)

    def remove(self, repo, tree):
        if tree not in self.trees:
            raise GitError([], 1, "", "missing tree")
        self.trees.remove(tree)

    def rev(self, tree, ref):
        if ref.startswith("refs/heads/") and ref.removeprefix("refs/heads/") not in self.branches:
            raise GitError([], 1, "", "missing branch")
        return "base" if ref == "main" else tree.name

    def slot(self, tree):
        return [path for path, branch in self.created].index(tree)

    async def implement(self, *, worktree, **kwargs):
        i = self.slot(worktree)
        if self.outcomes[i] == "drop":
            raise ProviderCallError("worker", "busy", rc=1, stderr_tail="", failure_class="quota")
        return p.WorkerHandoffPayload(outcome=self.outcomes[i], summary=worktree.name, findings=[{"message": "soft"}] * self.soft[i], rejected_simpler_approach="no change fails")

    def handoffs(self):
        return {r["stage"]: r["payload"] for r in self.db.list_stage_handoffs(ticket_id=self.tid)}

    async def select(self):
        return await p.run_implement_best_of_n(**self.args, ticket_id=self.tid, attempt_no=1, panel_size=3)

    async def execute(self, **kwargs):
        return await p.execute_fileless_ticket(**self.args, ticket_id=self.tid, code_review_fn=self.review, **kwargs)

    def serve(self, **kwargs):
        return UnifiedServe(**self.args, author_fn=None, req_review_fn=None, code_review_fn=self.review, **kwargs)


@pytest.fixture
def rig():
    with StateDB(":memory:") as db:
        yield Rig(db)


@pytest.mark.parametrize("failed,lines,winner", [({1}, [1, 2, 5], 2), (set(), [1, 4, 2], 2), (set(), [1, 3, 3], 1)])
async def test_selection_and_retirement(rig, failed, lines, winner):
    # m0 is smallest but noisy. m1 loses on failure or size and wins an exact tie.
    rig.failed, rig.lines = failed, lines
    result = await rig.select()
    pairs = [(TREE.with_name(f"fix-m{i}"), f"clutch/fix-m{i}") for i in range(3)]
    assert rig.created == pairs
    rows = rig.handoffs()
    assert result.kept_index == rows["panel_facts"]["kept_index"] == winner
    for i in range(3):
        # Detect overwritten slots and swapped ranking metrics.
        assert rows[f"run_record:m{i}"]["summary"] == f"fix-m{i}"
        check = rows[f"checks:m{i}"]
        assert (check["soft_findings"], check["inserted_lines"]) == (rig.soft[i], lines[i])
    # Last-writer promotion fails when m1 wins. Each resource must survive only for the winner.
    assert rows["run_record"] == rows[f"run_record:m{winner}"]
    assert rows["checks"] == rows[f"checks:m{winner}"]
    assert rig.trees == {pairs[winner][0]}
    assert rig.branches == {pairs[winner][1]}


async def test_failure_and_drop(rig):
    rig.outcomes[0] = "drop"
    result = await rig.select()
    rows = rig.handoffs()
    # A compacted survivor index would point at m1.
    assert rows["panel_facts"]["dropped"] == [{"index": 0, "failure_class": "quota"}]
    assert result.kept_index == rows["panel_facts"]["kept_index"] == 2
    assert rig.trees == {TREE.with_name("fix-m2")}
    assert rig.branches == {"clutch/fix-m2"}


async def test_failure_and_drop_all(rig):
    rig.outcomes = ["drop"] * 3
    with pytest.raises(p.PipelineError):
        await rig.select()
    # Raising on the first error skips members, raising before cleanup leaks them.
    assert len(rig.created) == 3
    assert not rig.trees and not rig.branches


@pytest.mark.parametrize(
    "outcomes,state", [(["ok", "ok"], "escalated"), (["premise_failed", "incomplete"], "escalated"), (["incomplete"] * 2, "incomplete"), (["drop", "premise_failed"], "premise_failed")]
)
async def test_failure_and_drop_no_pass(rig, outcomes, state):
    rig.outcomes = outcomes
    rig.failed = {0, 1}
    merge = AsyncMock()
    result = await rig.execute(implement_panel_size=2, merge_fn=merge)
    rows = rig.handoffs()
    # Only unanimous surviving terminal results bypass escalation. Never promote a failed slot to Review.
    assert result.state == state
    assert rows["panel_facts"]["kept_index"] is None
    assert rows["checks"]["passed"] is False
    assert rig.exec.run.await_count == outcomes.count("ok")
    rig.review.assert_not_awaited()
    merge.assert_not_awaited()
    assert not rig.trees and not rig.branches


@pytest.mark.parametrize("size", [0, 4])
async def test_merge_queue_limits(rig, size):
    with pytest.raises(ValueError):
        rig.serve(implement_panel_size=size)
    with pytest.raises(ValueError):
        await rig.execute(implement_panel_size=size)


@pytest.mark.parametrize("queued", [False, True])
@pytest.mark.parametrize("options,suffix", [({}, ""), ({"implement_panel_size": 2}, "-m1")])
async def test_merge_queue(rig, queued, options, suffix):
    tree, branch = TREE.with_name("fix" + suffix), "clutch/fix" + suffix
    if queued:
        serve = rig.serve(**options)
        queue = serve.merge_queue(rig.pid)
        queue.merge_fn = AsyncMock(wraps=p.merge_squash)
        lock = serve.host_command_lock(rig.pid)
        locked = []

        def check(*args, **kwargs):
            locked.append(lock.locked())
            return 0, "", ""

        rig.exec.run.side_effect = check
        [result] = await serve.run_until_idle(max_steps=3)
        # Each member must run Check under this project's lock.
        assert locked == [True] * (2 if suffix else 1)
        # Catch bypassing the project queue or supplying the unsuffixed path.
        assert queue.merge_fn.await_args.kwargs["worktree"] == tree
        if suffix:
            assert queue.merge_fn.await_args.kwargs["branch"] == branch
    else:
        result = await rig.execute(**options)
    # A successful mock merge alone hides a wrong branch, stale ticket or orphaned winner.
    assert result.state == rig.db.get_ticket(ticket_id=rig.tid)["state"] == "merged"
    assert [args[1] for name, args, kw in rig.git.calls if name == "merge_squash"] == [branch]
    assert not rig.trees and not rig.branches
    if not suffix:
        assert rig.created == [(TREE, "clutch/fix")]
        assert set(rig.handoffs()) == {"run_record", "checks", "review"}


async def test_merge_queue_already_satisfied(rig):
    rig.lines[1] = 0
    rig.outcomes[1] = "already_satisfied"
    result = await rig.execute(implement_panel_size=2)
    # Settling the default branch leaks m1. Reviewing an empty diff would merge it.
    assert result.state == rig.db.get_ticket(ticket_id=rig.tid)["state"] == "already_satisfied"
    rig.review.assert_not_awaited()
    assert not rig.trees and not rig.branches
