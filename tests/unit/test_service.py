# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for the state service: lock and socket paths, RPC dispatch and error codes, server lifecycle, socket transport, client auto-start and retry, and invalid replies.
# relates: [clutch/service.py, clutch/statedb.py]
# owner: engine
# verified: 078d4c5d
# hash: 131610b6bc6a971555fd5694ea57f67e00a09caad9a3867a0df57762e3c444e2
import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from clutch.service import (
    ServiceAlreadyRunning,
    ServiceClient,
    ServiceDispatcher,
    ServiceError,
    ServiceLock,
    ServiceStartupTimeout,
    ServiceUnavailable,
    StateService,
    default_lock_path,
    default_socket_path,
    main,
    unix_socket_transport,
)
from clutch.statedb import StateDB

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def test_lock(tmp_path):
    assert default_socket_path({"XDG_RUNTIME_DIR": str(tmp_path)}) == tmp_path / "clutch/service.sock"
    assert default_socket_path({}, tmp_path) == tmp_path / ".local/share/clutch/service.sock"
    path = default_lock_path(tmp_path / "db")
    assert path == tmp_path / "service.lock"
    with ServiceLock(path, clock=lambda: NOW, socket_path=tmp_path / "s"):
        with pytest.raises(ServiceAlreadyRunning) as error:
            ServiceLock(path).acquire()
        assert error.value.holder["started_at"] == NOW.isoformat()
    assert main(["--db", "d", "--socket", "s"], run_service=lambda db, socket: (db, socket)) == (Path("d"), Path("s"))


