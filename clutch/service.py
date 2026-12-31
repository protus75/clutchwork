"""Local newline JSON RPC for the single DuckDB writer."""

import argparse
import asyncio
import fcntl
import json
import os
import re
import sys
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from uuid import uuid4

from clutch.fold import FoldError, fold_documents
from clutch.journal import render_ts
from clutch.seams import ProcessExec, spawn_detached
from clutch.statedb import DuplicateProjectError, DuplicateRowError, RevisionConflictError, StateDB, UnknownProjectError, UnknownRowError, UnknownTicketError, default_data_dir, default_db_path
from clutch.unified_serve import build_unified_serve
from clutch.workspace import WorkspaceError, check_digest, default_workspace_dir, parse_impromptu, parse_roadmap, write_view

ERROR_CODES = frozenset(
    {
        "FOLD_ERROR",
        "UNKNOWN_TICKET",
        "DUPLICATE_ROW",
        "UNKNOWN_ROW",
        "WORKSPACE_ERROR",
        "INVALID_REQUEST",
        "UNKNOWN_METHOD",
        "DUPLICATE_PROJECT",
        "UNKNOWN_PROJECT",
        "REVISION_CONFLICT",
        "INTERNAL_ERROR",
    }
)


def default_socket_path(env=None, home=None):
    runtime = (os.environ if env is None else env).get("XDG_RUNTIME_DIR")
    return (Path(runtime) / "clutch" if runtime else default_data_dir(env, home)) / "service.sock"


def default_lock_path(db_path):
    return db_path.with_name("service.lock")


class ServiceError(Exception):
    def __init__(self, message="", *, code=None):
        super().__init__(message)
        self.code = code


class ServiceUnavailable(ServiceError):
    pass


class ServiceStartupTimeout(ServiceError):
    pass


class ServiceAlreadyRunning(ServiceError):
    def __init__(self, holder):
        super().__init__(f"Service already running: {holder}")
        self.holder = holder


class ServiceLock:
    def __init__(self, lock_path, *, clock=lambda: datetime.now(UTC), socket_path=None, db_path=None):
        self.path = Path(lock_path)
        self.clock = clock
        self.socket_path = socket_path
        self.db_path = db_path
        self._file = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = self.path.open("a+")
        try:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                stream.seek(0)
                try:
                    holder = json.load(stream)
                except ValueError:
                    holder = None
                raise ServiceAlreadyRunning(holder) from None
            stream.truncate(0)
            json.dump(
                dict(pid=os.getpid(), socket_path=str(self.socket_path) if self.socket_path else None, db_path=str(self.db_path) if self.db_path else None, started_at=render_ts(self.clock())), stream
            )
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            raise
        self._file = stream
        return self

    def release(self):
        if self._file:
            self._file.close()
            self._file = None

    __enter__ = acquire

    def __exit__(self, *exc):
        self.release()


