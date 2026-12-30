# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for StateDB.mark_ticket_already_satisfied: it settles the ticket and its impromptu or roadmap source row, clears a stale merged SHA, rejects unknown tickets and replays by request ID.
# relates: [clutch/statedb.py]
# owner: clutch/statedb.py
# verified: cbd550a3
# hash: fcd47631f620d64a1d9d4f0f650c99d9eff8c34654baf7765bf27eac9936e33f
import pytest

from clutch.statedb import StateDB, UnknownTicketError


@pytest.fixture
def db(tmp_path):
    with StateDB(tmp_path / "state.duckdb") as store:
        store.register_project(slug="app", root_path=tmp_path)
        yield store


def ticket(db, queue, row):
    return db.upsert_ticket(
        project_id=row["project_id"], stem=row["stem"], source_kind=queue, source_row_id=row["row_id"], kind="feature", priority="P1", base_sha="base", spec={}, fence=[], boundary={}
    )["ticket_id"]


def test_mark_ticket_already_satisfied_settles_ticket_and_impromptu_row(db):
    row = db.add_impromptu_row(project="app", stem="one", content="fix", merged_sha="stale")
    tid = ticket(db, "impromptu", row)
    response = db.mark_ticket_already_satisfied(ticket_id=tid)
    # A response alone cannot settle either stored record or clear a stale SHA.
    assert response == dict(ticket_id=tid, project_id=row["project_id"], state="already_satisfied")
    assert db.get_ticket(ticket_id=tid)["state"] == "already_satisfied"
    (saved,) = db.list_impromptu_rows()
    assert (saved["state"], saved["merged_sha"]) == ("already_satisfied", None)


def test_mark_ticket_already_satisfied_settles_roadmap_row(db):
    row = db.upsert_roadmap_row(project="app", stem="two", milestone="release", content="fix", merged_sha="stale")
    tid = ticket(db, "roadmap", row)
    db.mark_ticket_already_satisfied(ticket_id=tid)
    # An impromptu-only update misses roadmap sources.
    (saved,) = db.list_roadmap_rows()
    assert (db.get_ticket(ticket_id=tid)["state"], saved["state"], saved["merged_sha"]) == ("already_satisfied", "already_satisfied", None)


def test_mark_ticket_already_satisfied_unknown_ticket_raises(db):
    # Reject silent updates of zero rows.
    with pytest.raises(UnknownTicketError):
        db.mark_ticket_already_satisfied(ticket_id="absent")


def test_mark_ticket_already_satisfied_request_id_replay(db):
    tid = ticket(db, "impromptu", db.add_impromptu_row(project="app", stem="one", content="fix"))
    first = db.mark_ticket_already_satisfied(ticket_id=tid, request_id="req")
    # Re-executing the mutation would reject this ID.
    assert db.mark_ticket_already_satisfied(ticket_id="missing", request_id="req") == first
