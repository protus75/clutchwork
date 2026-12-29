# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the CLAUDE.md/AGENTS.md managed blocks, the rendered author/diagnose/running/supervision ask prompts and the roadmap facet carry the queue-automation conduct without the obsolete phase gates or owner pauses.
# relates: [clutch/ask.py, clutch/hostfiles.py]
# owner: engine
# verified: 26524726
# hash: baac66f68116093018aaf2600827baeea9eba6053ca16a6e84a17fcec607382a
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch import ask
from clutch.hostfiles import classify_core

ROOT = Path(__file__).resolve().parents[2]
CONFIG = SimpleNamespace(state_dir=ROOT / ".clutch", ask_notes=None)


@pytest.mark.parametrize("name", ["CLAUDE.md", "AGENTS.md", "hosts/fixture/CLAUDE.md"])
def test_conduct(name):
    data = (ROOT / name).read_bytes()
    # A stale managed block or a surviving phase rule would override the queue.
    assert classify_core(data).state == "current"
    assert b"Phase order" not in data


def test_author():
    prompt = ask.render("author", "new-row", CONFIG, ROOT)
    # Confirm the actual row and splits, leaving independent requests as drafts.
    assert "immediately after `clutch ticket review` prints `approve` run `clutch ticket confirm --yes new-row`" in prompt
    assert "every approved split `new-row-<part>`" in prompt
    assert "Non-roadmap requests stay `state: draft`" in prompt


@pytest.mark.parametrize("kind", ["diagnose", "running"])
def test_recommendations(kind):
    prompt = ask.render(kind, "new-row", CONFIG, ROOT)
    # Waiting for go in the queue or acting in chat reverses the delegation.
    assert "During active drain or serve supervision execute the Recommendation immediately without waiting" in prompt
    assert 'Only in ad-hoc single-ticket interactive chat wait for me to say "go"' in prompt


@pytest.mark.parametrize("kind", ["drain-loop", "plan-ticket-drain", "plan-ticket-serve"])
def test_supervision(kind):
    prompt = ask.render(kind, "", CONFIG, ROOT)
    # Old gates, owner pauses or blanket bans would interrupt a release.
    for obsolete in ("clutch roadmap gate", "roadmap accept", "run nothing until the owner answers", "Never push", "Never deploy", "P1 row", "${"):
        assert obsolete not in prompt
    repair = next(line for line in prompt.splitlines() if "For each blocked ticket" in line)
    # A generic draft verdict cannot replace diagnosis and review of a blocked stem.
    for action in (
        "clutch prompt diagnose <stem>",
        "execute its Recommendation immediately without asking",
        "Repair false premises",
        "Retry cap-spent stems via reviewed edit",
        "Repoint dependencies",
        "author a P0 ticket",
        "clutch ticket reject --yes <stem>",
    ):
        assert action in repair
    assert repair.index("clutch ticket lint") < repair.index("clutch ticket review") < repair.index("clutch ticket confirm --yes")
    close = next(line for line in prompt.splitlines() if "Once the queue has drained" in line)
    # A release before triage or without deployment would leave the phase unfinished.
    assert "all rows of the current phase merged" in close
    assert "bump the project version, tag the repository, push to the remote and deploy" in close
    steps = (
        "clutch box triage",
        "clutch prompt drafts",
        "one phase-release ticket per project",
        "clutch ticket new",
        "clutch ticket lint",
        "clutch ticket review",
        "clutch ticket confirm --yes",
        "run the ticket through the queue",
    )
    positions = [close.index(step) for step in steps]
    assert positions == sorted(positions)


def test_roadmap_facet():
    facet = (ROOT / "clutch/specs/doc/facets/type/roadmap.md").read_text()
    # A generated roadmap must not restore executable phase gates.
    for obsolete in ("```gate", "```start", "roadmap accept"):
        assert obsolete not in facet