class ServiceDispatcher:
    def __init__(
        self, db, *, pid=None, db_path=None, socket_path=None, clock=lambda: datetime.now(UTC), recovery=None, on_shutdown=None, workspace_dir=None, fold_synthesizer=None, http_url=None, service=None
    ):
        self.fold_synthesizer = fold_synthesizer
        self.workspace_dir = workspace_dir
        self.db = db
        self.info = dict(
            status="ok",
            http_url=http_url,
            pid=pid or os.getpid(),
            db_path=str(db_path or db.path),
            socket_path=str(socket_path) if socket_path else None,
            started_at=render_ts(clock()),
            recovery=recovery,
        )
        self.on_shutdown = on_shutdown
        self.methods = {
            "project.register": db.register_project,
            "impromptu.add": db.add_impromptu_row,
            "roadmap.upsert": db.upsert_roadmap_row,
            "impromptu.list": db.list_impromptu_rows,
            "roadmap.list": db.list_roadmap_rows,
            "doc_provenance.list": db.list_doc_provenance,
            "row.order": db.order_row,
            "workspace.import": db.import_queue_rows,
            "project.list": db.list_projects,
            "project.get": db.get_project,
            "ticket.upsert": db.upsert_ticket,
            "ticket.list": db.list_tickets,
            "ticket.get": db.get_ticket,
            "ticket.revision": db.get_ticket_revision,
            "ticket.revisions": db.list_ticket_revisions,
            "ticket.attempts": db.list_attempts,
            "ticket.mark_merged": db.mark_ticket_merged,
            "handoff.list": db.list_stage_handoffs,
            "worker.handoff": self._worker_handoff,
            "handoff.record": db.record_handoff,
            "verdict.apply": db.apply_verdict,
            "events.list": db.list_events,
        }

        if service:
            self.methods.update({"serve.start": service.start_serve, "serve.stop": service.stop_serve, "serve.status": service.serve_status})

    def dispatch(self, request):
        identity = None
        try:
            if not isinstance(request, dict):
                raise ValueError("Expected object")
            identity = request.get("id")
            method = request.get("method")
            params = request.get("params", {})
            if type(identity) not in (str, int) or not isinstance(method, str) or not isinstance(params, dict):
                raise ValueError("Expected id, method and object params")
            if method in ("ping", "shutdown"):
                if params:
                    raise ValueError("Unexpected parameters")
                if method == "shutdown" and self.on_shutdown:
                    self.on_shutdown()
                result = self.info
            elif method in ("impromptu.add", "roadmap.upsert", "row.order", "workspace.import", "workspace.status"):
                result = self._workspace(method, str(identity), **params)
            elif method == "roadmap.fold":
                result = self._roadmap_fold(str(identity), **params)
            elif method in self.methods:
                if method in ("project.register", "ticket.upsert", "handoff.record", "worker.handoff", "ticket.mark_merged", "verdict.apply"):
                    params = dict(params)
                    params.setdefault("request_id", str(identity))
                result = self.methods[method](**params)
                if not result and method in ("ticket.get", "ticket.revision", "ticket.revisions", "ticket.attempts", "handoff.list") and params.get("ticket_id") is not None:
                    if not self.db.get_ticket(ticket_id=params["ticket_id"]):
                        raise UnknownTicketError(params["ticket_id"])
            else:
                return {"id": identity, "error": {"code": "UNKNOWN_METHOD", "message": method}}
            return {"id": identity, "result": result}
        except Exception as exc:
            code = "INTERNAL_ERROR"
            for error, name in (
                (DuplicateProjectError, "DUPLICATE_PROJECT"),
                (DuplicateRowError, "DUPLICATE_ROW"),
                (UnknownTicketError, "UNKNOWN_TICKET"),
                (UnknownRowError, "UNKNOWN_ROW"),
                (WorkspaceError, "WORKSPACE_ERROR"),
                (FoldError, "FOLD_ERROR"),
                (UnknownProjectError, "UNKNOWN_PROJECT"),
                (RevisionConflictError, "REVISION_CONFLICT"),
                ((TypeError, ValueError), "INVALID_REQUEST"),
            ):
                if isinstance(exc, error):
                    code = name
                    break
            return {"id": identity, "error": {"code": code, "message": str(exc)}}

    def _worker_handoff(
        self,
        *,
        ticket_id,
        attempt_no,
        rev,
        worktree_path,
        branch_sha,
        outcome,
        summary,
        rejected_simpler_approach,
        verification_ran,
        findings=None,
        second_problems=None,
        evidence_call_id=None,
        rung="implement",
        request_id=None,
    ):
        if outcome not in ("ok", "already_satisfied", "premise_failed", "incomplete"):
            raise ValueError("Supply ok, already_satisfied, premise_failed or incomplete")
        if any(type(n) is not int or n < 1 for n in (attempt_no, rev)):
            raise ValueError("Supply positive integers for attempt_no and rev")
        if not all(isinstance(s, str) and s.strip() for s in (ticket_id, worktree_path, branch_sha, summary, rejected_simpler_approach, rung)):
            raise ValueError("Supply non-blank ticket_id, worktree_path, branch_sha, summary, rejected_simpler_approach and rung")
        if not isinstance(verification_ran, list) or not all(isinstance(command, str) for command in verification_ran):
            raise ValueError("Supply verification_ran as a list of strings")
        if any(value is not None and not isinstance(value, list) for value in (findings, second_problems)):
            raise ValueError("Supply findings and second_problems as lists")
        if evidence_call_id is not None and not isinstance(evidence_call_id, str):
            raise ValueError("Supply evidence_call_id as a string")
        payload = dict(
            outcome=outcome, summary=summary, rejected_simpler_approach=rejected_simpler_approach, verification_ran=verification_ran, findings=findings or [], second_problems=second_problems or []
        )
        return self.db.record_handoff(
            ticket_id=ticket_id,
            attempt_no=attempt_no,
            rev=rev,
            worktree_path=worktree_path,
            branch_sha=branch_sha,
            stage="run_record",
            status="completed" if outcome in ("ok", "already_satisfied") else outcome,
            rung=rung,
            payload=payload,
            evidence_call_id=evidence_call_id,
            request_id=request_id,
        )

    def _directory(self, workspace):
        directory = Path(workspace) if workspace else self.workspace_dir
        if directory:
            directory = Path(directory).resolve()
            if any(directory.is_relative_to(p["root_path"]) for p in self.db.list_projects()):
                raise WorkspaceError("Choose a workspace outside registered projects")
        return directory

    def _roadmap_fold(self, identity, *, paths, dry_run=False, workspace=None, milestone=None, request_id=None):
        directory = self._directory(workspace)
        result = fold_documents(db=self.db, paths=paths, workspace_dir=directory, dry_run=dry_run, milestone=milestone, synthesize_fn=self.fold_synthesizer, request_id=request_id or identity)
        if not dry_run and directory:
            try:
                result["render"] = write_view(directory, "roadmap", self.db.list_roadmap_rows())
            except OSError as exc:
                raise WorkspaceError(str(exc)) from exc
        return result

    def _workspace(self, method, identity, *, workspace=None, **params):
        directory = self._directory(workspace)
        if not directory and method.startswith("workspace."):
            raise WorkspaceError("Supply a workspace directory")
        parsers = {"impromptu": parse_impromptu, "roadmap": parse_roadmap}
        try:
            if method == "workspace.status":
                return {q: check_digest(directory / f"{q}.md", q) for q in parsers}
            queue = method.split(".")[0] if method in ("impromptu.add", "roadmap.upsert") else params.get("queue")
            if queue not in parsers:
                raise ValueError("Expected impromptu or roadmap")
            params.setdefault("request_id", identity)
            importing = method == "workspace.import"
            if importing:
                path = directory / f"{queue}.md"
                # Only force a render over the exact bytes reconciled by this request.
                source = None if self.db.has_import_request(params["request_id"]) else path.read_bytes()
                params["parsed_rows"] = [] if source is None else parsers[queue](source.decode())
            result = self.methods[method](**params)
            if directory:
                rows = self.methods[queue + ".list"]()
                result["render"] = write_view(directory, queue, rows, force=importing and source is not None and source == path.read_bytes())
            return result
        except (OSError, UnicodeError) as exc:
            raise WorkspaceError(str(exc)) from exc

    def dispatch_line(self, line):
        try:
            request = json.loads(line)
        except ValueError:
            request = None
        response = self.dispatch(request)
        if asyncio.iscoroutine(response.get("result")):
            return self._drain_response(response)
        return json.dumps(response) + "\n"

    async def _drain_response(self, response):
        response["result"] = await response["result"]
        return json.dumps(response) + "\n"


