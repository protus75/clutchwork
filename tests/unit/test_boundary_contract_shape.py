# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: test boundary contract shape
# relates: [clutch/tickets.py]
# owner: clutch/tickets.py
# verified: bc1825a8
# hash: 65e7777ba2388702af18101d71c1b0e4595110646f68efac155a9f1ec60c0ffb
from pathlib import Path

import pytest

from clutch.tickets import TicketInvalid, validate_ticket

BASE = """---
state: draft
source: human
priority: P1
kind: feature
---
## Depends on
none
## Context
- context.txt
## Goal / Why
A change.
## Scope in / Scope out
In: parser. Out: other things.
## Scope fence
- parser.py
## Acceptance criteria
1. `check` passes.
## Verification
```
check
```
## Definition of rejected
Failure.
## Time budget
- expected: 10m
- stuck: 20m
"""
ENTRY = """### parser
- disposition: extend
- owner: parser.py
- consumers: lint
- observable change: new section
- compatibility: old tickets remain valid
- acceptance: valid shapes parse
- tests: parser tests
- post-merge source of truth: parser.py
"""


def check(root: Path, section: str | None, *, settled=False):
    (root / "context.txt").write_text("context")
    text = BASE + ("\n## Boundary contract\n" + section if section is not None else "")
    try:
        validate_ticket("example", text, root, _settled=settled)
    except TicketInvalid as exc:
        return [f for f in exc.findings if "Boundary contract" in f.message]
    return []


@pytest.mark.parametrize(
    "section",
    ["none\n- reason: unchanged behavior", ENTRY, ENTRY.replace("extend", "reuse"), ENTRY.replace("extend", "create") + "- closest existing: old.py\n- earning reason: multiple consumers\n"],
)
def test_valid_shapes(tmp_path, section):
    assert check(tmp_path, section) == []


@pytest.mark.parametrize(
    "section",
    [
        "garbage",
        "none",
        "none\n- reason:",
        ENTRY.replace("extend", "maybe"),
        ENTRY.replace("extend", "create"),
        ENTRY.replace("extend", "create") + "- closest existing: old.py\n",
        ENTRY.replace("extend", "create") + "- earning reason: multiple consumers\n",
    ],
)
def test_invalid_shapes_name_a_repair(tmp_path, section):
    findings = check(tmp_path, section)
    assert findings and all(f.paved_road for f in findings)


def test_missing_owner_names_field(tmp_path):
    findings = check(tmp_path, ENTRY.replace("- owner: parser.py\n", ""))
    assert any("owner" in f.message and "owner" in f.paved_road for f in findings)


def test_settled_exemption(tmp_path):
    assert check(tmp_path, "malformed")
    assert not check(tmp_path, "malformed", settled=True)
