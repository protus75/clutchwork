# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Pins removal of roadmap phase gates: no phase runner functions, roadmap CLI limited to author/status/merged, no acceptance LLM surface, and legacy start/gate blocks are ignored so eligible rows still get authored.
# relates: [clutch/__main__.py, clutch/roadmap.py, clutch/specs/__init__.py, tests/unit/test_roadmap_author.py, tests/unit/test_roadmap_table.py]
# owner: engine
# verified: 0ae5b1a1
# hash: 8f26ab1e0affc4b70d85787e8757d4c2e3753accdbadab631651db14a9367bd1
import argparse
import asyncio

import pytest

from clutch import roadmap
from clutch.__main__ import _parser
from clutch.specs import ENGINE_LLM_SURFACES
from tests.unit.test_roadmap_author import r, setup
from tests.unit.test_roadmap_table import document


@pytest.mark.parametrize("name", ["gates", "run_start", "start_holds", "run_gate"])
def test_no_phase_runner(name):
    assert not hasattr(roadmap, name)


def test_roadmap_commands():
    groups = next(action for action in _parser()._actions if isinstance(action, argparse._SubParsersAction))
    commands = next(action for action in groups.choices["roadmap"]._actions if isinstance(action, argparse._SubParsersAction))
    assert set(commands.choices) == {"author", "status", "merged", "fold"}


def test_no_acceptance_surface():
    assert "acceptance" not in ENGINE_LLM_SURFACES


def test_legacy_blocks_leave_row_ready(setup):
    checkout, box = setup
    text = document(r(17, "eligible-row")).replace("### Next", "### 1.1.0")
    text += "```start\nfail-start\n```\n```gate\nfail-ship\n```\n"
    path = checkout.repo / roadmap.ROADMAP
    path.parent.mkdir()
    path.write_text(text)

    async def execute(*args, **kwargs):
        pytest.fail("executed a legacy command")

    checkout.exec_ = type("Executor", (), {"run": execute})()
    choice = roadmap.choose(roadmap.parse(text), states={}, files=set(checkout.git.files))
    assert [row.stem for row in choice.ready] == ["eligible-row"]

    authored = []

    async def author(ids):
        authored.extend(box.get(message_id).roadmap_row.stem for message_id in ids)

    asyncio.run(roadmap.author_ahead(checkout, 1, author))
    assert authored == ["eligible-row"]
