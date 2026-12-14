"""Tracker HTTP endpoints and JSON validation; no server lifecycle logic."""

import copy
import json
import logging
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from backend.tracker.metadata import APIError, require_id

MAX_BODY = 4 * 1024 * 1024
LOG = logging.getLogger("tracker")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, format, *args):
        LOG.debug("%s %s", self.client_address[0], format % args)

    def reply(self, status, value):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def body(self):
        if self.headers.get("Transfer-Encoding"):
            raise APIError(400, "Transfer-Encoding is not supported")
        if self.headers.get_content_type() != "application/json":
            raise APIError(415, "Content-Type must be application/json")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise APIError(400, "invalid Content-Length") from exc
        if length > MAX_BODY:
            raise APIError(413, "JSON body exceeds 4 MiB")
        if length <= 0:
            raise APIError(400, "JSON body is required")
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError) as exc:
            raise APIError(400, "invalid JSON") from exc
        if not isinstance(data, dict):
            raise APIError(400, "JSON body must be an object")
        return data

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method):
        try:
            status, value = self.route(method)
            self.reply(status, value)
        except APIError as exc:
            self.reply(exc.status, {"error": str(exc)})
        except (TimeoutError, ConnectionError):
            LOG.warning("Client disconnected or timed out")

    def route(self, method):
        url = urlsplit(self.path)
        query = parse_qs(url.query, keep_blank_values=True)
        if any(len(values) != 1 for values in query.values()):
            raise APIError(400, "duplicate query parameters")
        reg = self.server.registry
        if url.path not in ("/health", "/files", "/announce", "/peers", "/leave"):
            raise APIError(404, "unknown endpoint")
        if method == "GET" and url.path == "/health":
            with reg.lock:
                reg.prune()
                return 200, {"status": "ok", "files": len(reg.files), "peers": len(reg.peers),
                             "heartbeat_interval": reg.settings.heartbeat_interval, "peer_timeout": reg.settings.peer_timeout}
        if method == "GET" and url.path == "/files":
            with reg.lock:
                if "file_id" in query:
                    return 200, copy.deepcopy(reg.get_file(query["file_id"][0]))
                return 200, {"files": copy.deepcopy(list(reg.files.values()))}
        if method == "POST" and url.path == "/files":
            data = self.body()
            created = reg.register(data)
            return (201 if created else 200), {"file_id": data["file_id"]}
        if method == "POST" and url.path == "/announce":
            return 200, reg.announce(self.body(), self.client_address[0])
        if method == "GET" and url.path == "/peers":
            chunk_id = None
            if "chunk_id" in query:
                try:
                    chunk_id = int(query["chunk_id"][0])
                except ValueError as exc:
                    raise APIError(400, "chunk_id must be an integer") from exc
            file_id = query.get("file_id", [None])[0]
            return 200, {"file_id": file_id, "peers": reg.find_peers(file_id, chunk_id)}
        if method == "POST" and url.path == "/leave":
            data = self.body()
            reg.leave(data.get("file_id"), data.get("peer_id"))
            return 200, {"status": "ok"}
        raise APIError(405, "method not allowed")