def test_dispatch(tmp_path):
    with StateDB(tmp_path / "db") as db:
        rpc = ServiceDispatcher(db, pid=71)

        def call(method, **params):
            return rpc.dispatch(dict(id=method, method=method, params=params))

        assert call("ping")["result"]["pid"] == 71
        assert json.loads(rpc.dispatch_line("{"))["error"]["code"] == "INVALID_REQUEST"
        assert call("other")["error"]["code"] == "UNKNOWN_METHOD"
        assert call("ticket.upsert")["error"]["code"] == "INVALID_REQUEST"
        project = call("project.register", slug="p", root_path=str(tmp_path))["result"]
        assert call("project.register", slug="p", root_path=str(tmp_path))["result"] == project
        assert call("project.list")["result"] == [project]
        assert call("project.get", slug="p")["result"] == project
        args = dict(stem="x", source_kind="row", kind="task", priority="P0", base_sha="sha", spec={}, fence=[], boundary={})
        assert call("ticket.upsert", project_id="missing", **args)["error"]["code"] == "UNKNOWN_PROJECT"
        pid = project["id"]
        ticket = call("ticket.upsert", project_id=pid, **args)["result"]
        tid = ticket["ticket_id"]
        assert call("ticket.list", project_id=pid)["result"] == [ticket]
        handoff = dict(ticket_id=tid, attempt_no=7, rev=1, worktree_path="w", branch_sha="sha", stage="check", status="running", rung="r", payload={})
        assert call("handoff.record", **handoff)["result"]["attempt_no"] == 7
        verdict = dict(project_id=pid, ticket_id=tid, action="confirm")
        assert call("verdict.apply", expected_rev=4, **verdict)["error"]["code"] == "REVISION_CONFLICT"
        assert call("verdict.apply", expected_rev=1, **verdict)["result"]["state"] == "confirmed"
        assert call("events.list", after_seq=3)["result"][0]["event_type"] == "verdict.apply"
        assert call("project.register", slug="p", root_path="q", request_id="new")["error"]["code"] == "DUPLICATE_PROJECT"
        db.close()
        assert call("project.list")["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.asyncio
async def test_server(tmp_path):
    socket = tmp_path / "s"
    socket.write_text("stale")
    server = Mock(wait_closed=AsyncMock())

    async def bind(handler, path):
        assert not Path(path).exists()
        Path(path).touch()
        return server

    chmod = Mock()
    service = StateService(tmp_path / "db", socket, server_factory=bind, chmod=chmod)
    await service.start()
    chmod.assert_called_once_with(socket, 0o600)
    with pytest.raises(ServiceAlreadyRunning):
        await StateService(tmp_path / "db", socket, server_factory=bind).start()
    reader = Mock(readline=AsyncMock(side_effect=[b'{"id":"a","method":"ping"}\n', b'{"id":"b","method":"shutdown"}\n']))
    writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
    await service._handle_client(reader, writer)
    assert [json.loads(arg.args[0])["id"] for arg in writer.write.call_args_list] == ["a", "b"]
    assert service.stopping.is_set()
    await service.stop()
    server.close.assert_called_once()
    assert not socket.exists()
    with ServiceLock(tmp_path / "service.lock"):
        pass


@pytest.mark.asyncio
async def test_transport():
    writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
    reader = Mock(readline=AsyncMock(return_value=b"reply\n"))
    opener = AsyncMock(return_value=(reader, writer))
    assert await unix_socket_transport("s", "request\n", 1, opener=opener) == "reply\n"
    writer.write.assert_called_once_with(b"request\n")
    opener.side_effect = ConnectionRefusedError
    with pytest.raises(ServiceUnavailable):
        await unix_socket_transport("s", "x", 1, opener=opener)
    opener.side_effect = None
    reader.readline = AsyncMock(side_effect=asyncio.Event().wait)
    with pytest.raises(ServiceUnavailable):
        await unix_socket_transport("s", "x", 0, opener=opener)


@pytest.mark.asyncio
async def test_client(tmp_path):
    spawn = Mock()
    transport = AsyncMock(side_effect=ServiceUnavailable)
    ticks = iter([NOW, NOW, NOW + timedelta(seconds=9)])
    sleep = AsyncMock()
    client = ServiceClient(tmp_path / "s", db_path=tmp_path / "db", transport=transport, spawn=spawn, sleep=sleep, clock=lambda: next(ticks))
    with pytest.raises(ServiceUnavailable):
        await client.ping()
    spawn.assert_not_called()
    with pytest.raises(ServiceStartupTimeout):
        await client.ping(ensure_started=True)
    sleep.assert_awaited_once()
    spawn.assert_called_once()
    assert spawn.call_args.args[0] == [sys.executable, "-m", "clutch.service", "--db", str(tmp_path / "db"), "--socket", str(tmp_path / "s")]
    client.clock = lambda: NOW
    transport.reset_mock()

    async def ready(path, line, timeout):
        if transport.await_count == 1:
            raise ServiceUnavailable()
        identity = json.loads(line)["id"]
        return json.dumps(dict(id=identity, result=42 if identity == "same" else {"status": "ok"}))

    transport.side_effect = ready
    assert await client.call("project.register", request_id="same") == 42
    first, poll, last = transport.await_args_list
    assert first.args[1] == last.args[1]
    assert json.loads(poll.args[1])["method"] == "ping"
    transport.side_effect = ['{"id":"same","error":{"code":"UNKNOWN_METHOD","message":"x"}}']
    with pytest.raises(ServiceError, match="x"):
        await client.call("x", request_id="same")


@pytest.mark.asyncio
async def test_failed_bind(tmp_path):
    service = StateService(tmp_path / "d", tmp_path / "s", server_factory=AsyncMock(side_effect=OSError("bind")))
    with pytest.raises(OSError, match="bind"):
        await service.run()
    with ServiceLock(tmp_path / "service.lock"):
        pass


@pytest.mark.asyncio
async def test_invalid_replies(tmp_path):
    client = ServiceClient(tmp_path / "s", transport=AsyncMock(return_value='{"id":"other","result":1}'))
    with pytest.raises(ServiceError, match="Unexpected response id"):
        await client.call("ping", request_id="wanted")
    opener = AsyncMock(return_value=(AsyncMock(readline=AsyncMock(return_value=b"")), Mock(drain=AsyncMock(), wait_closed=AsyncMock())))
    with pytest.raises(ServiceUnavailable, match="Connection closed"):
        await unix_socket_transport("s", "x", 1, opener=opener)