class StateService:
    def __init__(
        self,
        db_path,
        socket_path,
        *,
        lock_path=None,
        clock=lambda: datetime.now(UTC),
        server_factory=partial(asyncio.start_unix_server, cleanup_socket=False),
        chmod=os.chmod,
        workspace_dir=None,
        http_addr=None,
        http_server_factory=asyncio.start_server,
        ui_html_path=None,
        help_data=None,
        serve_active: bool = False,
        serve_factory=None,
        env=None,
        on_drain: Callable[[], Awaitable[None]] | None = None,
    ):
        self.serve_active = serve_active
        self.serve_factory = serve_factory or build_unified_serve
        self.env = os.environ if env is None else env
        self.serve_task = None
        self.serve_error = None
        self.serve_workspace = None
        self.on_drain = on_drain
        self.workspace_dir = workspace_dir
        self.socket_path = Path(socket_path)
        self.lock = ServiceLock(lock_path or default_lock_path(Path(db_path)), clock=clock, socket_path=socket_path, db_path=db_path)
        self.db = StateDB(db_path, clock=clock)
        self.http_viewer = None
        if http_addr is not None:
            from clutch.httpviewer import HttpViewerServer, parse_loopback_http

            host, port = parse_loopback_http(http_addr)
            self.http_viewer = HttpViewerServer(self.db, host=host, port=port, clock=clock, server_factory=http_server_factory, ui_html_path=ui_html_path, help_data=help_data)
        self.server_factory = server_factory
        self.chmod = chmod
        self.server = None
        self.stopping = asyncio.Event()
        self.clients = set()

    def serve_status(self):
        return dict(
            running=self.serve_task is not None and not self.serve_task.done(), pid=os.getpid(), workspace_dir=str(self.serve_workspace) if self.serve_workspace else None, error=self.serve_error
        )

    def start_serve(self, *, workspace_dir=None):
        if self.stopping.is_set():
            raise ServiceError("Service is shutting down")
        if not self.serve_status()["running"]:
            directory = self.dispatcher._directory(workspace_dir)
            loop = self.serve_factory(self.db, workspace_dir=directory, state_dir=self.db.path.parent, env=self.env)
            self.serve_workspace = directory
            self.serve_error = None
            self.serve_stop = asyncio.Event()
            self.serve_task = asyncio.create_task(self._run_serve(loop))
        return self.serve_status()

    async def _run_serve(self, loop):
        try:
            await loop.run(self.serve_stop)
        except Exception as exc:
            self.serve_error = str(exc)

    async def stop_serve(self):
        if self.serve_task is not None:
            self.serve_stop.set()
            await self.serve_task
        return self.serve_status()

    async def start(self):
        self.lock.acquire()
        self.stopping.clear()
        try:
            self.db.open()
            recovery = self.db.reconcile_on_startup()
            self.dispatcher = ServiceDispatcher(
                self.db, workspace_dir=self.workspace_dir, socket_path=self.socket_path, clock=self.db.clock, recovery=recovery, on_shutdown=self.stopping.set, service=self
            )
            self.socket_path.parent.mkdir(parents=True, exist_ok=True)
            self.socket_path.unlink(missing_ok=True)
            self.server = await self.server_factory(self._handle_client, str(self.socket_path))
            self.chmod(self.socket_path, 0o600)
            if self.http_viewer:
                await self.http_viewer.start()
                self.dispatcher.info["http_url"] = self.http_viewer.url
            if self.serve_active:
                self.start_serve()
        except BaseException:
            await self.stop()
            raise

    async def _handle_client(self, reader, writer):
        self.clients.add(writer)
        try:
            while not self.stopping.is_set() and (line := await reader.readline()):
                response = self.dispatcher.dispatch_line(line)
                if asyncio.iscoroutine(response):
                    response = await response
                writer.write(response.encode())
                await writer.drain()
        finally:
            self.clients.discard(writer)
            writer.close()
            await writer.wait_closed()

    async def stop(self):
        self.stopping.set()
        try:
            await self.stop_serve()
            if self.server:
                self.server.close()
                for writer in self.clients:
                    writer.close()
                await self.server.wait_closed()
            if self.http_viewer:
                await self.http_viewer.stop()
            if self.on_drain is not None:
                await self.on_drain()
        finally:
            try:
                self.db.close()
                # Socket removal signals that the writer has finished draining.
                if self.server:
                    self.socket_path.unlink(missing_ok=True)
                    self.server = None
            finally:
                self.lock.release()

    async def run(self):
        await self.start()
        try:
            await self.stopping.wait()
        finally:
            await self.stop()


