# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Checks that CORE_TEMPLATE has exactly one open-threads rule, placed in the chat-session section with its required phrases, and that the template stays within its 8192-byte budget.
# relates: [clutch/hostfiles.py]
# owner: clutch/hostfiles.py
# verified: 4facb71c
# hash: 2b3f7c9fb4728c81ae4d212126531afed781771171bce2ad858cba0b91aeefd1
from clutch.hostfiles import CORE_TEMPLATE


def test_open_threads_rule_and_template_budget():
    lines = CORE_TEMPLATE.splitlines()
    matches = [i for i, line in enumerate(lines) if b"Own open threads" in line or b"Still open:" in line]
    assert len(matches) == 1
    chat = lines.index(b"## Chat session conduct")
    engine = lines.index(b"## Engine conduct")
    assert chat < matches[0] < engine
    rule = lines[matches[0]]
    assert rule.startswith(b"- HARD: Own open threads")
    for phrase in (
        b"`Still open:` list",
        b"Number every item",
        b"explain it in plain English",
        b"without CS/AI jargon or terse prose",
        b"questions with identified options",
        b"rate each on need, ease of maintenance, and gold plating",
        b"then recommend one",
    ):
        assert phrase in rule
    assert len(CORE_TEMPLATE) <= 8192
