# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit test for StateDB ticket state and revision review-status updates: checks they are transactional, replay safely on a repeated request id, reject invalid values or unknown tickets, and emit the expected events.
# relates: [clutch/statedb.py]
# owner: clutch/statedb.py
# verified: 86e3c09f
# hash: a81143ce86ae8aa02e8250f1eab89a4ea5f2a2c2b0aafe837d3010b1d447fed1
import json
from datetime import UTC, datetime, timedelta

import pytest

from clutch.statedb import StateDB, UnknownTicketError


def test_transactional_state_changes(tmp_path):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with StateDB(tmp_path / "db", clock=lambda: now) as db:
        pid = db.register_project(slug="demo", root_path=tmp_path)["id"]
        args = dict(project_id=pid, stem="change", source_kind="roadmap", kind="feature", priority="P1", base_sha="base", spec={}, fence=[], boundary={})
        tid = db.upsert_ticket(**args)["ticket_id"]
        old = db.upsert_ticket(**args)
        identity = dict(ticket_id=tid, project_id=pid)
        now += timedelta(days=1)
        status = dict(ticket_id=tid, rev=1, review_status="needs_refresh", request_id="review")
        state = dict(ticket_id=tid, state="incomplete", request_id="state")
        # Reject updating the latest revision instead of the requested one, or leaving timestamps stale.
        assert db.set_revision_review_status(**status) == dict(**identity, rev=1, review_status="needs_refresh")
        assert [r["review_status"] for r in db.list_ticket_revisions(ticket_id=tid)] == ["needs_refresh", "pending"]
        assert db.set_ticket_state(**state) == dict(**identity, state="incomplete")
        ticket = db.get_ticket(ticket_id=tid)
        assert ticket["state"] == "incomplete" and ticket["updated_at"] > old["updated_at"]
        # A repeated key must replay the first response without another event.
        assert db.set_ticket_state(**(state | {"state": "merged"}))["state"] == "incomplete"
        assert db.set_revision_review_status(**(status | {"review_status": "approve"}))["review_status"] == "needs_refresh"
        for method, kwargs, error in [
            (db.set_ticket_state, dict(ticket_id=tid, state="approve"), ValueError),
            (db.set_revision_review_status, dict(ticket_id=tid, rev=1, review_status="merged"), ValueError),
            (db.set_ticket_state, dict(ticket_id="missing", state="merged"), UnknownTicketError),
            (db.set_revision_review_status, dict(ticket_id="missing", rev=1, review_status="approve"), UnknownTicketError),
            (db.set_revision_review_status, dict(ticket_id=tid, rev=3, review_status="approve"), UnknownTicketError),
        ]:
            with pytest.raises(error):
                method(**kwargs)
        assert [(e["event_type"], json.loads(e["payload_json"])) for e in db.list_events(after_seq=3)] == [
            ("ticket.revision_status", dict(**identity, rev=1, review_status="needs_refresh")),
            ("ticket.set_state", dict(**identity, state="incomplete")),
        ]
