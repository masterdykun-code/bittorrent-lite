"""Local HTTP API and static frontend hosting, standard library only."""

import argparse
import json
import logging
import mimetypes
import threading
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from backend.api.routes import downloads, files, peers
from backend.api.services.peer_controller import PeerController
from backend.tracker.metadata import APIError
from backend.tracker.registry import open_registry
from backend.tracker.server import TrackerServer
from backend.common.config import add_peer_arguments, peer_settings_from_args, configure_logging

ROOT = Path(__file__).resolve().parents[2]
MAX_BODY = 4 * 1024 * 1024
LOG = logging.getLogger("backend")


class BackendServer(ThreadingHTTPServer):
    def __init__(self, address, tracker_url="http://127.0.0.1:8000", static_dir=None):
        self.controller = PeerController(tracker_url)
        self.static_dir = Path(static_dir or ROOT / "frontend" / "dist").resolve()
        super().__init__(address, Handler)

    def server_close(self):
        super().server_close()
        self.controller.close()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        LOG.debug("%s %s", self.client_address[0], fmt % args)

    def reply(self, status, value):
        self.send_bytes(status, json.dumps(value, ensure_ascii=False).encode("utf-8"),
                        "application/json; charset=utf-8")

    def send_bytes(self, status, payload, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method):
        try:
            self.route(method)
        except (TimeoutError, ConnectionError):
            LOG.warning("Client disconnected or timed out")
        except APIError as exc:
            self.reply(exc.status, {"error": str(exc)})
        except (ValueError, KeyError) as exc:
            self.reply(400, {"error": str(exc)})
        except OSError:
            LOG.exception("Backend I/O failure")
            self.reply(500, {"error": "Lỗi I/O của backend."})

    def route(self, method):
        url = urlsplit(self.path)
        # Browser clients must be same-origin; do not accept cross-site local actions.
        origin = self.headers.get("Origin")
        if method == "POST" and origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self.reply(403, {"error": "Cross-origin actions are not allowed"})
        if url.path == "/api/upload" and method == "POST":
            return self.upload(url)
        if url.path == "/api/downloads/file" and method == "GET":
            return self.completed_file(url)
        if not url.path.startswith("/api/"):
            if method != "GET":
                return self.reply(405, {"error": "Method not allowed"})
            return self.static(url.path)
        body = None
        if method == "POST":
            if self.headers.get("Transfer-Encoding"):
                return self.reply(400, {"error": "Transfer-Encoding is not supported"})
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "Content-Type must be application/json"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > MAX_BODY:
                    return self.reply(413, {"error": "JSON body exceeds 4 MiB"})
                if length <= 0:
                    raise ValueError("missing body")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("body must be object")
            except (ValueError, UnicodeError):
                return self.reply(400, {"error": "Body must be a valid JSON object"})
        for module in (files, peers, downloads):
            result = module.handle(self.server.controller, method, url.path, url.query, body)
            if result is not None:
                return self.reply(*result)
        self.reply(404, {"error": "Unknown API endpoint"})

    def completed_file(self, url):
        from urllib.parse import parse_qs, quote
        file_id = parse_qs(url.query).get("file_id", [None])[0]
        node = self.server.controller.node
        if node is None:
            return self.reply(404, {"error": "Local peer is not enabled"})
        from backend.tracker.metadata import require_id
        require_id(file_id)
        with node.lock:
            job = node.jobs.get(file_id)
            if job is None or job.snapshot()["status"] != "completed":
                return self.reply(404, {"error": "Verified output is not available"})
            path, name = job.output, job.metadata["file_name"]
        with path.open("rb") as stream:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe=""))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            while block := stream.read(1024 * 1024):
                self.wfile.write(block)

    def upload(self, url):
        from urllib.parse import parse_qs
        if self.server.controller.node is None:
            return self.reply(503, {"error": "Local peer is not enabled"})
        if self.headers.get("Transfer-Encoding"):
            return self.reply(400, {"error": "Transfer-Encoding is not supported"})
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            return self.reply(400, {"error": "Invalid Content-Length"})
        if not 0 <= length <= 256 * 1024 * 1024:
            return self.reply(413, {"error": "Browser upload limit is 256 MiB; use local path for larger files"})
        name = parse_qs(url.query).get("name", [""])[0]
        if not name or len(name) > 200 or any(c in name for c in '/\\\x00') or name in (".", ".."):
            return self.reply(400, {"error": "Invalid filename"})
        node = self.server.controller.node
        # Temporary browser input is consumed locally, never forwarded to tracker.
        with tempfile.TemporaryDirectory(dir=node.storage.root) as directory:
            source = Path(directory) / name
            with source.open("xb") as target:
                remaining = length
                while remaining:
                    block = self.rfile.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise ValueError("Incomplete upload")
                    target.write(block)
                    remaining -= len(block)
            metadata = self.server.controller.seed(source)
        self.reply(201, metadata)

    def static(self, path):
        root = self.server.static_dir
        candidate = (root / unquote(path).lstrip("/")).resolve()
        if not candidate.is_relative_to(root):
            return self.reply(403, {"error": "Forbidden path"})
        if path == "/":
            candidate = root / "index.html"
        if not candidate.is_file():
            return self.reply(404, {"error": "Frontend chưa build hoặc đường dẫn không tồn tại. Chạy npm run build trong frontend/."})
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        # Some Windows MIME registries misidentify JavaScript modules.
        if candidate.suffix == ".js":
            content_type = "text/javascript"
        self.send_bytes(200, candidate.read_bytes(), content_type)


