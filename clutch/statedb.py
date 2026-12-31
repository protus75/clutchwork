"""Transactional live state owned by the per-user service."""

import json
import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import duckdb

from clutch.box import DECLINE_REASON_CODES, MESSAGE_CLASSES, DeclineReasonCode
from clutch.journal import render_ts
from clutch.tickets import KINDS, PRIORITIES

VALID_BOX_STATES = frozenset({"pending", "ticket", "tombstone", "declined"})
VALID_REVIEW_STATUSES = frozenset({"pending", "approve", "snag", "rma", "needs_refresh", "stale_plan"})
VALID_TICKET_STATES = frozenset({"draft", "confirmed", "rejected", "merged", "already_satisfied", "snag", "rma", "escalated", "premise_failed", "incomplete"})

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


class UnknownBoxItemError(StateDBError):
    pass


class SchemaVersionError(StateDBError):
    pass


class DuplicateProjectError(StateDBError):
    pass


class UnknownProjectError(StateDBError):
    pass


class DuplicateRowError(StateDBError):
    pass


class UnknownTicketError(StateDBError):
    pass


class UnknownRowError(StateDBError):
    pass


def _table(queue):
    if queue not in ("impromptu", "roadmap"):
        raise ValueError("Expected impromptu or roadmap")
    return queue + "_rows"


class RevisionConflictError(StateDBError):
    pass


def _json(value):
    return json.dumps(value, allow_nan=False)


