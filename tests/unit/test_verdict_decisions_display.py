# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for verdict decision display: formatting control decisions, retiring stale/rejected decisions in the status projection, and the snapshot verdictDecisions field.
# relates: [clutch/box.py, clutch/help.py, clutch/journal.py, clutch/observe.py, clutch/status.py, tests/config_fixture.py, tests/unit/test_menu_admission.py]
# owner: engine
# verified: b7a3f626
# hash: 2d5819c624dafe2d04fc31573b35cfa1e89c48cfb529d3888abdc61a8712659a
from types import SimpleNamespace

from clutch import observe, status
from clutch.box import Box
from clutch.help import TOPICS
from clutch.journal import EventType
from tests.config_fixture import build_config
from tests.unit.test_menu_admission import fake_snapshot_inputs


def event(request, verb, decision, stem=""):
    return SimpleNamespace(
        type=EventType.SIGNAL,
        ticket=None,
        key=None,
        ts="2026-01-01T00:00:00+00:00",
        body={"kind": "control_decision", "request_id": request, "verb": verb, "stem": stem, "decision": decision, "reason": "changed"},
    )


def test_format():
    assert observe._format_verdict_decision("kill", "", "stale", "read the current lifecycle") == "kill: stale -- read the current lifecycle"
    assert observe._format_verdict_decision("confirm", "draft", "stale", "hold changed") == "confirm draft: stale -- hold changed"
    assert observe._format_verdict_decision("", "", "rejected", "bad shape") == "control request: rejected -- bad shape"


def test_retirement():
    stale = event("old", "kill", "stale")
    rejected = event("rejected", "kill", "rejected", None)
    accepted = event("new", "kill", "accepted", None)
    other = event("other", "stop", "accepted")
    expected = (("old", "kill", "", "stale", "changed"),)
    assert status.project([stale, rejected, accepted]).verdict_decisions == ()
    assert status.project([accepted, stale]).verdict_decisions == expected
    assert status.project([stale, other]).verdict_decisions == expected


def test_snapshot_display(tmp_path, monkeypatch):
    (tmp_path / "config").write_text(build_config())
    state = tmp_path / "state"
    body = event("hex-request", "kill", "stale").body
    monkeypatch.setattr(observe, "help_payload", lambda: ({key: {"what": key, "text": key} for key in TOPICS}, []))
    monkeypatch.setattr(Box, "messages", lambda self: [])
    monkeypatch.setattr(observe, "journal", lambda *a: [{"type": "signal", "ticket": None, "body": body, "ts": "2026-01-01T00:00:00+00:00"}])
    monkeypatch.setattr(observe, "load_tickets", lambda *a: ({}, {}))
    monkeypatch.setattr(observe, "uncommitted_tickets", lambda *a: (set(), set()))
    monkeypatch.setattr(observe, "committed_ticket_shas", lambda *a: {})
    monkeypatch.setattr(observe, "commits", lambda *a: {})
    monkeypatch.setattr(observe, "held", lambda *a: set())
    monkeypatch.setattr(observe, "operator_holds", lambda *a: set())
    monkeypatch.setattr(observe, "running_stems", lambda *a: [])
    monkeypatch.setattr(observe, "lock_holder", lambda *a: None)
    monkeypatch.setattr(observe, "lock_display", lambda *a: ("", None))
    monkeypatch.setattr(observe, "ticket_menu_inputs", fake_snapshot_inputs)
    snap = observe.snapshot(observe.Context(tmp_path, state, tmp_path / "config", None, None, None))
    assert snap["verdictDecisions"] == [{"request_id": "hex-request", "verb": "kill", "stem": "", "decision": "stale", "reason": "changed", "display": "kill: stale -- changed"}]
