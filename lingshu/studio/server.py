"""Small offline review host. Bound to IPv4 loopback, trusted single-user machine only."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from secrets import compare_digest, token_hex
from time import monotonic
from webbrowser import open as open_browser

from ..kernel.ledger import canonical, loads
from ..kernel.model import Rejected

ASSETS = {
    "app.js": "text/javascript",
    "atlas.css": "text/css",
    "atlas.js": "text/javascript",
    "catalog.css": "text/css",
    "catalog.js": "text/javascript",
    "contact-list.css": "text/css",
    "contact-list.js": "text/javascript",
    "contact-map.css": "text/css",
    "contact-map.js": "text/javascript",
    "evolution.css": "text/css",
    "evolution.js": "text/javascript",
    "filing.js": "text/javascript",
    "forms.js": "text/javascript",
    "icons.js": "text/javascript",
    "index.html": "text/html",
    "life-editor.js": "text/javascript",
    "life-tree.css": "text/css",
    "life-tree.js": "text/javascript",
    "life.css": "text/css",
    "life.js": "text/javascript",
    "locale.js": "text/javascript",
    "map.js": "text/javascript",
    "network-editor.js": "text/javascript",
    "network.css": "text/css",
    "network.js": "text/javascript",
    "checklist.css": "text/css",
    "checklist.js": "text/javascript",
    "planner.js": "text/javascript",
    "episodes.js": "text/javascript",
    "episodes.css": "text/css",
    "event-tree.js": "text/javascript",
    "event-tree.css": "text/css",
    "heat.js": "text/javascript",
    "heat.css": "text/css",
    "working.js": "text/javascript",
    "work-editor.js": "text/javascript",
    "working.css": "text/css",
    "plan-editor.js": "text/javascript",
    "planner.css": "text/css",
    "notebook.css": "text/css",
    "notebook.js": "text/javascript",
    "notebook-editor.js": "text/javascript",
    "practices.js": "text/javascript",
    "reading.js": "text/javascript",
    "recall.js": "text/javascript",
    "rhythm.css": "text/css",
    "rhythm.js": "text/javascript",
    "theme.css": "text/css",
}


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # No request-body or URL logging.
        pass

    def handle(self):
        # A tab can disappear mid-response. Do not log the request or attempt a
        # second HTTP response. A retry uses the original write token.
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            return

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def send_bytes(self, status, mime, payload):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
            "img-src 'self' data:; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def respond(self, status, payload):
        self.send_bytes(status, "application/json", canonical(payload).encode("utf8"))

    def allowed_host(self):
        return self.headers.get_all("Host", []) == [self.server.authority]

    def do_GET(self):
        if not self.allowed_host():
            return self.respond(403, {"error": "host"})
        name = "index.html" if self.path == "/" else self.path[1:]
        if name not in ASSETS:
            return self.respond(404, {"error": "unknown"})
        data = files("lingshu.studio").joinpath(name).read_bytes()
        if name == "index.html":
            data = data.replace(b"__SESSION_KEY__", self.server.secret.encode("ascii"))
        self.send_bytes(200, ASSETS[name], data)

    def reject_post(self, status, reason):
        # Closing with unread bytes can reset a local Windows connection before
        # the caller receives the reason. Respond first, then discard a bounded
        # remainder without decoding it or handing it to the owner session.
        self.close_connection = True
        self.respond(status, {"error": reason})
        try:
            remaining = min(int(self.headers.get("Content-Length", "0")), 1048576)
        except ValueError:
            return
        deadline = monotonic() + 0.25
        while remaining > 0:
            left = deadline - monotonic()
            if left <= 0:
                break
            self.connection.settimeout(left)
            chunk = self.rfile.read1(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)

    def do_POST(self):
        key = self.headers.get("X-Lingshu", "")
        if (
            not self.allowed_host()
            or self.path != "/api"
            or self.headers.get_all("Origin", []) != [self.server.origin]
            or self.headers.get_content_type() != "application/json"
            or not key.isascii()
            or not compare_digest(key, self.server.secret)
        ):
            return self.reject_post(403, "session")
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 1 <= size <= 262144:
                return self.reject_post(413, "size")
            command = loads(self.rfile.read(size).decode("utf-8"))
            result = self.server.session.request(command)
        except Rejected as exc:
            code = str(exc)
            status = (
                409
                if code in ("stale_settings", "stale_snapshot", "token_conflict")
                else 400
            )
            return self.respond(status, {"error": code})
        except (
            TypeError,
            ValueError,
            KeyError,
            IndexError,
            OverflowError,
            RecursionError,
        ):
            return self.respond(400, {"error": "invalid"})
        except (OSError, RuntimeError):
            return self.respond(503, {"error": "unavailable"})
        return self.respond(200, result)


class Studio(ThreadingHTTPServer):
    daemon_threads = True
    # A new browser can request several local modules at once, even on loopback.
    request_queue_size = 32

    def __init__(self, session, port=0):
        super().__init__(("127.0.0.1", port), StudioHandler)
        self.session = session
        self.secret = token_hex(32)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.authority}"


def serve(session, port=0, launch=False):
    with Studio(session, port) as server:
        print(server.origin + "/", flush=True)
        if launch:
            open_browser(server.origin + "/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
