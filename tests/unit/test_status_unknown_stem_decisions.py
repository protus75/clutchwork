"""Unknown-stem refusals stay journaled without becoming permanent status rows."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests confirming that unknown-stem control refusals stay in the journal with the shared reason but are left out of status verdict decisions and the rendered status, while other decisions are kept
# relates: [clutch/control.py, clutch/journal.py, clutch/status.py, tests/fakes.py]
# owner: engine
# verified: 90e36475
# hash: 6e1a7882d28c327ba46b7f393427ccc276440f95b597d5ab563870c662b78fe4

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from clutch import control
from clutch.control import UNKNOWN_STEM_REASON, ControlInbox
from clutch.journal import EventType
from clutch.status import project, render
from tests.fakes import FakeJournal


def decision(reason, stem="foreign-stem", verdict="stale"):
    return SimpleNamespace(
        type=EventType.SIGNAL,
        ticket=None,
        key=None,
        ts="2026-01-01T00:00:00+00:00",
        body={"kind": "control_decision", "request_id": "request", "verb": "confirm", "stem": stem, "decision": verdict, "reason": reason},
    )


def test_unknown_stem_omitted():
    status = project([decision(UNKNOWN_STEM_REASON)])
    # Reject the old projection that retains every unresolved stem decision.
    assert status.verdict_decisions == ()


def test_unknown_stem_render_omitted():
    # Reject retaining the unknown decision in rendered status.
    assert "Verdict decisions:" not in render(project([decision(UNKNOWN_STEM_REASON)]))


@pytest.mark.parametrize(
    "reason,stem,verdict",
    [
        ("hold changed", "foreign-stem", "stale"),
        ("read the current lifecycle and submit a new request", "foreign-stem", "stale"),
        ("read the current admission and publish a fresh matching request", "foreign-stem", "stale"),
        (UNKNOWN_STEM_REASON, "", "stale"),
        (UNKNOWN_STEM_REASON, None, "stale"),
        (UNKNOWN_STEM_REASON, "foreign-stem", "rejected"),
        (UNKNOWN_STEM_REASON, "", "rejected"),
    ],
)
def test_other_decisions_preserved(reason, stem, verdict):
    # Each row defeats dropping the reason, stem, or decision guard independently.
    assert project([decision(reason, stem, verdict)]).verdict_decisions == (("request", "confirm", stem or "", verdict, reason),)


def test_reason_spelling():
    # Reject changing the persisted reason string.
    assert UNKNOWN_STEM_REASON == "name a journaled stem or an existing ticket.md"


@pytest.mark.parametrize("verb", ["confirm", "reject"])
@pytest.mark.parametrize("reason", [UNKNOWN_STEM_REASON, "unknown-stem sentinel"])
def test_unknown_stem_admission_journals_shared_reason(verb, reason, monkeypatch):
    # A distinct value rejects a writer that still embeds the literal.
    monkeypatch.setattr(control, "UNKNOWN_STEM_REASON", reason)
    journal = FakeJournal()
    request = {"request_id": "request", "lifecycle_id": "live", "verb": verb, "stem": "foreign-stem", "hold_id": None, "actor": "operator"}
    inbox = ControlInbox(
        journal=journal,
        lifecycle_id="live",
        holds=set,
        apply=lambda _: None,
        files=lambda: [Path("request.json")],
        read=lambda _: json.dumps(request).encode(),
        known=lambda _: False,
    )
    inbox.consume()
    # Reject suppressing the audit event, accepting an unknown stem, or changing its shape.
    assert [(event.type, event.ticket, event.key, event.body) for event in journal.read()] == [
        (EventType.SIGNAL, None, None, {"kind": "control_decision", **request, "decision": "stale", "reason": control.UNKNOWN_STEM_REASON}),
    ]
