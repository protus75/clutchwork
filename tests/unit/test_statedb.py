# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the DuckDB StateDB: schema tables and version check, project registration and idempotency, transaction rollback, ticket revisions, verdicts, handoffs and startup reconciliation.
# relates: [clutch/statedb.py]
# owner: clutch/statedb.py
# verified: 078d4c5d
# hash: f7c0d4412789d4e5cebbb87d3e995f631f6493995d2b55924b68d6dc7a647758
import pytest

from clutch.statedb import DuplicateProjectError, RevisionConflictError, SchemaVersionError, StateDB, StateDBError, UnknownProjectError, default_db_path


def test_schema(tmp_path):
    path = default_db_path({"XDG_DATA_HOME": str(tmp_path)}, tmp_path / "other")
    assert path == tmp_path / "clutch/state.duckdb"
    db = StateDB(path)
    with db:
        assert db.schema_tables() == set(
            "schema_meta projects impromptu_rows roadmap_rows row_dependencies doc_provenance tickets ticket_revisions attempts stage_handoffs verdicts holds suggestion_box events_log idempotency_keys".split()
        )
        with db.transaction() as conn:
            conn.execute("UPDATE schema_meta SET schema_version=8")
    with pytest.raises(SchemaVersionError):
        db.open()
    with pytest.raises(StateDBError):
        with db.transaction():
            pass


def test_projects(tmp_path):
    with StateDB(tmp_path / "db") as db:
        project = db.register_project(slug="z", root_path=tmp_path / "a", request_id="one")
        db.register_project(slug="a", root_path=tmp_path / "b", active=False)
        assert db.register_project(slug="z", root_path=tmp_path / "a", request_id="one") == project
        assert db.list_projects(active_only=True) == [project]
        assert db.get_project(root_path=tmp_path / "b/../a") == project
        for slug, path in [("z", "c"), ("c", "b/../a")]:
            with pytest.raises(DuplicateProjectError):
                db.register_project(slug=slug, root_path=tmp_path / path)
        with pytest.raises(ValueError):
            db.get_project(slug="z", project_id="missing")
        assert [e["seq"] for e in db.list_events()] == [1, 2]
        with pytest.raises(RuntimeError):
            with db.transaction() as conn:
                conn.execute("UPDATE projects SET slug='changed' WHERE slug='z'")
                conn.execute("DELETE FROM events_log")
                raise RuntimeError
        assert db.get_project(slug="z") == project
        assert [e["seq"] for e in db.list_events()] == [1, 2]


def test_revisions(tmp_path):
    path = tmp_path / "state.duckdb"
    with StateDB(path) as db:
        pid = db.register_project(slug="a", root_path=tmp_path)["id"]
        args = dict(stem="s", source_kind="row", kind="bug", priority="P1", base_sha="abc", spec={"goal": "ship"}, fence=["a"], boundary={})
        with pytest.raises(UnknownProjectError):
            db.upsert_ticket(project_id="missing", **args)
        db.upsert_ticket(project_id=pid, expected_rev=0, **args)
        ticket = db.upsert_ticket(project_id=pid, expected_rev=1, request_id="r", **args)
        assert ticket["current_rev"] == 2
        with pytest.raises(RevisionConflictError):
            db.upsert_ticket(project_id=pid, expected_rev=1, **args)
        tid = ticket["ticket_id"]
        with pytest.raises(UnknownProjectError):
            db.apply_verdict(project_id="missing", ticket_id=tid, action="confirm", expected_rev=2)
        with pytest.raises(RevisionConflictError):
            db.apply_verdict(project_id=pid, ticket_id=tid, action="reject", expected_rev=1)
        db.apply_verdict(project_id=pid, ticket_id=tid, action="reject", expected_rev=2)
        for number, status in [(3, "running"), (4, "completed")]:
            db.record_handoff(ticket_id=tid, attempt_no=number, rev=2, worktree_path=tmp_path, branch_sha="abc", stage="review", status=status, rung="high", payload={"score": 9})
    with StateDB(path) as db:
        assert db.upsert_ticket(project_id=pid, request_id="r", **args) == ticket
        assert db.list_tickets(state="rejected")[0]["ticket_id"] == tid
        assert db.reconcile_on_startup() == {"interrupted_attempts": 1, "last_event_seq": 7}
        with db.transaction() as conn:
            assert conn.execute("SELECT attempt_no,status FROM attempts ORDER BY attempt_no").fetchall() == [(3, "interrupted"), (4, "completed")]
            assert conn.execute("SELECT rev FROM ticket_revisions ORDER BY rev").fetchall() == [(1,), (2,)]
        assert db.list_events(after_seq=6)[0]["event_type"] == "service_recovered"
