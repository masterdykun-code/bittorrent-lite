"""Defense scenarios: change settings, exhaust queue, recover sources and credit."""
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from backend.common.config import PeerSettings, TrackerSettings
from backend.common.protocol import send_header
from backend.peer.node import PeerNode
from backend.peer.client import fetch_chunk
from backend.peer.upload_worker import serve_connection
from backend.tracker.registry import Registry
from backend.tracker.server import TrackerServer
from backend.tracker.metadata import generate_metadata


def wait_until(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition did not become true before deadline")


class ModuleScenarios(unittest.TestCase):
    def setUp(self):
        self.resources = ExitStack()
        self.addCleanup(self.resources.close)
        self.root = Path(self.resources.enter_context(tempfile.TemporaryDirectory()))
        self.tracker = self.start_tracker()
        self.url = f"http://127.0.0.1:{self.tracker.server_port}"

    def start_tracker(self, settings=None, port=0):
        server = TrackerServer(("127.0.0.1", port), Registry(settings=settings))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        closed = False

        def close():
            nonlocal closed
            if not closed:
                closed = True
                server.shutdown()
                server.server_close()
                thread.join()

        self.resources.callback(close)
        server.close_fixture = close
        return server

    def node(self, name, settings=None):
        node = PeerNode(self.url, self.root / name, name, host="127.0.0.1", settings=settings)
        node.start()
        self.resources.callback(node.close)
        return node

    def source(self, name="source.bin", size=65536):
        path = self.root / name
        path.write_bytes(bytes((i % 251 for i in range(size))))
        return path

    def finish(self, job):
        job.thread.join(10)
        self.assertFalse(job.thread.is_alive())
        self.assertEqual(job.snapshot()["status"], "completed", job.snapshot())

    def test_configured_timeout_and_heartbeat_response(self):
        now = [0.0]
        registry = Registry(clock=lambda: now[0], settings=TrackerSettings(1, 3, 0.1))
        metadata = generate_metadata(self.source())
        registry.register(metadata)
        response = registry.announce({"file_id": metadata["file_id"], "peer_id": "p", "port": 9001, "chunks": [0]}, "127.0.0.1")
        self.assertEqual(response, {"heartbeat_interval": 1, "peer_timeout": 3})
        now[0] = 2.9
        self.assertEqual(registry.prune(), 0)
        now[0] = 3
        with self.assertLogs("tracker", level="INFO") as logs:
            self.assertEqual(registry.prune(), 1)
        self.assertIn("reason=heartbeat_timeout", " ".join(logs.output))

    def test_peer_adopts_short_tracker_interval_without_false_expiry(self):
        self.tracker.registry.settings = TrackerSettings(0.1, 0.5, 0.05)
        node = self.node("short-heartbeat")
        metadata = node.seed(self.source())
        self.assertEqual(node.heartbeat_interval, 0.1)
        # The old default 5s heartbeat would expire under this 0.5s TTL.
        for _ in range(4):
            time.sleep(0.2)
            self.assertEqual(len(self.tracker.registry.find_peers(metadata["file_id"])), 1)

    def test_full_queue_rejects_connection_without_growing_worker_pool(self):
        node = self.node("bounded", PeerSettings(upload_workers=1, upload_queue=1))
        metadata = node.seed(self.source(size=100))
        entered, release = threading.Event(), threading.Event()
        clients = []

        def hold_worker(*args):
            entered.set()
            release.wait(3)
            return serve_connection(*args)

        def connect():
            sock = socket.create_connection(("127.0.0.1", node.server.port), timeout=2)
            clients.append(sock)
            send_header(sock, {"type": "get_chunk", "file_id": metadata["file_id"], "chunk_id": 0, "peer_id": "reader"})

        try:
            with patch("backend.peer.server.serve_connection", side_effect=hold_worker):
                connect()
                self.assertTrue(entered.wait(2))
                connect()
                wait_until(lambda: node.server.snapshot()["queued"] == 1)
                connect()
                wait_until(lambda: node.server.snapshot()["rejected"] == 1)
                state = node.server.snapshot()
                self.assertEqual(state["active"], 1)
                self.assertEqual(state["workers"], 1)
                release.set()
                wait_until(lambda: node.server.snapshot()["active"] == 0 and node.server.snapshot()["queued"] == 0)
            data = fetch_chunk({"host": "127.0.0.1", "port": node.server.port}, metadata, 0, "after-pressure")
            self.assertEqual(data, self.source(size=100).read_bytes())
            self.assertEqual(node.server.snapshot()["peak_active"], 1)
        finally:
            release.set()
            for sock in clients:
                sock.close()

    def test_new_source_is_discovered_while_waiting(self):
        source = self.source()
        metadata = generate_metadata(source)
        self.tracker.registry.register(metadata)
        leecher = self.node("waiting", PeerSettings(download_workers=2, retry_timeout=4, strategy="sequential"))
        job = leecher.download(metadata["file_id"])
        wait_until(lambda: job.snapshot()["status"] == "downloading")
        time.sleep(0.15)
        self.assertEqual(job.snapshot()["completed_chunks"], 0)
        self.node("late-source").seed(source)
        self.finish(job)
        self.assertEqual(job.snapshot()["sources"], {"late-source": 1})
        self.assertEqual(job.snapshot()["workers"], 2)
        self.assertEqual(job.snapshot()["strategy"], "sequential")

    def test_real_bidirectional_transfer_restores_credit_and_rate(self):
        settings = PeerSettings(allowance=0, upload_rate=1024 * 1024, slow_rate=128 * 1024)
        a, b = self.node("a", settings), self.node("b", settings)
        x = a.seed(self.source("x.bin", 65536))
        y = b.seed(self.source("y.bin", 65537))
        with self.assertLogs("peer.throttle", level="INFO") as logs:
            self.finish(b.download(x["file_id"]))
            self.assertEqual(a.policy.rate("b"), settings.slow_rate)
            self.finish(a.download(y["file_id"]))
            self.assertEqual(a.policy.rate("b"), settings.upload_rate)
        text = " ".join(logs.output)
        self.assertIn("reason=credit_deficit", text)
        self.assertIn("reason=credit_recovered", text)
        self.assertEqual(a.policy.snapshot()["b"]["downloaded"], 65537)

    def test_tracker_restart_recovers_directory_via_peer_heartbeat(self):
        # Use a short heartbeat for bounded test duration, real restart on same port.
        self.tracker.registry.settings = TrackerSettings(0.1, 1, 0.05)
        node = self.node("recovering")
        metadata = node.seed(self.source())
        port = self.tracker.server_port
        self.tracker.close_fixture()
        replacement = self.start_tracker(TrackerSettings(0.1, 1, 0.05), port)
        self.resources.callback(node.close)  # Leave before the replacement server closes.
        wait_until(lambda: metadata["file_id"] in replacement.registry.files)
        wait_until(lambda: len(replacement.registry.find_peers(metadata["file_id"])) == 1)
        self.assertEqual(replacement.registry.get_file(metadata["file_id"]), metadata)

    def test_cli_rejects_invalid_settings_before_startup(self):
        commands = [
            ["backend.api.main", "--upload-workers", "0"],
            ["backend.peer.node", "--data-dir", str(self.root / "invalid"), "--retry-timeout", "nan"],
            ["backend.tracker.server", "--heartbeat-interval", "10", "--peer-timeout", "5"],
        ]
        for command in commands:
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, "-m", *command], capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("error:", result.stderr)


if __name__ == "__main__":
    unittest.main()
