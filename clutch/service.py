"""Local newline JSON RPC for the single DuckDB writer."""

import argparse
import asyncio
import fcntl
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from clutch.journal import render_ts
from clutch.seams import spawn_detached
from clutch.statedb import DuplicateProjectError, DuplicateRowError, RevisionConflictError, StateDB, UnknownProjectError, UnknownRowError, default_data_dir, default_db_path
from clutch.workspace import WorkspaceError, check_digest, default_workspace_dir, parse_impromptu, parse_roadmap, write_view

ERROR_CODES = frozenset({"DUPLICATE_ROW", "UNKNOWN_ROW", "WORKSPACE_ERROR", "INVALID_REQUEST", "UNKNOWN_METHOD", "DUPLICATE_PROJECT", "UNKNOWN_PROJECT", "REVISION_CONFLICT", "INTERNAL_ERROR"})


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
    def __init__(self, db, *, pid=None, db_path=None, socket_path=None, clock=lambda: datetime.now(UTC), recovery=None, on_shutdown=None, workspace_dir=None):
        self.workspace_dir = workspace_dir
        self.db = db
        self.info = dict(status="ok", pid=pid or os.getpid(), db_path=str(db_path or db.path), socket_path=str(socket_path) if socket_path else None, started_at=render_ts(clock()), recovery=recovery)
        self.on_shutdown = on_shutdown
        self.methods = {
            "project.register": db.register_project,
            "impromptu.add": db.add_impromptu_row,
            "roadmap.upsert": db.upsert_roadmap_row,
            "impromptu.list": db.list_impromptu_rows,
            "roadmap.list": db.list_roadmap_rows,
            "row.order": db.order_row,
            "workspace.import": db.import_queue_rows,
            "project.list": db.list_projects,
            "project.get": db.get_project,
            "ticket.upsert": db.upsert_ticket,
            "ticket.list": db.list_tickets,
            "handoff.record": db.record_handoff,
            "verdict.apply": db.apply_verdict,
            "events.list": db.list_events,
        }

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
            elif method in self.methods:
                if method in ("project.register", "ticket.upsert", "handoff.record", "verdict.apply"):
                    params = dict(params)
                    params.setdefault("request_id", str(identity))
                result = self.methods[method](**params)
            else:
                return {"id": identity, "error": {"code": "UNKNOWN_METHOD", "message": method}}
            return {"id": identity, "result": result}
        except Exception as exc:
            code = "INTERNAL_ERROR"
            for error, name in (
                (DuplicateProjectError, "DUPLICATE_PROJECT"),
                (DuplicateRowError, "DUPLICATE_ROW"),
                (UnknownRowError, "UNKNOWN_ROW"),
                (WorkspaceError, "WORKSPACE_ERROR"),
                (UnknownProjectError, "UNKNOWN_PROJECT"),
                (RevisionConflictError, "REVISION_CONFLICT"),
                ((TypeError, ValueError), "INVALID_REQUEST"),
            ):
                if isinstance(exc, error):
                    code = name
                    break
            return {"id": identity, "error": {"code": code, "message": str(exc)}}

    def _workspace(self, method, identity, *, workspace=None, **params):
        directory = Path(workspace) if workspace else self.workspace_dir
        if not directory and method.startswith("workspace."):
            raise WorkspaceError("Supply a workspace directory")
        if directory:
            directory = Path(directory).resolve()
            if any(directory.is_relative_to(p["root_path"]) for p in self.db.list_projects()):
                raise WorkspaceError("Choose a workspace outside registered projects")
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
        return json.dumps(self.dispatch(request)) + "\n"


class StateService:
    def __init__(self, db_path, socket_path, *, lock_path=None, clock=lambda: datetime.now(UTC), server_factory=asyncio.start_unix_server, chmod=os.chmod, workspace_dir=None):
        self.workspace_dir = workspace_dir
        self.socket_path = Path(socket_path)
        self.lock = ServiceLock(lock_path or default_lock_path(Path(db_path)), clock=clock, socket_path=socket_path, db_path=db_path)
        self.db = StateDB(db_path, clock=clock)
        self.server_factory = server_factory
        self.chmod = chmod
        self.server = None
        self.stopping = asyncio.Event()
        self.clients = set()

    async def start(self):
        self.lock.acquire()
        self.stopping.clear()
        try:
            self.db.open()
            recovery = self.db.reconcile_on_startup()
            self.dispatcher = ServiceDispatcher(self.db, workspace_dir=self.workspace_dir, socket_path=self.socket_path, clock=self.db.clock, recovery=recovery, on_shutdown=self.stopping.set)
            self.socket_path.parent.mkdir(parents=True, exist_ok=True)
            self.socket_path.unlink(missing_ok=True)
            self.server = await self.server_factory(self._handle_client, str(self.socket_path))
            self.chmod(self.socket_path, 0o600)
        except BaseException:
            await self.stop()
            raise

    async def _handle_client(self, reader, writer):
        self.clients.add(writer)
        try:
            while not self.stopping.is_set() and (line := await reader.readline()):
                writer.write(self.dispatcher.dispatch_line(line).encode())
                await writer.drain()
        finally:
            self.clients.discard(writer)
            writer.close()
            await writer.wait_closed()

    async def stop(self):
        self.stopping.set()
        try:
            if self.server:
                self.server.close()
                for writer in self.clients:
                    writer.close()
                await self.server.wait_closed()
                self.socket_path.unlink(missing_ok=True)
                self.server = None
        finally:
            try:
                self.db.close()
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


def main(argv=None, *, run_service=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=default_db_path())
    parser.add_argument("--socket", type=Path, default=default_socket_path())
    parser.add_argument("--workspace", type=Path, default=default_workspace_dir())
    args = parser.parse_args(argv)
    if run_service:
        return run_service(args.db, args.socket)
    asyncio.run(StateService(args.db, args.socket, workspace_dir=args.workspace).run())


if __name__ == "__main__":
    main()
