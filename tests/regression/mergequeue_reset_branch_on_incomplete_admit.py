"""Reproduce approval invalidation after a clean rebase followed by a main move."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Regression rig and script reproducing pinned-approval loss when main moves after a clean merge-queue rebase, asserting the branch resets to the reviewed head and the reoffer squashes once
# relates: [clutch/effects.py, clutch/merge.py, clutch/mergequeue.py, clutch/stages.py]
# owner: engine
# verified: 4e2c5a7f
# hash: aff7ac8a360e2951f4e36a1e80c339a76cd5d5c49306d4b247b20a41f459205a

import asyncio
import json
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from clutch import merge, mergequeue, stages
from clutch.effects import Effects

REPO = Path("/virtual/repo")
WORKTREE = Path("/virtual/work")
REVIEWED = "a" * 40
REBASED = "b" * 40
BASE = "c" * 40
MOVED = "d" * 40
TREE = "e" * 40
SQUASHED = "f" * 40


class BranchGit:
    """Model the branch ref changed by Git's successful rebase and hard reset."""

    def __init__(self, branch=REVIEWED):
        self.branch = branch
        self.main = BASE
        self.main_tree = TREE
        self.resets = []

    async def rev_parse(self, dir, rev):
        return {
            (REPO, "work"): self.branch,
            (REPO, "main"): self.main,
            (REPO, "main^{tree}"): self.main_tree,
            (WORKTREE, "HEAD"): self.branch,
            (WORKTREE, "HEAD^{tree}"): TREE,
        }[dir, rev]

    async def restore(self, dir, paths, *, source):
        pass

    async def rebase_stop_at_conflict(self, dir, onto):
        self.branch = REBASED

    rebase = rebase_stop_at_conflict

    async def reset_hard(self, dir, rev):
        self.resets.append((dir, rev))
        self.branch = rev

    async def _run(self, dir, *args):
        return "src/other.py"


@contextmanager
def admission_rig(*, branch=REVIEWED):
    git = BranchGit(branch)
    events = []

    def append(kind, body, *, ticket, key):
        events.append(SimpleNamespace(type=kind, body=body, ticket=ticket, key=key))

    journal = SimpleNamespace(read=lambda: list(events), append=append)
    ctx = SimpleNamespace(
        repo=REPO,
        worktree=lambda stem: WORKTREE,
        git=git,
        driver=SimpleNamespace(clock=lambda: datetime(2026, 1, 1, tzinfo=UTC), journal=journal, effects=Effects(journal)),
        config=SimpleNamespace(review=SimpleNamespace(mechanical=[]), merge=SimpleNamespace(strategies=[], safety_checks=[])),
    )
    ticket = SimpleNamespace(stem="work", scope_fence=["src"], frontmatter=SimpleNamespace(priority="P0"))
    queue = mergequeue.MergeQueue(ctx, escalate=lambda event: None)
    evidence = SimpleNamespace(changed_files=["src/work.py"])
    review = stages.render_review(
        stages.ApprovedInvoice(
            produced_by_spec_version=1,
            produced_at_sha=REVIEWED,
            stem=ticket.stem,
            reviewed_sha=REVIEWED,
            verdict="approve",
            summary="Approved",
            findings=[],
            spec_version="1",
            provider=None,
            model=None,
        )
    )

    def candidate(ctx, ticket, reviewed, paths):
        return merge.Candidate(stem=ticket.stem, reviewed_sha=reviewed, changed_files=paths, ticket_text="", review_text=review)

    async def squash(ctx, ticket, reviewed, *, attempt):
        git.main = SQUASHED
        return merge.Admission(produced_by_spec_version=1, produced_at_sha=SQUASHED, stem=ticket.stem, commit=SQUASHED, reviewed_sha=reviewed)

    # Isolate the admission state machine while running the real pinned approval gate
    # and receipt Effect against in-memory evidence.
    with (
        patch.object(stages, "ticket_change_findings", AsyncMock(return_value=[])),
        patch.object(merge, "main_code_unchanged", AsyncMock(return_value=False)),
        patch.object(stages, "gather_safety_evidence", AsyncMock(return_value=evidence)),
        patch.object(stages, "gather_evidence", AsyncMock(return_value=evidence)),
        patch.object(stages, "check_severity", return_value={"correctness_review": "hard"}),
        patch.object(stages, "CHECK_GATES", ()),
        patch.object(merge, "MERGE_GATES", (merge.ApprovalGate(),)),
        patch.object(merge, "read_candidate", side_effect=candidate),
        patch.object(queue, "_scoped", return_value=(evidence, [])),
        patch.object(queue, "host_checks", AsyncMock(return_value=([], []))),
        patch.object(stages, "served_review", AsyncMock(return_value=(None, None))),
        patch.object(merge, "dirty_overlap", AsyncMock(return_value=[])),
        patch.object(merge, "write_squash", AsyncMock(side_effect=squash)),
        patch.object(merge, "retire", AsyncMock()),
    ):
        yield queue, ticket, git


async def exercise():
    with admission_rig() as (queue, ticket, git):

        async def host_checks(ticket, *, attempt, safety):
            git.main = MOVED
            return [], []

        queue.host_checks.side_effect = host_checks
        queue.offer(ticket, attempt=0)
        first = await queue.process()
        restored = git.branch
        resets = list(git.resets)
        second = await queue.process()
        return first, restored, resets, second, merge.write_squash.await_args_list


if __name__ == "__main__":
    first, restored, resets, second, squashes = asyncio.run(exercise())
    passed = not first and restored == REVIEWED and resets == [(WORKTREE, REVIEWED)] and len(second) == 1 and second[0].outcome == "ok" and len(squashes) == 1
    print(json.dumps({"regression_result": "pass" if passed else "defect"}))
    raise SystemExit(0 if passed else 1)
