# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Test atomic ticket edits and commits under both locks.
# relates: [clutch/git.py]
# owner: clutch/git.py
# verified: 2a074d51
# hash: b77ba23ea3fdca56079ea2caa0e32f6022cb9e6cafb62ddc3de1c4d36d9cf5d8
import asyncio
from pathlib import Path

import pytest

from clutch.git import Git


class Exec:
    def __init__(self, git, events):
        self.git, self.events = git, events

    async def run(self, argv, **kwargs):
        assert self.git.main_write().locked()
        self.events.append(argv[3:])
        return (1 if argv[3] == "diff" else 0), "new-sha\n", ""


def test_edit_commit_and_competitor():
    async def scenario():
        events = []
        git = Git(None, env={}, timeout=1)
        git._exec = Exec(git, events)
        entered, release = asyncio.Event(), asyncio.Event()

        async def edit():
            assert git.main_write().locked()
            events.append("edit")
            entered.set()
            await release.wait()

        async def other():
            await git.commit_edit(Path("/repo"), "other", only=["b"], edit=lambda: record())

        async def record():
            events.append("other edit")

        first = asyncio.create_task(git.commit_edit(Path("/repo"), "message", only=["a", "nested/b"], edit=edit))
        await entered.wait()
        second = asyncio.create_task(other())
        await asyncio.sleep(0)
        assert events == ["edit"]
        release.set()
        assert await first == "new-sha"
        await second
        assert events == [
            "edit",
            ["update-index", "--add", "--remove", "--", "a", "nested/b"],
            ["diff", "--cached", "--quiet", "HEAD", "--", "a", "nested/b"],
            ["commit", "-m", "message", "--only", "--", "a", "nested/b"],
            ["rev-parse", "--verify", "HEAD"],
            "other edit",
            ["update-index", "--add", "--remove", "--", "b"],
            ["diff", "--cached", "--quiet", "HEAD", "--", "b"],
            ["commit", "-m", "other", "--only", "--", "b"],
            ["rev-parse", "--verify", "HEAD"],
        ]
        assert not git.main_write().locked()

    asyncio.run(scenario())


@pytest.mark.parametrize("cancel", [False, True])
def test_failure_releases_lock(cancel):
    async def scenario():
        git = Git(None, env={}, timeout=1)
        entered = asyncio.Event()

        async def edit():
            entered.set()
            if cancel:
                await asyncio.Event().wait()
            raise RuntimeError("edit failed")

        task = asyncio.create_task(git.commit_edit(Path("/repo"), "x", only=["a"], edit=edit))
        await entered.wait()
        if cancel:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
            await task
        assert not git.main_write().locked()
        with pytest.raises(ValueError):
            await git.commit_edit(Path("/repo"), "x", only=[], edit=edit)

    asyncio.run(scenario())