async def unix_socket_transport(socket_path, payload_line, timeout, *, opener=asyncio.open_unix_connection):
    try:
        async with asyncio.timeout(timeout):
            reader, writer = await opener(str(socket_path))
            try:
                writer.write(payload_line.encode())
                await writer.drain()
                line = await reader.readline()
                if not line:
                    raise ServiceUnavailable("Connection closed")
                return line.decode()
            finally:
                writer.close()
                await writer.wait_closed()
    except OSError as exc:
        raise ServiceUnavailable(str(exc)) from exc


class ServiceClient:
    def __init__(self, socket_path, *, db_path=None, timeout=5.0, clock=lambda: datetime.now(UTC), sleep=asyncio.sleep, spawn=spawn_detached, transport=unix_socket_transport):
        self.socket_path = Path(socket_path)
        self.db_path = Path(db_path or default_db_path())
        self.timeout = timeout
        self.clock = clock
        self.sleep = sleep
        self.spawn = spawn
        self.transport = transport

    async def call(self, method, params=None, *, request_id=None, ensure_started=True):
        identity = request_id if request_id is not None else uuid4().hex
        line = json.dumps(dict(id=identity, method=method, params=params or {})) + "\n"
        try:
            return await self._exchange(identity, line, self.timeout)
        except ServiceUnavailable:
            if not ensure_started:
                raise
            self.spawn(
                [sys.executable, "-m", "clutch.service", "--db", str(self.db_path), "--socket", str(self.socket_path)],
                cwd=Path.cwd(),
                env=os.environ,
                output=self.db_path.with_name("service.log"),
            )
            start = self.clock()
            while True:
                remaining = self.timeout - (self.clock() - start).total_seconds()
                if remaining <= 0:
                    raise ServiceStartupTimeout(str(self.socket_path)) from None
                try:
                    ping_id = uuid4().hex
                    result = await self._exchange(ping_id, json.dumps(dict(id=ping_id, method="ping", params={})) + "\n", remaining)
                    if result.get("status") != "ok":
                        raise ServiceUnavailable("Service not ready")
                    break
                except ServiceUnavailable:
                    await self.sleep(min(remaining, 0.05))
            return await self._exchange(identity, line, self.timeout)

    async def _exchange(self, identity, line, timeout):
        response = json.loads(await self.transport(self.socket_path, line, timeout))
        if response.get("id") != identity:
            raise ServiceError("Unexpected response id")
        if "error" in response:
            raise ServiceError(**response["error"])
        return response["result"]

    async def ping(self, *, ensure_started=False):
        return await self.call("ping", ensure_started=ensure_started)


