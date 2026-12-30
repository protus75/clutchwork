# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Reproduce needless intake invalidation by main commits without pending tickets.
# relates: [clutch/serve.py, tests/fakes.py]
# owner: engine
# verified: bc1825a8
# hash: fba64d13fbc5900f73f33b7f2183b61ae63f85fa7f149a438c02c6d89d372093
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

# Resolve the carried script's checkout, including when invoked on the merge base.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clutch.serve import Serve  # noqa: E402
from tests.fakes import FakeFileSystem, FakeJournal  # noqa: E402


async def reproduce():
    owner = Serve.__new__(Serve)
    owner.stopping = False
    owner.read, owner.stems = lambda stem: None, lambda: []
    git = SimpleNamespace(main_write=asyncio.Lock, status_porcelain=AsyncMock(return_value=""), rev_parse=AsyncMock(return_value="a"))
    owner.checkout = SimpleNamespace(repo=Path("/unused"), fs=FakeFileSystem(), journal=FakeJournal(), git=git)
    before = await owner.scan()
    git.rev_parse.return_value = "b"
    return before == await owner.scan()


if __name__ == "__main__":
    passed = asyncio.run(reproduce())
    print(json.dumps({"regression_result": "pass" if passed else "defect"}))
    sys.exit(0 if passed else 1)
