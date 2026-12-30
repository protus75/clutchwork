"""Transactional live state owned by the per-user service."""

import json
import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import duckdb

from clutch.journal import render_ts

SCHEMA_VERSION = 1
_SCHEMA = {
    "schema_meta": "schema_version INTEGER PRIMARY KEY, updated_at VARCHAR NOT NULL",
    "projects": "id VARCHAR PRIMARY KEY, slug VARCHAR NOT NULL UNIQUE, root_path VARCHAR NOT NULL UNIQUE, default_branch VARCHAR NOT NULL, check_profile_json VARCHAR NOT NULL, active BOOLEAN NOT NULL, created_at VARCHAR NOT NULL, updated_at VARCHAR NOT NULL",
    "impromptu_rows": "row_id BIGINT PRIMARY KEY, project_id VARCHAR NOT NULL, stem VARCHAR NOT NULL, kind VARCHAR NOT NULL, priority VARCHAR NOT NULL, content VARCHAR NOT NULL, state VARCHAR NOT NULL, merged_sha VARCHAR, created_at VARCHAR NOT NULL, updated_at VARCHAR NOT NULL, UNIQUE (project_id, stem)",
    "roadmap_rows": "row_id BIGINT PRIMARY KEY, milestone VARCHAR NOT NULL, project_id VARCHAR NOT NULL, stem VARCHAR NOT NULL, owner VARCHAR NOT NULL, kind VARCHAR NOT NULL, priority VARCHAR NOT NULL, content VARCHAR NOT NULL, state VARCHAR NOT NULL, merged_sha VARCHAR, created_at VARCHAR NOT NULL, updated_at VARCHAR NOT NULL, UNIQUE (project_id, stem)",
    "row_dependencies": "source_queue VARCHAR NOT NULL, source_row_id BIGINT NOT NULL, edge_kind VARCHAR NOT NULL, target_queue VARCHAR NOT NULL, target_project_id VARCHAR NOT NULL, target_stem VARCHAR NOT NULL, PRIMARY KEY (source_queue, source_row_id, edge_kind, target_project_id, target_stem)",
    "doc_provenance": "id VARCHAR PRIMARY KEY, row_id BIGINT NOT NULL, doc_path VARCHAR NOT NULL, heading VARCHAR NOT NULL, content_hash VARCHAR NOT NULL, recorded_at VARCHAR NOT NULL",
    "tickets": "ticket_id VARCHAR PRIMARY KEY, project_id VARCHAR NOT NULL, stem VARCHAR NOT NULL, source_kind VARCHAR NOT NULL, source_row_id BIGINT, state VARCHAR NOT NULL, current_rev INTEGER NOT NULL, priority VARCHAR NOT NULL, kind VARCHAR NOT NULL, created_at VARCHAR NOT NULL, updated_at VARCHAR NOT NULL, UNIQUE (project_id, stem)",
    "ticket_revisions": "ticket_id VARCHAR NOT NULL, rev INTEGER NOT NULL, base_sha VARCHAR NOT NULL, spec_json VARCHAR NOT NULL, fence_json VARCHAR NOT NULL, boundary_json VARCHAR NOT NULL, review_status VARCHAR NOT NULL, created_at VARCHAR NOT NULL, PRIMARY KEY (ticket_id, rev)",
    "attempts": "ticket_id VARCHAR NOT NULL, attempt_no INTEGER NOT NULL, rev INTEGER NOT NULL, worktree_path VARCHAR NOT NULL, branch_sha VARCHAR NOT NULL, stage VARCHAR NOT NULL, status VARCHAR NOT NULL, rung VARCHAR NOT NULL, started_at VARCHAR NOT NULL, updated_at VARCHAR NOT NULL, PRIMARY KEY (ticket_id, attempt_no)",
    "stage_handoffs": "ticket_id VARCHAR NOT NULL, attempt_no INTEGER NOT NULL, stage VARCHAR NOT NULL, payload_json VARCHAR NOT NULL, evidence_call_id VARCHAR, created_at VARCHAR NOT NULL, PRIMARY KEY (ticket_id, attempt_no, stage)",
    "verdicts": "verdict_id VARCHAR PRIMARY KEY, project_id VARCHAR NOT NULL, ticket_id VARCHAR NOT NULL, action VARCHAR NOT NULL, expected_rev INTEGER, applied_rev INTEGER, reason VARCHAR NOT NULL, created_at VARCHAR NOT NULL",
    "holds": "hold_id VARCHAR PRIMARY KEY, project_id VARCHAR NOT NULL, ticket_id VARCHAR, hold_kind VARCHAR NOT NULL, reason VARCHAR NOT NULL, active BOOLEAN NOT NULL, created_at VARCHAR NOT NULL, released_at VARCHAR",
    "suggestion_box": "box_id VARCHAR PRIMARY KEY, project_id VARCHAR NOT NULL, message_class VARCHAR NOT NULL, summary VARCHAR NOT NULL, payload_json VARCHAR NOT NULL, state VARCHAR NOT NULL, created_at VARCHAR NOT NULL, updated_at VARCHAR NOT NULL",
    "events_log": "seq BIGINT PRIMARY KEY, ts VARCHAR NOT NULL, project_id VARCHAR, ticket_id VARCHAR, event_type VARCHAR NOT NULL, payload_json VARCHAR NOT NULL",
    "idempotency_keys": "request_id VARCHAR PRIMARY KEY, method VARCHAR NOT NULL, response_json VARCHAR NOT NULL, created_at VARCHAR NOT NULL",
}
TABLES = tuple(_SCHEMA)