def _decode_revision(row):
    for key in ("spec", "fence", "boundary"):
        row[key] = json.loads(row[key + "_json"])
    return row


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

    def _queue_rows(self, queue):
        rows = self._rows(f"SELECT r.*,p.slug AS project_slug FROM {_table(queue)} r JOIN projects p ON r.project_id=p.id ORDER BY row_id")
        by_id = {}
        for row in rows:
            row.update(depends_on=[], runs_before=[])
            by_id[row["row_id"]] = row
        for edge in self._rows("SELECT d.*,p.slug FROM row_dependencies d JOIN projects p ON p.id=d.target_project_id WHERE source_queue=? ORDER BY p.slug,target_stem", [queue]):
            row = by_id[edge["source_row_id"]]
            prefix = "" if row["project_id"] == edge["target_project_id"] else edge["slug"] + ":"
            row[edge["edge_kind"]].append(prefix + edge["target_stem"])
        return rows

    def list_impromptu_rows(self, *, project=None, include_merged=True):
        with self.transaction():
            return [r for r in self._queue_rows("impromptu") if (project is None or r["project_slug"] == project) and (include_merged or r["state"] != "merged")]

    def list_roadmap_rows(self, *, project=None, milestone=None, include_merged=True):
        with self.transaction():
            return [
                r
                for r in self._queue_rows("roadmap")
                if (project is None or r["project_slug"] == project) and (milestone is None or r["milestone"] == milestone) and (include_merged or r["state"] != "merged")
            ]

    def add_impromptu_row(self, *, project, stem, kind="feature", priority="P1", content, depends_on=(), runs_before=(), state="confirmed", merged_sha=None, request_id=None):
        with self._mutation("impromptu.add", request_id) as (now, response):
            if now:
                row = dict(project_slug=project, stem=stem, kind=kind, priority=priority, content=content, depends_on=depends_on, runs_before=runs_before, state=state, merged_sha=merged_sha)
                response.update(self._save_rows("impromptu", [row], now, add=True))
            return response

    def upsert_roadmap_row(
        self, *, milestone, project, stem, owner="roadmap", kind="feature", priority="P1", content, depends_on=(), runs_before=(), state="confirmed", merged_sha=None, row_id=None, request_id=None
    ):
        with self._mutation("roadmap.upsert", request_id) as (now, response):
            if now:
                row = dict(
                    project_slug=project,
                    stem=stem,
                    kind=kind,
                    priority=priority,
                    content=content,
                    depends_on=depends_on,
                    runs_before=runs_before,
                    state=state,
                    merged_sha=merged_sha,
                    milestone=milestone,
                    owner=owner,
                    row_id=row_id,
                )
                response.update(self._save_rows("roadmap", [row], now))
            return response

    def list_doc_provenance(self, *, row_id=None, doc_path=None):
        return self._rows("SELECT * FROM doc_provenance WHERE (? IS NULL OR row_id=?) AND (? IS NULL OR doc_path=?) ORDER BY row_id,doc_path,heading", [row_id, row_id, doc_path, doc_path])

    def preview_roadmap_fold(self, *, proposals, changed_sections):
        with self.transaction():
            return self._plan_fold(proposals, changed_sections)

    def _plan_fold(self, proposals, changed_sections):
        current = {(r["project_slug"], r["stem"]): r for r in self._queue_rows("roadmap")}
        next_id = max((r["row_id"] for r in current.values()), default=0) + 1
        tickets = self._rows("""
            SELECT p.slug,t.stem,t.ticket_id,t.state,v.review_status,
                   EXISTS(SELECT 1 FROM attempts a WHERE a.ticket_id=t.ticket_id AND a.status='running') AS running
            FROM tickets t JOIN projects p ON p.id=t.project_id
            JOIN ticket_revisions v ON v.ticket_id=t.ticket_id AND v.rev=t.current_rev
            ORDER BY p.slug,t.stem""")
        running = {(t["slug"], t["stem"]) for t in tickets if t["running"]}
        merged = {k for k, r in current.items() if r["state"] in ("merged", "already_satisfied")}
        affected = {p["row_id"] for p in self.list_doc_provenance() if p["doc_path"] in changed_sections and changed_sections[p["doc_path"]].get(p["heading"]) != p["content_hash"]}
        result = dict(inserted=0, updated=0, unchanged=0, preserved_merged=[], preserved_in_flight=[], rows=[], provenance=[], stale_plan_tickets=[])
        for proposal in proposals:
            row = proposal.copy()
            sources = row.pop("provenance")
            key = row["project_slug"], row["stem"]
            old = current.get(key)
            if key in merged or key in running:
                result["preserved_merged" if key in merged else "preserved_in_flight"].append(":".join(key))
                continue
            if old:
                number = old["row_id"]
                if any(old[k] != v for k, v in row.items()):
                    result["updated"] += 1
                    affected.add(number)
                else:
                    result["unchanged"] += 1
            else:
                number = next_id
                next_id += 1
                result["inserted"] += 1
            row.update(row_id=number, state=old["state"] if old else "confirmed", merged_sha=old["merged_sha"] if old else None)
            result["rows"].append(row)
            result["provenance"].extend(dict(p, row_id=number) for p in sources)
        for ticket in tickets:
            key = ticket["slug"], ticket["stem"]
            if (
                key not in merged
                and key not in running
                and ticket["state"] == "confirmed"
                and ticket["review_status"] in ("approve", "needs_refresh")
                and current.get(key, {}).get("row_id") in affected
            ):
                result["stale_plan_tickets"].append(ticket["ticket_id"])
        return result

    def apply_roadmap_fold(self, *, proposals, changed_sections, request_id=None):
        with self._mutation("roadmap.fold", request_id) as (now, response):
            if now:
                response.update(self._plan_fold(proposals, changed_sections))
                self._save_rows("roadmap", response["rows"], now, importing=True)
                for row in response["rows"]:
                    self._conn.execute("DELETE FROM doc_provenance WHERE row_id=?", [row["row_id"]])
                for source in response["provenance"]:
                    self._conn.execute("INSERT INTO doc_provenance VALUES (?,?,?,?,?,?)", [uuid4().hex, source["row_id"], source["doc_path"], source["heading"], source["content_hash"], now])
                for tid in response["stale_plan_tickets"]:
                    self._conn.execute("UPDATE ticket_revisions SET review_status='stale_plan' WHERE ticket_id=? AND rev=(SELECT current_rev FROM tickets WHERE ticket_id=?)", [tid, tid])
            return response

    def order_row(self, *, queue, project=None, stem=None, row_id=None, priority=None, depends_on=None, runs_before=None, request_id=None):
        with self._mutation("row.order", request_id) as (now, response):
            if now:
                for row in self._queue_rows(queue):
                    matches = row["row_id"] == row_id if row_id is not None else (row["project_slug"], row["stem"]) == (project, stem)
                    if matches:
                        for field, value in (("priority", priority), ("depends_on", depends_on), ("runs_before", runs_before)):
                            if value is not None:
                                row[field] = value
                        response.update(self._save_rows(queue, [row], now))
                        break
                else:
                    raise UnknownRowError(row_id or stem)
            return response

    def has_import_request(self, request_id):
        return bool(self._rows("SELECT 1 FROM idempotency_keys WHERE method='workspace.import' AND request_id=?", [request_id]))

    def import_queue_rows(self, *, queue, parsed_rows, request_id=None):
        with self._mutation("workspace.import", request_id) as (now, response):
            if now:
                response.update(self._save_rows(queue, parsed_rows, now, importing=True))
            return response

    def _save_rows(self, queue, changes, now, *, add=False, importing=False):
        table = _table(queue)
        projects = {p["slug"]: p["id"] for p in self.list_projects()}
        current = self._queue_rows(queue)
        by_key = {(r["project_slug"], r["stem"]): r for r in current}
        by_id = {r["row_id"]: r for r in current}
        next_id = max(by_id, default=0) + 1
        counts = dict(inserted=0, updated=0, unchanged=0)
        fields = ["project_id", "stem", "kind", "priority", "content", "state", "merged_sha"]
        if queue == "roadmap":
            fields.extend(["milestone", "owner"])
        # In a manually edited file, an appended number can already be taken in the DB.
        references = by_id.copy()
        if importing:
            references.update({r["row_id"]: r for r in changes})
        for change in changes:
            row = change.copy()
            slug, stem = row["project_slug"], row["stem"]
            if slug not in projects:
                raise UnknownProjectError(slug)
            row["project_id"] = projects[slug]
            old = by_key.get((slug, stem))
            if not importing and row.get("row_id") is not None:
                selected = by_id.get(row["row_id"])
                if not selected:
                    raise UnknownRowError(row["row_id"])
                if old and old != selected:
                    raise DuplicateRowError(stem)
                old = selected
            if old and add:
                raise DuplicateRowError(stem)
            if old and old["state"] == "merged":
                if importing:
                    counts["unchanged"] += 1
                    continue
                row.update(state="merged", merged_sha=old["merged_sha"])
            if row["kind"] not in KINDS or row["priority"] not in PRIORITIES or not stem.strip() or not row["content"].strip():
                raise ValueError("Supply a kind, priority, stem and content")
            if queue == "roadmap" and (not row["milestone"].strip() or "\n" in row["milestone"]):
                raise ValueError("Supply a single-line milestone")
            number = old["row_id"] if old else next_id
            edges = []
            for field in ("depends_on", "runs_before"):
                targets = set()
                if not isinstance(row[field], (tuple, list)):
                    raise ValueError("Expected a list of references")
                for token in row[field]:
                    if not isinstance(token, str) or not token or any(c.isspace() for c in token) or "," in token:
                        raise ValueError("Invalid reference")
                    if token.startswith("#"):
                        if not token[1:].isdecimal():
                            raise ValueError("Invalid row number")
                        target = references.get(int(token[1:]))
                        if not target:
                            raise UnknownRowError(token)
                        project, name = target["project_slug"], target["stem"]
                    else:
                        project, _, name = token.rpartition(":")
                        if not name or token.startswith(":") or ":" in project:
                            raise ValueError("Invalid reference")
                        project = project or slug
                    if project not in projects:
                        raise UnknownProjectError(project)
                    targets.add((project, name))
                row[field] = []
                for project, name in sorted(targets):
                    row[field].append(name if project == slug else project + ":" + name)
                    edges.append([queue, number, field, queue, projects[project], name])
            values = [row[f] for f in fields]
            if old:
                if all(row[f] == old[f] for f in [*fields, "depends_on", "runs_before"]):
                    counts["unchanged"] += 1
                    continue
                assignments = ",".join(f + "=?" for f in fields)
                self._conn.execute(f"UPDATE {table} SET {assignments},updated_at=? WHERE row_id=?", [*values, now, number])
                self._conn.execute("DELETE FROM row_dependencies WHERE source_queue=? AND source_row_id=?", [queue, number])
                counts["updated"] += 1
            else:
                names = ",".join(fields)
                marks = ",".join("?" for f in fields)
                self._conn.execute(f"INSERT INTO {table} (row_id,{names},created_at,updated_at) VALUES (?,{marks},?,?)", [number, *values, now, now])
                counts["inserted"] += 1
                next_id += 1
            if edges:
                self._conn.executemany("INSERT INTO row_dependencies VALUES (?,?,?,?,?,?)", edges)
        rows = self._queue_rows(queue)
        if importing:
            return dict(queue=queue, rows=rows, **counts)
        return next(r for r in rows if r["row_id"] == number)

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

    def set_revision_review_status(self, *, ticket_id, rev, review_status, request_id=None):
        with self._mutation("ticket.revision_status", request_id) as (now, response):
            if now:
                if review_status not in VALID_REVIEW_STATUSES:
                    raise ValueError(review_status)
                ticket = self.get_ticket(ticket_id=ticket_id)
                if not ticket or rev is None or not self.get_ticket_revision(ticket_id=ticket_id, rev=rev):
                    raise UnknownTicketError((ticket_id, rev))
                self._conn.execute("UPDATE ticket_revisions SET review_status=? WHERE ticket_id=? AND rev=?", [review_status, ticket_id, rev])
                response.update(ticket_id=ticket_id, project_id=ticket["project_id"], rev=rev, review_status=review_status)
            return response

    def set_ticket_state(self, *, ticket_id, state, request_id=None):
        with self._mutation("ticket.set_state", request_id) as (now, response):
            if now:
                if state not in VALID_TICKET_STATES:
                    raise ValueError(state)
                ticket = self.get_ticket(ticket_id=ticket_id)
                if not ticket:
                    raise UnknownTicketError(ticket_id)
                self._conn.execute("UPDATE tickets SET state=?, updated_at=? WHERE ticket_id=?", [state, now, ticket_id])
                response.update(ticket_id=ticket_id, project_id=ticket["project_id"], state=state)
            return response

    def list_tickets(self, *, project_id=None, state=None):
        return self._rows("SELECT * FROM tickets WHERE project_id=coalesce(?,project_id) AND state=coalesce(?,state) ORDER BY project_id,stem", [project_id, state])

    def get_ticket(self, *, ticket_id=None, project_id=None, stem=None):
        if ticket_id is not None and project_id is None and stem is None:
            rows = self._rows("SELECT * FROM tickets WHERE ticket_id=?", [ticket_id])
        elif ticket_id is None and project_id is not None and stem is not None:
            rows = self._rows("SELECT * FROM tickets WHERE project_id=? AND stem=?", [project_id, stem])
        else:
            raise ValueError("Supply ticket_id alone or project_id and stem")
        return rows[0] if rows else None

    def get_ticket_revision(self, *, ticket_id, rev=None):
        rows = self._rows("SELECT r.* FROM ticket_revisions r JOIN tickets t USING(ticket_id) WHERE ticket_id=? AND r.rev=coalesce(?,t.current_rev)", [ticket_id, rev])
        return _decode_revision(rows[0]) if rows else None

    def list_ticket_revisions(self, *, ticket_id):
        return [_decode_revision(row) for row in self._rows("SELECT * FROM ticket_revisions WHERE ticket_id=? ORDER BY rev", [ticket_id])]

    def list_attempts(self, *, ticket_id):
        return self._rows("SELECT * FROM attempts WHERE ticket_id=? ORDER BY attempt_no", [ticket_id])

    def list_stage_handoffs(self, *, ticket_id, attempt_no=None, stage=None):
        rows = self._rows(
            "SELECT * FROM stage_handoffs WHERE ticket_id=? AND attempt_no=coalesce(?,attempt_no) AND stage=coalesce(?,stage) ORDER BY attempt_no,created_at",
            [ticket_id, attempt_no, stage],
        )
        for row in rows:
            row["payload"] = json.loads(row["payload_json"])
        return rows

    def mark_ticket_already_satisfied(self, *, ticket_id, request_id=None):
        with self._mutation("ticket.mark_already_satisfied", request_id) as (now, response):
            if now:
                ticket = self.get_ticket(ticket_id=ticket_id)
                if not ticket:
                    raise UnknownTicketError(ticket_id)
                self._conn.execute("UPDATE tickets SET state='already_satisfied',updated_at=? WHERE ticket_id=?", [now, ticket_id])
                queue, row_id = ticket["source_kind"], ticket["source_row_id"]
                if queue in ("impromptu", "roadmap") and row_id is not None:
                    self._conn.execute(f"UPDATE {_table(queue)} SET state='already_satisfied',merged_sha=NULL,updated_at=? WHERE row_id=?", [now, row_id])
                response.update(ticket_id=ticket_id, project_id=ticket["project_id"], state="already_satisfied")
            return response

    def mark_ticket_merged(self, *, ticket_id, merged_sha, request_id=None):
        with self._mutation("ticket.mark_merged", request_id) as (now, response):
            if now:
                if not isinstance(merged_sha, str) or not merged_sha.strip():
                    raise ValueError("Supply a non-blank merged_sha")
                ticket = self.get_ticket(ticket_id=ticket_id)
                if not ticket:
                    raise UnknownTicketError(ticket_id)
                self._conn.execute("UPDATE tickets SET state='merged',updated_at=? WHERE ticket_id=?", [now, ticket_id])
                queue, row_id = ticket["source_kind"], ticket["source_row_id"]
                if queue in ("impromptu", "roadmap") and row_id is not None:
                    self._conn.execute(f"UPDATE {_table(queue)} SET state='merged',merged_sha=?,updated_at=? WHERE row_id=?", [merged_sha, now, row_id])
                response.update(ticket_id=ticket_id, project_id=ticket["project_id"], state="merged", merged_sha=merged_sha)
            return response

    def record_handoff(self, *, ticket_id, attempt_no, rev, worktree_path, branch_sha, stage, status, rung, payload, evidence_call_id=None, request_id=None):
        with self._mutation("handoff.record", request_id) as (now, response):
            if now:
                owner = self._conn.execute("SELECT project_id FROM tickets WHERE ticket_id=?", [ticket_id]).fetchone()
                if not owner:
                    raise UnknownTicketError(ticket_id)
                started = self._conn.execute("SELECT started_at FROM attempts WHERE ticket_id=? AND attempt_no=?", [ticket_id, attempt_no]).fetchone()
                self._conn.execute(
                    "INSERT OR REPLACE INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [ticket_id, attempt_no, rev, str(worktree_path), branch_sha, stage, status, rung, started[0] if started else now, now],
                )
                self._conn.execute("INSERT OR REPLACE INTO stage_handoffs VALUES (?,?,?,?,?,?)", [ticket_id, attempt_no, stage, _json(payload), evidence_call_id, now])
                response.update(project_id=owner[0], ticket_id=ticket_id, attempt_no=attempt_no, stage=stage, status=status, rev=rev)
            return response

    def add_suggestion_box_item(self, *, box_id, project_id, message_class, summary, payload=None, request_id=None) -> dict:
        with self._mutation("box.add", request_id) as (now, response):
            if now:
                if project_id is None or not self.get_project(project_id=project_id):
                    raise UnknownProjectError(project_id)
                if not all(isinstance(v, str) and v.strip() for v in (box_id, summary)):
                    raise ValueError("Supply a nonblank box_id and summary")
                if message_class not in MESSAGE_CLASSES:
                    raise ValueError(f"Expected a message class in {MESSAGE_CLASSES}")
                if payload is None:
                    payload = {}
                if not isinstance(payload, dict):
                    raise ValueError("Supply a payload dict")
                if self.get_suggestion_box_item(box_id=box_id):
                    raise DuplicateRowError(box_id)
                self._conn.execute("INSERT INTO suggestion_box VALUES (?,?,?,?,?,?,?,?)", [box_id, project_id, message_class, summary, _json(payload), "pending", now, now])
                response.update(self.get_suggestion_box_item(box_id=box_id))
            return response

    def get_suggestion_box_item(self, *, box_id) -> dict | None:
        rows = self._rows("SELECT * FROM suggestion_box WHERE box_id=?", [box_id])
        if not rows:
            return None
        return dict(rows[0], payload=json.loads(rows[0]["payload_json"]))

    def list_suggestion_box(self, *, project_id=None, state=None) -> list[dict]:
        if state is not None and (not isinstance(state, str) or state not in VALID_BOX_STATES):
            raise ValueError(f"Expected a state in {VALID_BOX_STATES}")
        rows = self._rows("SELECT * FROM suggestion_box WHERE project_id=coalesce(?,project_id) AND state=coalesce(?,state) ORDER BY created_at,box_id", [project_id, state])
        return [dict(row, payload=json.loads(row["payload_json"])) for row in rows]

    def record_suggestion_box_duplicate(self, *, box_id: str, source: str, request_id: str | None = None) -> dict:
        with self._mutation("box.dedup", request_id) as (now, response):
            if now:
                if not isinstance(source, str) or not source.strip():
                    raise ValueError("Supply a nonblank duplicate source")
                item = self.get_suggestion_box_item(box_id=box_id)
                if item is None:
                    raise UnknownBoxItemError(box_id)
                if item["state"] != "pending":
                    raise ValueError("Select a pending item to count duplicates")
                payload = item["payload"]
                payload["duplicate_count"] = payload.get("duplicate_count", 0) + 1
                payload.setdefault("duplicate_sources", []).append(source.strip())
                self._conn.execute("UPDATE suggestion_box SET payload_json=?,updated_at=? WHERE box_id=?", [_json(payload), now, box_id])
                response.update(self.get_suggestion_box_item(box_id=box_id))
            return response

    def dedup_candidates(self, *, project_id: str | None = None, include_merged: bool = False) -> list[dict]:
        candidates = [
            dict(kind="suggestion_box", ref=row["box_id"], project_id=row["project_id"], text=row["summary"], state=row["state"])
            for row in self.list_suggestion_box(project_id=project_id, state=None if include_merged else "pending")
        ]
        for kind, rows in (("impromptu", self.list_impromptu_rows()), ("roadmap", self.list_roadmap_rows())):
            for row in rows:
                if project_id is not None and row["project_id"] != project_id:
                    continue
                if not include_merged and row["state"] in ("merged", "already_satisfied"):
                    continue
                ref = f"{row['project_slug']}:{row['stem']}"
                candidates.append(dict(kind=kind, ref=ref, project_id=row["project_id"], text=f"{row['stem']}: {row['content']}", state=row["state"]))
        return sorted(candidates, key=lambda row: (row["kind"], row["ref"]))

    def resolve_suggestion_box_item(self, *, box_id, state, link, rationale, reason_code: DeclineReasonCode | None = None, request_id=None) -> dict:
        with self._mutation("box.resolve", request_id) as (now, response):
            if now:
                if state not in ("ticket", "tombstone", "declined"):
                    raise ValueError("Expected ticket, tombstone or declined")
                if not all(isinstance(v, str) and v.strip() for v in (link, rationale)):
                    raise ValueError("Supply a nonblank link and rationale")
                if state == "ticket":
                    if reason_code is not None:
                        raise ValueError("ticket requires a null reason_code")
                elif reason_code not in DECLINE_REASON_CODES:
                    raise ValueError(f"Expected a reason_code in {DECLINE_REASON_CODES}")
                item = self.get_suggestion_box_item(box_id=box_id)
                if item is None:
                    raise UnknownBoxItemError(box_id)
                if item["state"] != "pending":
                    raise ValueError("Only pending items can be resolved")
                payload = item["payload"]
                payload["resolution"] = dict(kind=state, link=link, rationale=rationale, reason_code=reason_code)
                self._conn.execute("UPDATE suggestion_box SET payload_json=?,state=?,updated_at=? WHERE box_id=?", [_json(payload), state, now, box_id])
                response.update(self.get_suggestion_box_item(box_id=box_id))
            return response

    def review_vendor_counts(self, *, project_id=None) -> dict[str, int]:
        rows = self._rows(
            """
            WITH reviews AS (
                SELECT try_cast(payload_json AS JSON) AS payload
                FROM stage_handoffs JOIN tickets USING(ticket_id)
                WHERE stage='review' AND project_id=coalesce(?,project_id)
            )
            SELECT json_extract_string(payload, '$.review_vendor') AS vendor,
                   json_extract_string(payload, '$.review_vendor_reason') AS reason, count(*) AS total
            FROM reviews GROUP BY vendor, reason""",
            [project_id],
        )
        counts = {"distinct": 0, "same": 0, "none_routed": 0, "held": 0}
        for row in rows:
            vendor, reason = row["vendor"], row["reason"]
            if vendor == "distinct" and reason is None:
                counts["distinct"] += row["total"]
            elif vendor == "same" and reason in ("none_routed", "held"):
                counts["same"] += row["total"]
                counts[reason] += row["total"]
        return counts

    def decline_reason_counts(self, *, project_id=None) -> dict[str, int]:
        rows = self._rows(
            """
            SELECT code, count(*) AS total FROM (
                SELECT json_extract_string(payload_json, '$.resolution.reason_code') AS code
                FROM suggestion_box WHERE state IN ('declined','tombstone') AND project_id=coalesce(?,project_id)
                UNION ALL
                SELECT json_extract_string(spec_json, '$.requisition.reason_code') AS code
                FROM ticket_revisions JOIN tickets USING(ticket_id)
                WHERE review_status='rma' AND project_id=coalesce(?,project_id)
            ) GROUP BY code""",
            [project_id, project_id],
        )
        counts = {row["code"]: row["total"] for row in rows}
        return {code: counts.get(code, 0) for code in DECLINE_REASON_CODES}

    def apply_verdict(self, *, project_id, ticket_id, action, expected_rev, reason="", reason_code: DeclineReasonCode | None = None, request_id=None):
        with self._mutation("verdict.apply", request_id) as (now, response):
            if now:
                if action not in ("confirm", "reject"):
                    raise ValueError("Expected confirm or reject")
                if reason_code is not None:
                    if action != "reject" or reason_code not in DECLINE_REASON_CODES:
                        raise ValueError(f"Only reject accepts a reason_code from {DECLINE_REASON_CODES}")
                    response["reason_code"] = reason_code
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
