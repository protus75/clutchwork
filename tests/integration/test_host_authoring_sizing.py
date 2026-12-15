"""Keep ticket sizing guidance in its intended authoring-guide section."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that the host authoring guide has exactly one '## Ticket sizing' section, placed between 'What each section is for' and 'Keeping tickets apart'.
# relates: [clutch/docs/host-authoring.md]
# owner: engine
# verified: 47790f89
# hash: 66bb0f1e70efdaa0b5622abbdf26fbb1b8a996db36c29afa9aa0ec286a8f2d45

from pathlib import Path


def test_ticket_sizing_heading_order():
    doc = (Path(__file__).resolve().parents[2] / "clutch/docs/host-authoring.md").read_text()
    headings = [line for line in doc.splitlines() if line.startswith("## ")]
    # Reject missing or duplicate sizing sections and placement outside its neighbors.
    assert headings.count("## Ticket sizing") == 1
    assert headings.index("## What each section is for") < headings.index("## Ticket sizing") < headings.index("## Keeping tickets apart")
