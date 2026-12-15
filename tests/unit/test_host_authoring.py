"""Keep critical ticket-writing guidance in the host authoring guide."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Keep critical ticket-writing guidance in the host authoring guide.
# relates: []
# owner: engine
# verified: 47790f89
# hash: 6579af966a4ec87af984e4594ecbf10473adbd23daf6584ab84683f7610449c9

from pathlib import Path


def test_critical_authoring_guidance_is_present():
    doc = (Path(__file__).resolve().parents[2] / "clutch/docs/host-authoring.md").read_text()
    for phrase in (
        "has a criterion whose test fails when the invariant is dropped",
        "depends on the ticket that creates it",
        "names every edit the change forces there",
        "reads its fence and criteria",
        "names the one expectation that may change",
        "marked hand-built",
        "before any change that destroys it",
        "slicing related work into 1-2 minute",
        "split only when bundling would cross unrelated subsystems",
    ):
        assert phrase in doc