def default_data_dir(env=None, home=None):
    data = (os.environ if env is None else env).get("XDG_DATA_HOME")
    return (Path(data) if data else Path(home or Path.home()) / ".local/share") / "clutch"


def default_db_path(env=None, home=None):
    return default_data_dir(env, home) / "state.duckdb"


class StateDBError(Exception):
    pass


class SchemaVersionError(StateDBError):
    pass


class DuplicateProjectError(StateDBError):
    pass


class UnknownProjectError(StateDBError):
    pass


class RevisionConflictError(StateDBError):
    pass


def _json(value):
    return json.dumps(value, allow_nan=False)


class StateDB:
    def __init__(self, path, *, clock=lambda: datetime.now(UTC), connect=duckdb.connect):
        self.path = Path(path)
        self.clock = clock
        self.connect = connect
        self._lock = threading.RLock()
        self._conn = None

    def open(self):
        with self._lock:
            if self._conn is not None:
                return self
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = self.connect(str(self.path))
            try:
                with self.transaction() as db:
                    tables = self.schema_tables()
                    if tables:
                        if not set(TABLES).issubset(tables) or db.execute("SELECT schema_version FROM schema_meta").fetchall() != [(SCHEMA_VERSION,)]:
                            raise SchemaVersionError("Expected schema version 1")
                    else:
                        for table, columns in _SCHEMA.items():
                            db.execute(f"CREATE TABLE {table} ({columns})")
                        db.execute("INSERT INTO schema_meta VALUES (?,?)", [SCHEMA_VERSION, render_ts(self.clock())])
            except BaseException:
                self.close()
                raise
            return self

    def close(self):
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    __enter__ = open

    def __exit__(self, *exc):
        self.close()

    @contextmanager
    def transaction(self):
        with self._lock:
            db = self._conn
            if db is None:
                raise StateDBError("Database closed")
            db.execute("BEGIN TRANSACTION")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def _rows(self, sql, params=()):
        with self._lock:
            if self._conn is None:
                raise StateDBError("Database closed")
            result = self._conn.execute(sql, params)
            names = [column[0] for column in result.description]
            return [dict(zip(names, row)) for row in result.fetchall()]

    def schema_tables(self):
        return {row["name"] for row in self._rows("SHOW TABLES")}

    @contextmanager
    def _mutation(self, method, request_id):
        with self.transaction() as db:
            if request_id is not None:
                previous = db.execute("SELECT method,response_json FROM idempotency_keys WHERE request_id=?", [request_id]).fetchone()
                if previous:
                    if previous[0] != method:
                        raise ValueError("request_id already used for another method")
                    yield None, json.loads(previous[1])
                    return
            now = render_ts(self.clock())
            response = {}
            yield now, response
            self._event(now, method, response)
            if request_id is not None:
                db.execute("INSERT INTO idempotency_keys VALUES (?,?,?,?)", [request_id, method, _json(response), now])

    def _event(self, now, method, response):
        seq = self._conn.execute("SELECT coalesce(max(seq),0)+1 FROM events_log").fetchone()[0]
        self._conn.execute("INSERT INTO events_log VALUES (?,?,?,?,?,?)", [seq, now, response.get("project_id", response.get("id")), response.get("ticket_id"), method, _json(response)])
        return seq

    def register_project(self, *, slug, root_path, default_branch="main", check_profile=None, active=True, request_id=None):
        with self._mutation("project.register", request_id) as (now, response):
            if now:
                root = str(Path(root_path).resolve())
                if self.get_project(slug=slug) or self.get_project(root_path=root):
                    raise DuplicateProjectError(slug)
                identity = uuid4().hex
                self._conn.execute("INSERT INTO projects VALUES (?,?,?,?,?,?,?,?)", [identity, slug, root, default_branch, _json({} if check_profile is None else check_profile), active, now, now])
                response.update(self.get_project(project_id=identity))
            return response

    def list_projects(self, *, active_only=False):
        return self._rows("SELECT * FROM projects WHERE active OR NOT ? ORDER BY slug", [active_only])

    def get_project(self, *, project_id=None, slug=None, root_path=None):
        if sum(value is not None for value in (project_id, slug, root_path)) != 1:
            raise ValueError("Supply one project selector")
        root = str(Path(root_path).resolve()) if root_path is not None else None
        rows = self._rows("SELECT * FROM projects WHERE id=? OR slug=? OR root_path=?", [project_id, slug, root])
        return rows[0] if rows else None

    def upsert_ticket(
        self, *, project_id, stem, source_kind, kind, priority, state="draft", source_row_id=None, base_sha, spec, fence, boundary, review_status="pending", expected_rev=None, request_id=None
    ):
        with self._mutation("ticket.upsert", request_id) as (now, response):
            if now:
                if project_id is None or not self.get_project(project_id=project_id):
                    raise UnknownProjectError(project_id)
                old = self._conn.execute("SELECT ticket_id,current_rev,created_at FROM tickets WHERE project_id=? AND stem=?", [project_id, stem]).fetchone()
                identity, rev, created = old or (uuid4().hex, 0, now)
                if expected_rev is not None and expected_rev != rev:
                    raise RevisionConflictError(f"Current revision is {rev}")
                self._conn.execute(
                    "INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (ticket_id) DO UPDATE SET source_kind=excluded.source_kind,source_row_id=excluded.source_row_id,state=excluded.state,current_rev=excluded.current_rev,priority=excluded.priority,kind=excluded.kind,updated_at=excluded.updated_at",
                    [identity, project_id, stem, source_kind, source_row_id, state, rev + 1, priority, kind, created, now],
                )
                self._conn.execute("INSERT INTO ticket_revisions VALUES (?,?,?,?,?,?,?,?)", [identity, rev + 1, base_sha, _json(spec), _json(fence), _json(boundary), review_status, now])
                response.update(self._rows("SELECT * FROM tickets WHERE ticket_id=?", [identity])[0])
            return response

    def list_tickets(self, *, project_id=None, state=None):
        return self._rows("SELECT * FROM tickets WHERE project_id=coalesce(?,project_id) AND state=coalesce(?,state) ORDER BY project_id,stem", [project_id, state])

    def record_handoff(self, *, ticket_id, attempt_no, rev, worktree_path, branch_sha, stage, status, rung, payload, evidence_call_id=None, request_id=None):
        with self._mutation("handoff.record", request_id) as (now, response):
            if now:
                owner = self._conn.execute("SELECT project_id FROM tickets WHERE ticket_id=?", [ticket_id]).fetchone()
                if not owner:
                    raise ValueError("Unknown ticket")
                started = self._conn.execute("SELECT started_at FROM attempts WHERE ticket_id=? AND attempt_no=?", [ticket_id, attempt_no]).fetchone()
                self._conn.execute(
                    "INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [ticket_id, attempt_no, rev, str(worktree_path), branch_sha, stage, status, rung, started[0] if started else now, now],
                )
                self._conn.execute("INSERT OR REPLACE INTO stage_handoffs VALUES (?,?,?,?,?,?)", [ticket_id, attempt_no, stage, _json(payload), evidence_call_id, now])
                response.update(project_id=owner[0], ticket_id=ticket_id, attempt_no=attempt_no, stage=stage, status=status, rev=rev)
            return response

    def apply_verdict(self, *, project_id, ticket_id, action, expected_rev, reason="", request_id=None):
        with self._mutation("verdict.apply", request_id) as (now, response):
            if now:
                if action not in ("confirm", "reject"):
                    raise ValueError("Expected confirm or reject")
                row = self._conn.execute("SELECT project_id,current_rev FROM tickets WHERE ticket_id=?", [ticket_id]).fetchone()
                if not row or row[0] != project_id:
                    raise UnknownProjectError(project_id)
                if expected_rev != row[1]:
                    raise RevisionConflictError(f"Current revision is {row[1]}")
                state = "confirmed" if action == "confirm" else "rejected"
                identity = uuid4().hex
                self._conn.execute("INSERT INTO verdicts VALUES (?,?,?,?,?,?,?,?)", [identity, project_id, ticket_id, action, expected_rev, row[1], reason, now])
                self._conn.execute("UPDATE tickets SET state=?,updated_at=? WHERE ticket_id=?", [state, now, ticket_id])
                response.update(verdict_id=identity, project_id=project_id, ticket_id=ticket_id, state=state, applied_rev=row[1])
            return response

    def list_events(self, *, after_seq=0, project_id=None, limit=200):
        return self._rows("SELECT * FROM events_log WHERE seq>? AND (? IS NULL OR project_id=?) ORDER BY seq LIMIT ?", [after_seq, project_id, project_id, limit])

    def reconcile_on_startup(self):
        with self.transaction() as db:
            now = render_ts(self.clock())
            count = db.execute("UPDATE attempts SET status='interrupted',updated_at=? WHERE status='running'", [now]).fetchone()[0]
            seq = self._event(now, "service_recovered", {"interrupted_attempts": count})
            return {"interrupted_attempts": count, "last_event_seq": seq}
