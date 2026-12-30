# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test git merged tickets
# relates: [clutch/git.py, clutch/seams.py]
# owner: engine
# verified: 2a074d51
# hash: 5a1459e1973ef5e1082852c57e837f5e956bd2ec4cfe8681a504115d4ec34da0
import asyncio
import os
import subprocess
from pathlib import Path

from clutch.git import Git
from clutch.seams import SubprocessExec


def test_first_parent(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com"},
        ).stdout.strip()

    git("init")
    shas = []
    for i, message in enumerate(("first\n\nclutch-ticket: a", "second\n\nclutch-ticket: b", "third")):
        (tmp_path / "file").write_text(str(i))
        git("add", "file")
        git("commit", "-m", message)
        shas.append(git("rev-parse", "HEAD"))
    result = asyncio.run(Git(SubprocessExec(), env=os.environ, timeout=10).merged_tickets(tmp_path))
    assert result == [(shas[0], "a"), (shas[1], "b")]
