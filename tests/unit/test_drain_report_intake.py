"""Drain admits reports on each loop."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit test that each drain loop runs host report intake after ticket intake
# relates: [clutch/drain.py, clutch/triage.py]
# owner: engine
# verified: bc1825a8
# hash: ffa2215123546679687acd3316d0429da581fad72132aacc1e79ace6a9e3a306

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import drain, triage


@pytest.mark.asyncio
async def test_loop_intakes_reports(monkeypatch):
    calls = []
    checkout = SimpleNamespace(
        repo=object(),
        git=object(),
        fs=object(),
        journal=SimpleNamespace(read=lambda: []),
        control=SimpleNamespace(inbox=SimpleNamespace(settle_triage=AsyncMock()), projection=SimpleNamespace(stop_requested=False)),
    )

    monkeypatch.setattr(triage, "report_intake", lambda c: calls.append(("reports", c)))
    run = drain._Drain.__new__(drain._Drain)
    run.c, run.dispatch, run.before_dispatch = checkout, object(), None
    run.report, run.retro, run.provider_deadlines, run.storm_waiting = object(), None, [], False
    run._stopping = lambda: False
    run._offer_material = lambda: None

    async def scan():
        return SimpleNamespace(tickets={})

    run._scan = scan
    run._select = lambda *args: (None, False)
    run._settle = lambda *args: None
    assert await run.run() is run.report
    assert calls == [("reports", checkout)]
