"""Real HTTP checks across frontend backend gateway and tracker."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api.main import BackendServer
from backend.tracker.metadata import generate_metadata
from backend.tracker.server import TrackerServer


class BackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        (cls.root / "index.html").write_text("<!doctype html><title>demo</title>", encoding="utf-8")
        cls.source = cls.root / "sample.txt"
        cls.source.write_bytes(b"backend integration")
        cls.tracker = TrackerServer(("127.0.0.1", 0))
        cls.tracker_thread = threading.Thread(target=cls.tracker.serve_forever)
        cls.tracker_thread.start()
        cls.backend = BackendServer(("127.0.0.1", 0),
                                    f"http://127.0.0.1:{cls.tracker.server_port}", cls.root)
        cls.backend_thread = threading.Thread(target=cls.backend.serve_forever)
        cls.backend_thread.start()
        cls.base = f"http://127.0.0.1:{cls.backend.server_port}"

    @classmethod
    def tearDownClass(cls):
        for server, thread in ((cls.backend, cls.backend_thread), (cls.tracker, cls.tracker_thread)):
            server.shutdown()
            server.server_close()
            thread.join()
        cls.directory.cleanup()

    def call(self, path, body=None):
        request = Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.code, json.load(response)

    def test_metadata_and_simulated_peer_round_trip(self):
        metadata = generate_metadata(self.source)
        self.assertEqual(self.call("/api/files", metadata)[0], 201)
        self.assertIn(metadata, self.call("/api/files")[1]["files"])
        announce = {"file_id": metadata["file_id"], "peer_id": "web-demo", "port": 9001, "chunks": [0]}
        self.assertEqual(self.call("/api/announce", announce)[0], 200)
        path = "/api/peers?file_id=" + metadata["file_id"] + "&chunk_id=0"
        self.assertEqual(self.call(path)[1]["peers"][0]["peer_id"], "web-demo")
        self.assertEqual(self.call("/api/leave", announce)[0], 200)
        self.assertEqual(self.call(path)[1]["peers"], [])
        self.assertEqual(self.call("/api/health")[1]["status"], "ok")

    def test_static_frontend_and_traversal(self):
        with urlopen(self.base + "/", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b"<title>demo</title>", response.read())
        self.assertEqual(self.call("/%2e%2e/requirements.txt")[0], 403)
        self.assertEqual(self.call("/missing.js")[0], 404)

    def test_downloads_are_explicitly_unavailable(self):
        status, body = self.call("/api/downloads")
        self.assertEqual(status, 200)
        self.assertFalse(body["available"])
        self.assertEqual(body["downloads"], [])
        self.assertEqual(self.call("/api/downloads", {})[0], 501)

    def test_invalid_metadata_is_not_accepted(self):
        self.assertEqual(self.call("/api/files", {"wrong": "schema"})[0], 400)
        self.assertEqual(self.call("/api/not-found")[0], 404)

    def test_tracker_offline_returns_gateway_error(self):
        # Bind but do not listen so the target port is known to refuse connections.
        import socket
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            from backend.api.services.peer_controller import PeerController
            controller = PeerController(f"http://127.0.0.1:{unused.getsockname()[1]}")
            self.assertEqual(controller.tracker("/health")[0], 502)


if __name__ == "__main__":
    unittest.main()
