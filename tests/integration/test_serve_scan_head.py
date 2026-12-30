# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Tests that non-ticket main commits do not block parallel admission and that a HEAD change retries a refused ticket intake
# relates: [clutch/llm.py, clutch/scheduler.py, clutch/seams.py, clutch/serve.py, tests/fakes.py, tests/integration/serve_rig.py, tests/integration/test_cli.py]
# owner: clutch/serve.py
# verified: bc1825a8
# hash: 17c69f8e71893d957b9e7480fef764541def22ddba22bdeaaf40b539d20b2fe7
import asyncio

import pytest

from clutch import serve
from clutch.llm import FakeLLM
from clutch.scheduler import Scheduler
from clutch.seams import LocalFileSystem
from tests.cli_helpers import root
from tests.integration.serve_rig import admission_ticket, finish, start_admission, until
from tests.integration.test_serve_parallel_admission import parallel_rig
from tests.loop_helpers import terminals

pytestmark = pytest.mark.disk_io_skip


@pytest.mark.asyncio
async def test_main_commits_preserve_parallel_admission(root, monkeypatch):
    rig = await parallel_rig(root, monkeypatch, 2)
    monkeypatch.setattr(rig.fs, "entries", LocalFileSystem().entries)
    entered = {stem: asyncio.Event() for stem in ("one", "two")}
    release, allow_second = asyncio.Event(), asyncio.Event()
    call, dispatch = FakeLLM.call, Scheduler.dispatch_next

    async def blocked(model, req):
        if req.surface == "implement" and req.subject in entered:
            entered[req.subject].set()
            await release.wait()
        return await call(model, req)

    async def ordered(scheduler):
        if "one" in scheduler.flying and not allow_second.is_set():
            return None
        return await dispatch(scheduler)

    monkeypatch.setattr(FakeLLM, "call", blocked)
    monkeypatch.setattr(Scheduler, "dispatch_next", ordered)
    admission_ticket(root, "one", paths=("docs/one",), priority="P0")
    await rig.checkout.git.commit(root, "fixture ticket one", only=["tickets/one/ticket.md"])
    admission_ticket(root, "two", paths=("docs/two",), priority="P1")
    await rig.checkout.git.commit(root, "fixture ticket two", only=["tickets/two/ticket.md"])
    # Pre-create the roadmap parent before the held run; ticket listing stays fixed.
    (root / "docs").mkdir(exist_ok=True)
    run = await start_admission(rig, monkeypatch)
    observed = []
    try:
        await until(rig, entered["one"].is_set)
        admission = rig.owner.core.admission
        exclusive_pending = admission.exclusive_pending

        def observe():
            value = exclusive_pending()
            observed.append(value)
            return value

        monkeypatch.setattr(admission, "exclusive_pending", observe)
        scans = []
        snapshot = rig.owner.scan

        async def sampled():
            value = await snapshot()
            scans.append(value)
            return value

        monkeypatch.setattr(rig.owner, "scan", sampled)
        # Commit each non-ticket input independently so either HEAD invalidation is visible.
        for path in ("tickets/one/run.md", "docs/roadmap.md"):
            rig.fs.write(root / path, b"operator record\n")
            await rig.checkout.git.add(root, [path])
            await rig.checkout.git.commit(root, "operator record", only=[path])
        for _ in range(3):
            count = len(scans)
            rig.time.advance(serve.SERVE_POLL_S + 1)
            await until(rig, lambda: len(scans) > count or exclusive_pending())
            # An unconditional HEAD queues maintenance behind the still-held first run.
            assert not observe()
        allow_second.set()
        await until(rig, lambda: entered["two"].is_set() or exclusive_pending())
        # A maintenance waiter or serialized capacity prevents two from entering here.
        assert (entered["two"].is_set(), release.is_set(), any(observed)) == (True, False, False)
        release.set()
        await until(rig, lambda: terminals(rig, "one") and terminals(rig, "two"))
        await until(rig, lambda: rig.owner.upgrade_idle())

    finally:
        release.set()
        await finish(rig, run)
