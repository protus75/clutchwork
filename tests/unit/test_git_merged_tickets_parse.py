# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test git merged tickets parse
# relates: [clutch/git.py]
# owner: clutch/git.py
# verified: 2a074d51
# hash: 06415052c951c79ac4ec0d00a8ac9d24cfec0c86255e0d62a1e579bfc566ac5c
import asyncio
from pathlib import Path

from clutch.git import Git


def test_parse():
    class Exec:
        async def run(self, argv, **kwargs):
            assert "--first-parent" in argv and "--reverse" in argv
            return 0, "aaa\0a\n\x1e\nbbb\0b\n\x1e\nccc\0\x1e\nddd\0x\ny\n\x1e", ""

    assert asyncio.run(Git(Exec(), env={}, timeout=1).merged_tickets(Path("/repo"))) == [("aaa", "a"), ("bbb", "b")]
