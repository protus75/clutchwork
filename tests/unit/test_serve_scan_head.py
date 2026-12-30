# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Verify that a main HEAD move changes the serve intake snapshot only when intake is pending, and that content, directory, removal, status and journal-state changes still change it.
# relates: [clutch/journal.py, clutch/serve.py, tests/unit/test_serve_idle_poll.py]
# owner: engine
# verified: bc1825a8
# hash: df8cdf5c5439e791772e9dc330ddddc9823778d187338a059d3cc0af2d631129
import pytest

from tests.unit.test_serve_idle_poll import owner  # noqa: F401


@pytest.mark.asyncio
async def test_scan_reads_current_text_without_committing(owner):
    owner.stems = lambda: ["item"]
    owner.read = lambda stem: "before"
    assert await owner.scan() == {"item": "before"}
    owner.read = lambda stem: "edited"
    # A cached listing loses edits to an existing ticket.
    assert await owner.scan() == {"item": "edited"}
    owner.stems = lambda: []
    assert await owner.scan() == {}
    # A scan must not poll HEAD, inspect staged paths or commit ticket edits.
    assert [name for name, *_ in owner.checkout.git.calls] == ["main_write"] * 3
