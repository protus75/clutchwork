"""Author omits ticket history only from its prompt file listing."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests checking that Author leaves root tickets/ history out of its prompt files block, keeps file order and similar names, still resolves roadmap plans and retro spec paths against the full tracked list, and stays within the render bound.
# relates: [clutch/author.py, clutch/box.py, clutch/specs/__init__.py, tests/fakes.py]
# owner: engine
# verified: 1bc7ec12
# hash: 8b2aecf14980e11188a6942560eb8da747d71ec3464417b4d1d6f11c4a26fb26

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from clutch import author
from clutch.box import Message, RoadmapRow
from clutch.specs import RENDER_BOUND_CHARS
from tests.fakes import FakeJournal
from tests.git_fake import GitFake

BLOCKS = "guide skeletons calibration request roadmap_row plan context_suggest neighbors files open_tickets retry_findings previous_reply".split()
SPEC = (
    """---
llm_surface: author
tier: medium
effort: medium
version: "1.0"
---
## Role
## Task
## Inputs
"""
    + "".join(f"<<clutch-data:begin {name}>>\n{{{{{name}}}}}\n<<clutch-data:end {name}>>\n" for name in BLOCKS)
    + "## Output format\n## On-failure\n"
)


class Rendered(Exception):
    pass


def prompt(monkeypatch, tracked, message_class="suggestion", **fields):
    item = Message.model_construct(id="box-1", seq=1, message_class=message_class, summary="change", bug_origin=None, has_repro=None, verdict=SimpleNamespace(rationale="observed"), **fields)
    checkout = SimpleNamespace(
        repo=Path("/repo"),
        git=GitFake(ls_files=tracked),
        journal=FakeJournal(),
        config=SimpleNamespace(routing_default_tier="medium"),
        env={},
    )
    monkeypatch.setattr(Path, "read_text", lambda path: SPEC if path.name == "author.md" else "plan excerpt" if path.name == "plan.md" else "guide")
    monkeypatch.setattr(author, "list_open_tickets", AsyncMock(return_value="none"))
    monkeypatch.setattr(author, "neighbors_block", AsyncMock(return_value="none"))
    monkeypatch.setattr(author.index, "index_dir", lambda repo, env: repo)
    monkeypatch.setattr(author, "context_block", lambda *args: "none")

    async def run(stage, *args, **kwargs):
        raise Rendered(stage.render(None, []))

    with pytest.raises(Rendered) as result:
        asyncio.run(author.author(checkout, SimpleNamespace(run=run), SimpleNamespace(), item, 1))
    return result.value.args[0]


def test_files_excludes_only_root_ticket_history(monkeypatch):
    tracked = ["z.py", "tickets/old-stem/ticket.md", "tickets_helper.py", "tickets/old-stem/evidence/log.txt", "src/tickets/a.py", "tickets/decisions/declined-box-1.md", "a.py"]
    # Wrong: include ticket history, drop similar names or nested directories, or sort the remaining paths.
    assert "<<clutch-data:begin files>>\nz.py\ntickets_helper.py\nsrc/tickets/a.py\na.py\n<<clutch-data:end files>>" in prompt(monkeypatch, tracked)


def test_roadmap_plan_can_be_under_tickets(monkeypatch):
    row = RoadmapRow(number=1, release="next", stem="change", owner="team", kind="bug", priority="P0", content="change", plan="tickets/old-stem/plan.md")
    # Wrong: filter tracked before checking plan membership and decline the row.
    assert "<<clutch-data:begin plan>>\nplan excerpt\n<<clutch-data:end plan>>" in prompt(monkeypatch, [row.plan], "roadmap_row", roadmap_row=row)


def test_retro_checks_original_tracking_list(monkeypatch):
    checks = []

    class Tracked(list):
        def __contains__(self, path):
            checks.append((path, tuple(self)))
            return super().__contains__(path)

    paths = ("clutch/specs/review.md", "tickets/old-stem/ticket.md")
    prompt(monkeypatch, Tracked(paths), "retro_finding", proposed_spec_paths=["specs/review.md"])
    # Wrong: skip the prefixed spec lookup or check a filtered copy of tracked.
    assert checks == [("clutch/specs/review.md", paths)]


def test_large_ticket_history_fits_render_bound(monkeypatch):
    tracked = ["clutch/author.py", *(f"tickets/merged-history-{i:06}/evidence/engine-log.jsonl" for i in range(10_000))]
    rendered = prompt(monkeypatch, tracked)
    # Wrong: include the full history (RenderOverBound) or return an empty prompt.
    assert 0 < len(rendered) <= RENDER_BOUND_CHARS
