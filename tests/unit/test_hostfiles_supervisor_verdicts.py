# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test hostfiles supervisor verdicts
# relates: [clutch/hostfiles.py]
# owner: clutch/hostfiles.py
# verified: 26524726
# hash: e6cc155bed8bdeef95495e2b3ab309798590368d5c07cfa1acc460b217abb4ee
from clutch.hostfiles import CORE_TEMPLATE


def test_supervisor_recommendations_and_template_budget():
    rule = next(line for line in CORE_TEMPLATE.splitlines() if line.startswith(b"- A supervising session"))
    assert b"may not confirm or reject" not in CORE_TEMPLATE
    assert b"rewrite a ticket the engine authored" not in CORE_TEMPLATE
    assert b"clutch prompt diagnose" in rule
    assert b"clutch prompt drafts" in rule
    assert b"Recommendation" in rule
    # A spent cap must require a reviewed edit before confirmation.
    assert rule.index(b"retry cap-spent stems via reviewed edit") < rule.index(b"clutch ticket confirm --yes")
    assert b"It may not retry a stem with spent caps" not in rule
    assert len(CORE_TEMPLATE) <= 8192