def resolve_upgrade_target(source: str) -> str:
    source = source.strip()
    if not source:
        raise ServiceError("Supply an upgrade path or version", code="INVALID_REQUEST")
    path = Path(source).expanduser()
    if source.startswith((".", "/", "~")) or path.exists():
        if not path.exists():
            raise ServiceError(f"Upgrade path does not exist: {source}", code="INVALID_REQUEST")
        return str(path.resolve())
    if re.fullmatch(r"\d+\.\d+\.\d+[a-zA-Z0-9.+-]*", source):
        return f"clutchwork=={source}"
    return source


async def upgrade_self(
    *,
    source: str,
    service_client: ServiceClient,
    exec_: ProcessExec,
    env: Mapping[str, str],
    socket_path: Path,
    cwd: Path | None = None,
    sleep=asyncio.sleep,
    clock=lambda: datetime.now(UTC),
    drain_timeout: float = 30.0,
) -> dict:
    target = resolve_upgrade_target(source)
    argv = ["uv", "tool", "install", "--force", "--reinstall", target]
    try:
        await service_client.call("shutdown", ensure_started=False)
    except ServiceUnavailable:
        was_running = False
    else:
        was_running = True
        start = clock()
        while True:
            try:
                await service_client.ping(ensure_started=False)
            except ServiceUnavailable:
                if not Path(socket_path).exists():
                    break
            if (clock() - start).total_seconds() >= drain_timeout:
                raise ServiceError("Timed out waiting for service to drain and stop", code="INTERNAL_ERROR")
            await sleep(0.05)
    rc, out, err = await exec_.run(argv, cwd=cwd or Path.cwd(), env=dict(env), timeout=None)
    if rc:
        raise ServiceError(f"Upgrade failed (exit {rc}): {(err or out).strip()}", code="INTERNAL_ERROR")
    service = await service_client.ping(ensure_started=True)
    return dict(status="upgraded", source=source, target=target, argv=argv, was_running=was_running, service=service)


def main(argv=None, *, run_service=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=default_db_path())
    parser.add_argument("--socket", type=Path, default=default_socket_path())
    parser.add_argument("--workspace", type=Path, default=default_workspace_dir())
    parser.add_argument("--http", metavar="HOST:PORT", help="Serve the read-only dashboard on loopback")
    parser.add_argument("--serve", action="store_true", help="Run the registered workspace queues")
    args = parser.parse_args(argv)
    options = {"serve_active": True} if args.serve else {}
    if args.http is not None:
        from clutch.httpviewer import parse_loopback_http

        try:
            parse_loopback_http(args.http)
        except ValueError as exc:
            parser.error(str(exc))
        options["http_addr"] = args.http
    if run_service:
        return run_service(args.db, args.socket, **options)
    asyncio.run(StateService(args.db, args.socket, workspace_dir=args.workspace, **options).run())


if __name__ == "__main__":
    main()