def run_demo(settings=None, log_level="INFO"):
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        raise SystemExit("Build frontend first: cd frontend; npm.cmd install; npm.cmd run build")
    configure_logging(log_level)
    registry, database = open_registry(ROOT / "data" / "tracker" / "tracker.sqlite3")
    try:
        with TrackerServer(("127.0.0.1", 8000), registry) as tracker:
            with BackendServer(("127.0.0.1", 8080)) as backend:
                backend.controller.start_node(ROOT / "data" / "peers" / "local", port=9001, settings=settings)
                thread = threading.Thread(target=tracker.serve_forever, name="demo-tracker")
                thread.start()
                print("Frontend + backend: http://127.0.0.1:8080", flush=True)
                print("Tracker: http://127.0.0.1:8000 | Ctrl+C to stop", flush=True)
                try:
                    backend.serve_forever()
                except KeyboardInterrupt:
                    pass
                finally:
                    backend.controller.close()
                    backend.controller.node = None
                    tracker.shutdown()
                    thread.join()
    finally:
        database.close()



def main():
    parser = argparse.ArgumentParser(description="BitTorrent-Lite local demo backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--tracker-url", default="http://127.0.0.1:8000")
    parser.add_argument("--peer-port", type=int, default=9001)
    parser.add_argument("--peer-id")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "peers" / "local")
    parser.add_argument("--demo", action="store_true", help="Run local tracker and frontend together on ports 8000/8080")
    add_peer_arguments(parser)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535 or not 0 <= args.peer_port <= 65535:
        parser.error("HTTP and TCP ports must be in 0..65535")
    try:
        settings = peer_settings_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))
    configure_logging(args.log_level)
    try:
        if args.demo:
            run_demo(settings, args.log_level)
            return
        with BackendServer((args.host, args.port), args.tracker_url) as server:
            server.controller.start_node(args.data_dir, args.peer_id, port=args.peer_port, settings=settings)
            LOG.info("action=listening http=http://%s:%d peer=%s tcp_port=%d", *server.server_address,
                     server.controller.node.peer_id, server.controller.node.server.port)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                LOG.info("Backend stopping")
    except OSError as exc:
        parser.exit(1, f"Cannot start backend/peer: {exc}. Check HTTP port {args.port}, TCP port {args.peer_port}, and data directory.\n")


if __name__ == "__main__":
    main()
