"""Admission rejects stale candidates while preserving tolerated changes."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests that merge-queue admission requeues stale candidates on external main moves, squashes over ticket-plane-only changes, and that Serve.merge delivers TreeMismatch results without failing
# relates: [clutch/artifacts.py, clutch/git.py, clutch/mergequeue.py, clutch/serve.py, tests/regression/test_mergequeue_external_main_move.py]
# owner: engine
# verified: 4101c980
# hash: 3e16fa4837baaf263be0e2573b05e8cf8f6dedc226fc622be9ab3d44eda4604c

import asyncio

import pytest

from clutch.git import GitError
from tests.regression.test_mergequeue_external_main_move import exercise


@pytest.mark.parametrize("paths", ["docs/notes.md", GitError(["git", "diff"], 1, "", "failed")])
def test_external_change_requeues(paths):
    queue, results, squash, error, journal = asyncio.run(exercise(paths))
    assert error is None
    assert not squash.called
    assert results == [] and queue.deliveries == []
    assert queue.pending["work"][1] == 2 and queue.contexts["work"] is queue.ctx
    assert not queue.paused


@pytest.mark.parametrize("paths", ["tickets/other/ticket.md", "docs/roadmap.md"])
def test_ticket_plane_change_squashes(paths):
    queue, results, squash, error, journal = asyncio.run(exercise(paths))
    assert error is None
    assert squash.await_count == 1
    assert results[0].outcome == "ok" and not queue.pending


def test_serve_delivers_mismatch_without_failing():
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from clutch.artifacts import Cost, StageResult
    from clutch.mergequeue import TreeMismatch
    from clutch.serve import Serve

    async def run():
        ticket = SimpleNamespace(stem="work")
        result = StageResult(outcome="ok", artifact="admitted", findings=[], cost=Cost())
        previous = SimpleNamespace(stem="earlier")
        prior_result = StageResult(outcome="ok", artifact="previous", findings=[], cost=Cost())
        writer = SimpleNamespace(consume_result=AsyncMock(), continuations=[])
        queue = SimpleNamespace(deliveries=[], contexts={"work": object(), "earlier": object()}, pending={}, paused=True, hold_id="hold-7")

        async def process():
            queue.deliveries.append((previous, 1, prior_result))
            raise TreeMismatch("corrupt", ticket=ticket, attempt=2, result=result)

        queue.process = process

        @asynccontextmanager
        async def merging():
            yield

        class Response:
            async def wait(self, awaitable):
                await awaitable
                raise StopAsyncIteration

        owner = SimpleNamespace(
            responses=[None, Response()],
            queue=queue,
            check_upgrade=AsyncMock(),
            merge_work=lambda: True,
            core=SimpleNamespace(admission=SimpleNamespace(merging=merging, runs={}), scheduler=SimpleNamespace(update=Mock())),
            control=SimpleNamespace(poll=Mock(), projection=SimpleNamespace(kill_requested=False)),
            stopping=False,
            writers={"work": writer, "earlier": writer},
            log=SimpleNamespace(event=Mock()),
            checkout=SimpleNamespace(journal=SimpleNamespace(read=lambda: [])),
        )
        with patch_transition():
            with pytest.raises(StopAsyncIteration):
                await Serve.merge(owner)
        assert writer.consume_result.await_args_list == [((previous, prior_result), {"attempt": 1}), ((ticket, result), {"attempt": 2})]
        assert queue.paused and queue.hold_id == "hold-7"
        owner.log.event.assert_called_once_with("merge_tree_mismatch", stem="work", hold_id="hold-7")

    from unittest.mock import patch

    def patch_transition():
        return patch("clutch.serve.last_transition", return_value=None)

    asyncio.run(run())
