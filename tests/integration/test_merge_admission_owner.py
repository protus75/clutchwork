# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that inline merge delegates to MergeQueue admission, that safety evidence is gathered once, and that served_review refuses malformed or missing records
# relates: [clutch/artifacts.py, clutch/journal.py, clutch/merge.py, clutch/mergequeue.py, clutch/stages.py, tests/integration/test_mergequeue.py]
# owner: engine
# verified: e6fac1ac
# hash: 6e0c3c1ba2bfb2ee59c72613aa2a3b8784df219e28e91f5a626a4bd337cc270a
import asyncio

import pytest

from clutch import merge, stages
from clutch.artifacts import Cost, StageResult
from clutch.mergequeue import MergeQueue
from tests.daemon_helpers import commit, ctx, ready  # noqa: F401

pytestmark = pytest.mark.disk_io_skip


@pytest.mark.parametrize("inline", [True, False])
def test_admission_gathers_safety_once(ctx, monkeypatch, inline):
    async def scenario():
        ticket = await ready(ctx)
        ctx.fs.write(ctx.repo / "clutch/other.py", b"main changed\n")
        await commit(ctx, ctx.repo, ["clutch/other.py"])
        original = stages.gather_safety_evidence
        calls = []

        async def count(*args, **kwargs):
            calls.append(1)
            return await original(*args, **kwargs)

        monkeypatch.setattr(stages, "gather_safety_evidence", count)
        result = await merge.merge(ctx, ticket, attempt=0) if inline else await MergeQueue(ctx, escalate=lambda _: None)._admit(ticket, 0)
        assert result.outcome == "ok"
        assert len(calls) == 1

    asyncio.run(scenario())


def test_inline_delegates_to_queue(ctx, monkeypatch):
    sentinel = StageResult(outcome="ok", artifact=None, findings=[], cost=Cost(seconds=3))

    async def admit(self, ticket, attempt, **kwargs):
        return sentinel

    monkeypatch.setattr(MergeQueue, "_admit", admit)
    assert asyncio.run(merge.merge(ctx, object(), attempt=4)) is sentinel


def test_served_review_rejects_malformed_record(ctx):
    async def scenario():
        ticket = await ready(ctx)
        path = f"tickets/{ticket.stem}/review.md"
        ctx.fs.write(ctx.worktree(ticket.stem) / path, b"invalid")
        assert await stages.served_review(ctx, ticket.stem, 0, "reviewed") == (None, None)

    asyncio.run(scenario())


def test_served_review_without_worktree_is_unattested(ctx):
    assert asyncio.run(stages.served_review(ctx, "missing", 0, "reviewed")) == (None, None)
