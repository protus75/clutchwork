# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Unit tests for clutch.httpviewer: loopback address parsing, path-redacted remote snapshot projection, routes, method, host and origin checks, error codes, byte caps, snapshot coalescing, ticket-id confinement, service HTTP lifecycle and the `service serve --http` CLI.
# relates: [clutch/__main__.py, clutch/httpviewer.py, clutch/observe.py, clutch/service.py]
# owner: engine
# verified: 3a651bf0
# hash: 5856359dcb9be8f670a1885e496225841d10c6f4f780d04ff88c902c0bf08e39
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from clutch import __main__, service
from clutch import httpviewer as http
from clutch.observe import remote_workspace_snapshot

NOW = datetime(2026, 12, 1, tzinfo=UTC)
HELP = ({"local": {"link": {"path": "/private/doc"}}, "web": {"link": {"url": "https://example.org", "label": "Docs", "path": "/private/other"}}}, [])


def test_addresses():
    # Wrong: retain IPv6 brackets, require positive ports or accept arbitrary interfaces.
    assert [http.parse_loopback_http(x) for x in ("127.0.0.1:8787", "localhost:0", "[::1]:65535")] == [("127.0.0.1", 8787), ("localhost", 0), ("::1", 65535)]
    for address in ("0.0.0.0:8787", "192.168.1.5:8787", "example.com:8787", "http://127.0.0.1:8787", "localhost", "localhost:1/", "127.0.0.1:70000", "localhost:-1"):
        with pytest.raises(ValueError):
            http.parse_loopback_http(address)


@pytest.fixture
def db():
    db = Mock()
    project = dict(id="P", slug="demo", active=False, default_branch="next", root_path="/private/root", check_profile="/private/profile")
    db.list_projects.return_value = [project]
    db.get_project.return_value = project
    ticket = dict(ticket_id="T", project_id="P", stem="test", state="confirmed", source_kind="impromptu", priority="P1", current_rev=3)
    db.list_tickets.return_value = [ticket]
    db.get_ticket.side_effect = lambda ticket_id: ticket if ticket_id == "T" else None
    db.get_ticket_revision.return_value = dict(spec={"goal": "goal"}, fence=["src"], review_status="pending", base_sha="base")
    db.list_attempts.return_value = [dict(attempt_no=2, branch_sha="tip", worktree_path="/private/work")]
    db.list_stage_handoffs.return_value = [
        dict(stage="checks", created_at="today", attempt_no=2, payload=dict(passed=True, summary="tested /private/output", commands=["verify"], stateDir="/private/state"))
    ]
    db.list_impromptu_rows.return_value = [dict(ticket, row_id=7, content="urgent")]
    db.list_roadmap_rows.return_value = [dict(ticket, row_id=8, content="planned")]
    return db


def test_projection(db):
    ws = http.build_workspace_from_db(db)
    snap = remote_workspace_snapshot(ws, now=NOW, help_data=HELP)
    public = snap["workspace"]
    # Wrong: forward the local projection, omit web help or lose queue and attempt details.
    assert (
        snap["readOnly"],
        snap["root"],
        snap["configPath"],
        snap["help"],
        public["projects"],
        public["projectChoices"],
        public["queueOrder"],
        public["queues"],
        public["tickets"][0]["artifacts"],
    ) == (
        True,
        None,
        None,
        {"local": {}, "web": {"link": {"url": "https://example.org", "label": "Docs"}}},
        [dict(id="P", slug="demo", active=False, default_branch="next")],
        [dict(value="", label="All projects (1)"), dict(value="demo", label="demo", active=False)],
        ["impromptu", "roadmap"],
        ws["queues"],
        [dict(attempt=2, stage="checks", status="ok", branchSha="tip", evidenceCallId=None, createdAt="today", summary="tested [local path]")],
    )
    # Wrong: leave a path in rendered detail even after dropping raw payloads.
    assert "/private" not in json.dumps(snap)


def viewer(db, **kwargs):
    return http.HttpViewerServer(db, host="localhost", port=0, clock=lambda: NOW, help_data=HELP, **kwargs)


async def request(server, path, method="GET", host="localhost", extra="", version="HTTP/1.1"):
    reader = asyncio.StreamReader()
    reader.feed_data(f"{method} {path} {version}\r\nHost: {host}\r\n{extra}\r\n".encode())
    writer = Mock(drain=AsyncMock(), wait_closed=AsyncMock())
    await server.handle(reader, writer)
    head, body = writer.write.call_args.args[0].split(b"\r\n\r\n")
    status, *headers = head.decode().split("\r\n")
    return int(status.split()[1]), dict(line.split(": ", 1) for line in headers), body


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/index.html", "/manifest.webmanifest", "/api/health", "/api/snapshot", "/api/tickets/T/artifacts"])
async def test_routes(db, path):
    server = viewer(db, read_html=lambda: "<head></head>")
    status, headers, body = await request(server, path, host="machine.tailnet.ts.net:443", extra="Origin: https://Machine.tailnet.ts.net:443\r\n")
    # Wrong: allow only loopback hosts, cache snapshots, enable CORS or send a HEAD body.
    assert (status, headers["Cache-Control"], headers["X-Content-Type-Options"], "Access-Control-Allow-Origin" in headers, await request(server, path, "HEAD", "[::1]:89")) == (
        200,
        "no-store",
        "nosniff",
        False,
        (200, headers, b""),
    )
    if path in ("/", "/index.html"):
        # Wrong: allow arbitrary external resources or inject duplicate tags.
        assert ("default-src 'none'" in headers["Content-Security-Policy"], body) == (
            True,
            b'<head><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="manifest" href="/manifest.webmanifest"></head>',
        )
    if path.endswith("artifacts"):
        # Wrong: return raw stage handoffs.
        assert (json.loads(body)["artifacts"][0]["branchSha"], b"/private" in body) == ("tip", False)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_methods(db, method):
    status, headers, _ = await request(viewer(db), "/api/snapshot", method)
    # Wrong: route writes or advertise unsupported methods.
    assert (status, headers["Allow"]) == (405, "GET, HEAD")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "options", "expected"),
    [("/api/health", {"host": bad}, 403) for bad in ("", "evil.example.com", "a.ts.net:70000", "-a.ts.net", "a..ts.net", "host.ts.net.evil")]
    + [
        ("/api/health", {"extra": "Origin: https://evil.example.com\r\n"}, 403),
        ("/api/health", {"version": "HTTP/2"}, 400),
        ("/api/health", {"extra": "Host: localhost\r\n"}, 400),
        ("/api/snapshot?project=unknown", {}, 400),
        ("/api/snapshot?other=x", {}, 400),
        ("/api/tickets/missing/artifacts", {}, 404),
        ("/../config.yaml", {}, 404),
        ("/api/tickets/..%2Fsecret/artifacts", {}, 404),
        ("/", {}, 503),
    ],
)
async def test_errors(db, path, options, expected):
    status, headers, _ = await request(viewer(db, read_html=lambda: ""), path, **options)
    # Wrong: fall through to the dashboard or allow caching errors.
    assert (status, headers["Cache-Control"]) == (expected, "no-store")


