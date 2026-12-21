"""Incomplete admission restores the branch; a completed squash preserves it."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests that incomplete merge admission (gate refusal, dirty overlap, cancellation, squash failure) hard-resets the branch to its pre-rebase head while completed squashes and refused rebases leave it untouched
# relates: [clutch/artifacts.py, clutch/gates.py, clutch/git.py, clutch/journal.py, clutch/merge.py, clutch/mergequeue.py]
# owner: engine
# verified: 4e2c5a7f
# hash: ba46fe6a11d77e8c8e8ce8243f0d375439ead1183bf9a520a3f56f9979a95c5e

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import merge
from clutch.artifacts import Cost, Finding, StageResult
from clutch.gates import GateReport
from clutch.git import Git, GitError, RebaseRefused
from clutch.journal import EventType
from clutch.mergequeue import MERGE_REGATE, TreeMismatch
from tests.regression.mergequeue_reset_branch_on_incomplete_admit import (
    BASE,
    REBASED,
    REPO,
    REVIEWED,
    SQUASHED,
    TREE,
    WORKTREE,
    admission_rig,
    exercise,
)


@pytest.mark.asyncio
async def test_reset_hard_argv():
    process = AsyncMock()
    process.run.return_value = (0, "", "")
    git = Git(process, env={}, timeout=3, commit_lock=asyncio.Lock())
    await git.reset_hard(WORKTREE, REVIEWED)
    process.run.assert_awaited_once_with(["git", "-C", str(WORKTREE), "reset", "--hard", REVIEWED], cwd=WORKTREE, env={}, timeout=3)


@pytest.mark.asyncio
@pytest.mark.parametrize("ref", ["", "--keep"])
async def test_reset_hard_rejects_invalid_ref(ref):
    process = AsyncMock()
    process.run.return_value = (0, "", "")
    git = Git(process, env={}, timeout=3, commit_lock=asyncio.Lock())
    with pytest.raises(ValueError):
        await git.reset_hard(WORKTREE, ref)
    process.run.assert_not_called()


@pytest.mark.asyncio
async def test_reoffer_preserves_pinned_approval():
    first, restored, resets, second, squashes = await exercise()
    assert first == []
    assert restored == REVIEWED
    assert resets == [(WORKTREE, REVIEWED)]
    assert [result.outcome for result in second] == ["ok"]
    assert [call.args[2] for call in squashes] == [REVIEWED]


REFUSAL = Finding(code="dirty_checkout", message="Refused", paved_road="Retry")


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["safety", "integration"])
async def test_host_gate_refusal_restores_branch(tier):
    with admission_rig() as (queue, ticket, git):
        finding = REFUSAL.model_copy(update={"code": "host_check"})

        async def host_checks(ticket, *, attempt, safety):
            return [], [GateReport(code=finding.code, verdict="fail", findings=[finding])] if safety == (tier == "safety") else []

        queue.host_checks.side_effect = host_checks
        result = await queue._admit(ticket, 0)
        assert result.outcome == "gate_failed"
        assert result.findings == [finding]
        assert git.resets == [(WORKTREE, REVIEWED)]
        assert git.branch == REVIEWED
        merge.write_squash.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("inline", [False, True])
async def test_dirty_overlap_restores_branch(inline):
    with admission_rig() as (queue, ticket, git):
        merge.dirty_overlap.return_value = [REFUSAL]
        result = await (merge.merge(queue.ctx, ticket, attempt=0) if inline else queue._admit(ticket, 0))
        assert result.outcome == "gate_failed"
        assert result.findings == [REFUSAL]
        assert git.resets == [(WORKTREE, REVIEWED)]
        assert git.branch == REVIEWED
        merge.write_squash.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancel_after_rebase_shields_reset():
    with admission_rig() as (queue, ticket, git):
        entered = asyncio.Event()
        release = asyncio.Event()
        reset = git.reset_hard

        async def cancelled_host(ticket, *, attempt, safety):
            asyncio.current_task().cancel()
            await asyncio.sleep(0)

        async def slow_reset(dir, rev):
            entered.set()
            await release.wait()
            await reset(dir, rev)

        git.reset_hard = slow_reset
        queue.host_checks.side_effect = cancelled_host
        task = asyncio.create_task(queue._admit(ticket, 0))
        waiter = asyncio.create_task(entered.wait())
        try:
            done, _ = await asyncio.wait([task, waiter], return_when=asyncio.FIRST_COMPLETED)
            assert waiter in done
            # A second cancellation during reset must neither cancel it nor let
            # admission unwind before the branch has been restored.
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
        finally:
            release.set()
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
            with pytest.raises(asyncio.CancelledError):
                await task
        assert git.resets == [(WORKTREE, REVIEWED)]
        assert git.branch == REVIEWED
        merge.write_squash.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("inline", [False, True])
@pytest.mark.parametrize("retire_fails", [False, True])
async def test_completed_squash_preserves_branch(inline, retire_fails):
    with admission_rig() as (queue, ticket, git):
        error = GitError(["git", "worktree", "remove"], 1, "", "failed")
        if retire_fails:
            merge.retire.side_effect = error
        admission = merge.merge(queue.ctx, ticket, attempt=0) if inline else queue._admit(ticket, 0)
        if retire_fails:
            with pytest.raises(GitError) as caught:
                await admission
            assert caught.value is error
        else:
            result = await admission
            assert result.outcome == "ok"
        assert git.main == SQUASHED
        assert git.resets == []
        assert git.branch == REBASED


@pytest.mark.asyncio
async def test_tree_mismatch_preserves_branch():
    with admission_rig() as (queue, ticket, git):
        git.main_tree = "1" * 40
        with pytest.raises(TreeMismatch):
            await queue._admit(ticket, 0)
        assert queue.paused
        assert git.main == SQUASHED
        assert git.resets == []
        assert git.branch == REBASED


@pytest.mark.asyncio
async def test_post_squash_tree_read_error_preserves_branch():
    with admission_rig() as (queue, ticket, git):
        rev_parse = git.rev_parse
        error = GitError(["git", "rev-parse"], 1, "", "failed")

        async def read_ref(dir, rev):
            if (dir, rev) == (REPO, "main^{tree}"):
                raise error
            return await rev_parse(dir, rev)

        git.rev_parse = read_ref
        with pytest.raises(GitError) as caught:
            await queue._admit(ticket, 0)
        assert caught.value is error
        assert git.main == SQUASHED
        assert git.resets == []
        assert git.branch == REBASED


@pytest.mark.asyncio
async def test_squash_failure_restores_branch():
    with admission_rig() as (queue, ticket, git):
        error = GitError(["git", "merge"], 1, "", "failed")
        merge.write_squash.side_effect = error
        with pytest.raises(GitError) as caught:
            await queue._admit(ticket, 0)
        assert caught.value is error
        assert git.resets == [(WORKTREE, REVIEWED)]
        assert git.branch == REVIEWED


@pytest.mark.asyncio
async def test_mocked_finish_return_preserves_branch():
    with admission_rig() as (queue, ticket, git):
        queue._finish = AsyncMock(return_value=StageResult(outcome="ok", artifact=None, findings=[], cost=Cost()))
        await queue._admit(ticket, 0)
        assert git.resets == []
        assert git.branch == REBASED


@pytest.mark.asyncio
async def test_held_receipt_distinguishes_reviewed_and_pre_rebase():
    retained = "2" * 40
    with admission_rig(branch=retained) as (queue, ticket, git):
        receipt = {
            "stem": ticket.stem,
            "attempt": 0,
            "reviewed_sha": REVIEWED,
            "candidate_base_sha": BASE,
            "candidate_sha": retained,
            "checked_tree": TREE,
            "review_provider": None,
            "review_model": None,
            "admission": "HELD",
            "reason": "go_absent",
        }
        queue.ctx.driver.journal.append(
            EventType.EFFECT_COMPLETION,
            {"result": receipt},
            ticket=ticket.stem,
            key=f"{MERGE_REGATE}/{ticket.stem}/0/{BASE}/{retained}",
        )
        merge.dirty_overlap.return_value = [REFUSAL]
        result = await queue._admit(ticket, 0)
        # Approval must still use REVIEWED, otherwise the refusal would be
        # correctness_review. Cleanup must restore the distinct retained head.
        assert result.findings == [REFUSAL]
        assert git.resets == [(WORKTREE, retained)]
        assert git.branch == retained


@pytest.mark.asyncio
async def test_refused_rebase_does_not_reset():
    with admission_rig() as (queue, ticket, git):
        git.rebase_stop_at_conflict = AsyncMock(side_effect=RebaseRefused(["git", "rebase"], 1, "", "refused"))
        queue.ctx.driver.redactor = SimpleNamespace(scrub=lambda text: text)
        result = await queue._admit(ticket, 0)
        assert result.outcome == "gate_failed"
        assert git.resets == []


@pytest.mark.asyncio
async def test_cancel_during_rebase_aborts_without_reset():
    with admission_rig() as (queue, ticket, git):
        git.rebase_stop_at_conflict = AsyncMock(side_effect=asyncio.CancelledError)
        git._call = AsyncMock()
        with pytest.raises(asyncio.CancelledError):
            await queue._admit(ticket, 0)
        git._call.assert_awaited_once_with(WORKTREE, "rebase", "--abort")
        assert git.resets == []
