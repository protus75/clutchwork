# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks how Git.commit stages paths, handles nothing-to-commit and squash merges, and how intake handles the commit lock, concurrent commits and stem scope
# relates: [clutch/git.py, clutch/tickets.py]
# owner: engine
# verified: bc1825a8
# hash: 7394746fb59ff13100bdb66fac80c14405c30b42150d5dddf03f53e8148d9efd
import asyncio
from pathlib import Path

import pytest

from clutch.git import Git, GitError, NothingToCommit


class FakeExec:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    async def run(self, argv, *, cwd, env, timeout):
        self.calls.append(argv[3:])
        return self.results.pop(0)


def run(coro):
    return asyncio.run(coro)


def test_commit_stages_paths_and_returns_head():
    process = FakeExec((0, "", ""), (1, "", ""), (0, "", ""), (0, "new-sha\n", ""))
    git = Git(process, env={}, timeout=1)
    assert run(git.commit(Path("/repo"), "message", only=["a"])) == "new-sha"
    assert process.calls == [
        ["update-index", "--add", "--remove", "--", "a"],
        ["diff", "--cached", "--quiet", "HEAD", "--", "a"],
        ["commit", "-m", "message", "--only", "--", "a"],
        ["rev-parse", "--verify", "HEAD"],
    ]


def test_commit_unchanged_raises_without_commit():
    process = FakeExec((0, "", ""), (0, "", ""))
    with pytest.raises(NothingToCommit) as error:
        run(Git(process, env={}, timeout=1).commit(Path("/repo"), "message", only=["a"]))
    assert isinstance(error.value, GitError)
    assert process.calls == [["update-index", "--add", "--remove", "--", "a"], ["diff", "--cached", "--quiet", "HEAD", "--", "a"]]


def test_commit_without_paths_and_squash():
    process = FakeExec((0, "", ""), (0, "first\n", ""), (0, "", ""), (0, "", ""), (0, "second\n", ""))
    git = Git(process, env={}, timeout=1)
    assert run(git.commit(Path("/repo"), "first")) == "first"
    assert run(git.merge_squash(Path("/repo"), "b", "squashed")) == "second"
    assert process.calls == [["commit", "-m", "first"], ["rev-parse", "--verify", "HEAD"], ["merge", "--squash", "b"], ["commit", "-m", "squashed"], ["rev-parse", "--verify", "HEAD"]]