@pytest.mark.asyncio
async def test_existing_tags(db):
    html = '<head><meta name="viewport"><link rel="manifest"></head>'
    # Wrong: inject both tags again when the bundle already declares them.
    assert (await request(viewer(db, read_html=lambda: html), "/"))[2] == html.encode()


@pytest.mark.asyncio
async def test_limits(db, tmp_path):
    # Wrong: serve a missing bundle or ignore either byte cap.
    assert [
        (await request(server, path))[0]
        for server, path in [(viewer(db, ui_html_path=tmp_path / "absent"), "/"), (viewer(db, max_header_bytes=10), "/api/health"), (viewer(db, max_response_bytes=5), "/api/health")]
    ] == [503, 400, 413]


@pytest.mark.asyncio
async def test_coalescing(db):
    server = viewer(db)
    paths = ["/api/snapshot?project=demo"] * 2 + ["/api/snapshot"]
    replies = await asyncio.gather(*(request(server, p) for p in paths))
    # Wrong: merge distinct projects, build once per client, or cache across refreshes.
    await request(server, paths[0])
    assert ([json.loads(body)["workspace"]["selectedProject"] for _, _, body in replies], db.list_projects.call_count) == (["demo", "demo", ""], 3)


def test_confinement(db):
    # Wrong: pass invalid names to storage even if no matching ticket exists.
    for tid in ("", "..", "a/b", "a\x00b", "a b"):
        http.build_ticket_artifacts_from_db(db, tid)
    db.get_ticket.assert_not_called()
    db.get_project.return_value = None
    # Wrong: render records whose project disappeared.
    assert http.build_ticket_artifacts_from_db(db, "T") is None


@pytest.mark.asyncio
async def test_lifecycle(tmp_path):
    socket = tmp_path / "sock"
    unix = Mock(wait_closed=AsyncMock())

    async def bind(handler, path):
        Path(path).touch()
        return unix

    listener = Mock(wait_closed=AsyncMock())
    listener.sockets = [Mock(getsockname=lambda: ("::1", 9898))]
    factory = AsyncMock(side_effect=OSError("in use"))
    state = service.StateService(tmp_path / "db", socket, clock=lambda: NOW, server_factory=bind, http_addr="[::1]:0", http_server_factory=factory)
    state.db = Mock(path=tmp_path / "db", clock=lambda: NOW)
    with pytest.raises(OSError, match="in use"):
        await state.start()
    # Wrong: abandon the lock, DB or Unix socket on partial startup.
    with service.ServiceLock(tmp_path / "service.lock"):
        assert (socket.exists(), unix.close.call_count, state.db.close.call_count) == (False, 1, 1)
    factory.side_effect = None
    factory.return_value = listener
    await state.start()
    info = state.dispatcher.dispatch({"method": "ping", "id": 1})["result"]
    await state.stop()
    # Wrong: publish port zero or leave HTTP running.
    assert (info["http_url"], listener.close.call_count, listener.wait_closed.await_count) == ("http://[::1]:9898", 1, 1)


def test_cli(tmp_path, capsys, monkeypatch):
    runner = AsyncMock()

    def run(*args):
        return __main__.main(["service", "serve", *args], env={"HOME": str(tmp_path)}, service_runner=runner)

    # Wrong: bind before validation or silently drop --http.
    assert (run("--http", "0.0.0.0:8787"), runner.call_count, "loopback" in capsys.readouterr().err.lower()) == (2, 0, True)
    result = run("--workspace", str(tmp_path), "--http", "localhost:8080")
    state = runner.call_args.args[0]
    # Wrong: ignore workspace override or discard HTTP address.
    assert (result, state.workspace_dir, state.http_viewer.port) == (0, tmp_path, 8080)
    runner.side_effect = [KeyboardInterrupt(), OSError("bind"), service.ServiceError("busy")]
    # Wrong: return 2 on interrupt or swallow service errors.
    assert [run(), run(), run()] == [0, 2, 2]
    with pytest.raises(SystemExit, match="2"):
        service.main(["--http", "example.org:8"])
    args = ["--http", "localhost:80"]
    # Wrong: drop the address in either module entry point.
    assert service.main(args, run_service=lambda *a, **kw: kw) == {"http_addr": "localhost:80"}
    start = AsyncMock()
    monkeypatch.setattr(service.StateService, "run", start)
    service.main(args)
    start.assert_awaited_once()
