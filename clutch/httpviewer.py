"""Single-request HTTP/1.1 transport for the read-only workspace dashboard."""

import asyncio
import json
import re
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qsl, unquote

from clutch.observe import remote_workspace_snapshot, workspace_snapshot

DEFAULT_DASHBOARD_HTML = Path(__file__).parent / "ui/dashboard.html"
LOOPBACK = ("127.0.0.1", "localhost", "[::1]")
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
MANIFEST = {"name": "ClutchWork", "short_name": "Clutch", "start_url": "/", "display": "standalone"}
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


def _port(value):
    return bool(re.fullmatch("[0-9]{1,5}", value)) and int(value) <= 65535


def parse_loopback_http(addr: str) -> tuple[str, int]:
    host, _, port = addr.rpartition(":")
    if host not in LOOPBACK or not _port(port):
        raise ValueError("Use loopback --http 127.0.0.1:PORT, localhost:PORT or [::1]:PORT with port 0..65535")
    return host.strip("[]"), int(port)


def is_allowed_host(host: str | None) -> bool:
    match = re.fullmatch(r"(\[::1\]|[a-z0-9.-]+)(?::([0-9]+))?", (host or "").lower())
    if not match or (match[2] and not _port(match[2])):
        return False
    name = match[1]
    return name in LOOPBACK or (len(name) <= 253 and bool(re.fullmatch(rf"(?:{LABEL}\.)+ts\.net", name)))


def is_same_origin(origin: str | None, host: str | None) -> bool:
    return origin is None or (is_allowed_host(host) and origin.lower() in ("http://" + host.lower(), "https://" + host.lower()))


def _workspace(db, projects, tickets, impromptu=(), roadmap=(), project=None):
    revisions, attempts, handoffs = {}, {}, {}
    for ticket in tickets:
        tid = ticket["ticket_id"]
        revisions[tid] = db.get_ticket_revision(ticket_id=tid, rev=ticket["current_rev"])
        attempts[tid] = db.list_attempts(ticket_id=tid)
        handoffs[tid] = db.list_stage_handoffs(ticket_id=tid)
    return workspace_snapshot(projects, impromptu, roadmap, tickets, revisions=revisions, attempts=attempts, handoffs=handoffs, project=project)


def build_workspace_from_db(db, *, project=None) -> dict:
    projects = db.list_projects()
    selected = {p["id"] for p in projects if project is None or p["slug"] == project}
    if project is not None and not selected:
        raise ValueError("Unknown project")
    return _workspace(db, projects, [t for t in db.list_tickets() if t["project_id"] in selected], db.list_impromptu_rows(), db.list_roadmap_rows(), project)


def build_ticket_artifacts_from_db(db, ticket_id: str) -> dict | None:
    if not re.fullmatch(r"[\w.:-]+", ticket_id) or ".." in ticket_id:
        return None
    ticket = db.get_ticket(ticket_id=ticket_id)
    if not ticket or not (project := db.get_project(project_id=ticket["project_id"])):
        return None
    workspace = _workspace(db, [project], [ticket])
    return remote_workspace_snapshot(workspace, help_data=({}, []))["workspace"]["tickets"][0]


class HttpViewerServer:
    def __init__(
        self,
        db,
        *,
        host,
        port,
        clock=lambda: datetime.now(UTC),
        server_factory=asyncio.start_server,
        ui_html_path=None,
        read_html=None,
        help_data=None,
        max_header_bytes=16384,
        max_response_bytes=4 * 1024 * 1024,
    ):
        self.db = db
        self.host, self.port = parse_loopback_http(f"{'[::1]' if host == '::1' else host}:{port}")
        self.clock = clock
        self.server_factory = server_factory
        self.read_html = read_html or Path(ui_html_path or DEFAULT_DASHBOARD_HTML).read_text
        self.help_data = help_data
        self.max_header_bytes = max_header_bytes
        self.max_response_bytes = max_response_bytes
        self.pending = {}
        self.server = self.url = None

    async def start(self):
        host = "127.0.0.1" if self.host == "localhost" else self.host
        self.server = await self.server_factory(self.handle, host, self.port, limit=self.max_header_bytes)
        self.url = f"http://{'[::1]' if host == '::1' else host}:{self.server.sockets[0].getsockname()[1]}"

    async def stop(self):
        if self.server:
            self.server.close()
            self.server.close_clients()
            await self.server.wait_closed()
            self.server = self.url = None

    async def _snapshot(self, project):
        try:
            workspace = build_workspace_from_db(self.db, project=project)
            return remote_workspace_snapshot(workspace, now=self.clock(), help_data=self.help_data)
        finally:
            del self.pending[project]

    async def _route(self, method, target, headers):
        host = headers.get("host")
        if not is_allowed_host(host) or (target.startswith("/api/") and not is_same_origin(headers.get("origin"), host)):
            return 403, None
        if method not in ("GET", "HEAD"):
            return 405, None
        if target in ("/", "/index.html"):
            try:
                html = self.read_html()
            except OSError, UnicodeError:
                return 503, None
            if not html.strip():
                return 503, None
            tags = ""
            if 'name="viewport"' not in html:
                tags += '<meta name="viewport" content="width=device-width, initial-scale=1">'
            if 'rel="manifest"' not in html:
                tags += '<link rel="manifest" href="/manifest.webmanifest">'
            return 200, html.replace("<head>", "<head>" + tags, 1)
        if target == "/manifest.webmanifest":
            return 200, MANIFEST
        if target == "/api/health":
            return 200, {"status": "ok"}
        path, _, query = target.partition("?")
        if path == "/api/snapshot":
            params = parse_qsl(query, keep_blank_values=True)
            if query and (len(params) != 1 or params[0][0] != "project"):
                return 400, None
            project = params[0][1] if params else None
            if project not in self.pending:
                self.pending[project] = asyncio.create_task(self._snapshot(project))
            return 200, await self.pending[project]
        if match := re.fullmatch(r"/api/tickets/([^/]+)/artifacts", target):
            if ticket := build_ticket_artifacts_from_db(self.db, unquote(match[1])):
                return 200, ticket
        return 404, None

    async def handle(self, reader, writer):
        method = ""
        try:
            try:
                raw = await reader.readuntil(b"\r\n\r\n")
                if len(raw) > self.max_header_bytes:
                    raise ValueError
                request, *lines = raw[:-4].decode("ascii").split("\r\n")
                method, target, version = request.split(" ")
                if version != "HTTP/1.1":
                    raise ValueError
                headers = {}
                for line in lines:
                    name, value = line.split(":", 1)
                    name = name.lower()
                    if not re.fullmatch("[a-z0-9-]+", name) or name in headers:
                        raise ValueError
                    headers[name] = value.strip(" \t")
                status, data = await self._route(method, target, headers)
            except ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError:
                status, data = 400, None
            body = data.encode() if isinstance(data, str) else json.dumps(data).encode()
            if len(body) > self.max_response_bytes:
                status, body = 413, b""
            mime = "application/json"
            extra = []
            if status == 405:
                extra.append("Allow: GET, HEAD")
            if status == 200 and isinstance(data, str):
                mime = "text/html; charset=utf-8"
                extra.append("Content-Security-Policy: " + CSP)
            elif data is MANIFEST:
                mime = "application/manifest+json"
            lines = [
                f"HTTP/1.1 {status} {HTTPStatus(status).phrase}",
                "Connection: close",
                "X-Content-Type-Options: nosniff",
                "Cache-Control: no-store",
                f"Content-Type: {mime}",
                f"Content-Length: {len(body)}",
                *extra,
                "",
                "",
            ]
            writer.write("\r\n".join(lines).encode() + (b"" if method == "HEAD" else body))
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()
