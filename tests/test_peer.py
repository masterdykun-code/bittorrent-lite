"""Integration tests using real HTTP tracker and TCP peer sockets."""
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.common.config import CHUNK_SIZE
from backend.common.protocol import send_header, read_header
from backend.peer.node import PeerNode
from backend.peer.storage import ChunkStorage
from backend.peer.throttling import TitForTat
from backend.peer.client import fetch_chunk
from backend.peer.assembler import assemble
from backend.tracker.server import TrackerServer
from backend.tracker.metadata import generate_metadata


class PeerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.tracker = TrackerServer(("127.0.0.1", 0))
        self.tracker_thread = threading.Thread(target=self.tracker.serve_forever)
        self.tracker_thread.start()
        self.url = f"http://127.0.0.1:{self.tracker.server_port}"
        self.nodes = []

    def tearDown(self):
        for node in reversed(self.nodes):
            node.close()
        self.tracker.shutdown()
        self.tracker.server_close()
        self.tracker_thread.join()
        self.temporary.cleanup()

    def node(self, name):
        node = PeerNode(self.url, self.root / name, peer_id=name, host="127.0.0.1")
        node.start()
        self.nodes.append(node)
        return node

    def source(self, size=CHUNK_SIZE * 6 + 23):
        path = self.root / "source.bin"
        path.write_bytes(os.urandom(size))
        return path

    def wait(self, job, timeout=15):
        job.thread.join(timeout)
        self.assertFalse(job.thread.is_alive(), job.snapshot())
        self.assertEqual(job.snapshot()["status"], "completed", job.snapshot())

    def test_multisource_parallel_download_and_final_hash(self):
        a, b, c = self.node("seed-a"), self.node("seed-b"), self.node("leecher")
        source = self.source()
        metadata = a.seed(source)
        b.seed(source)
        job = c.download(metadata["file_id"])
        self.wait(job)
        self.assertEqual(job.output.read_bytes(), source.read_bytes())
        self.assertEqual(set(job.snapshot()["sources"]), {"seed-a", "seed-b"})
        peers = self.tracker.registry.find_peers(metadata["file_id"])
        self.assertEqual(len(next(p for p in peers if p["peer_id"] == "leecher")["chunks"]), 7)

    def test_four_download_workers_overlap_real_tcp_fetches(self):
        a, b = self.node("seed"), self.node("leecher")
        metadata = a.seed(self.source(CHUNK_SIZE * 4))
        barrier = threading.Barrier(4, timeout=5)
        seen_threads = set()
        lock = threading.Lock()

        def synchronized_fetch(*args):
            with lock:
                seen_threads.add(threading.get_ident())
            barrier.wait()
            return fetch_chunk(*args)

        with patch("backend.peer.downloader.fetch_chunk", side_effect=synchronized_fetch):
            job = b.download(metadata["file_id"])
            self.wait(job)
        self.assertEqual(len(seen_threads), 4)

    def test_tcp_upload_enforces_rate_limit(self):
        a = self.node("seed")
        a.policy.base_rate = a.policy.slow_rate = 64 * 1024
        metadata = a.seed(self.source(64 * 1024))
        peer = {"host": "127.0.0.1", "port": a.server.port}
        started = time.monotonic()
        data = fetch_chunk(peer, metadata, 0, "reader")
        self.assertEqual(len(data), 64 * 1024)
        self.assertGreaterEqual(time.monotonic() - started, 0.9)

    def test_dead_source_and_bad_hash_failover(self):
        a, c = self.node("good-source"), self.node("leecher")
        source = self.source(CHUNK_SIZE * 2 + 7)
        metadata = a.seed(source)
        # Valid-looking but unresponsive source stays advertised until its TTL expires.
        with socket.socket() as dead:
            dead.bind(("127.0.0.1", 0))
            self.tracker.registry.announce({"file_id": metadata["file_id"], "peer_id": "000-dead",
                                            "port": dead.getsockname()[1], "chunks": [0, 1, 2]}, "127.0.0.1")
            job = c.download(metadata["file_id"])
            self.wait(job)
        self.assertGreater(job.snapshot()["retries"], 0)
        self.assertEqual(job.output.read_bytes(), source.read_bytes())

    def test_corrupt_payload_rejected_then_valid_source_used(self):
        a, c = self.node("z-good"), self.node("leecher")
        source = self.source(100)
        metadata = a.seed(source)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        errors = []

        def corrupt():
            try:
                connection, _ = listener.accept()
                with connection, connection.makefile("rb") as stream:
                    read_header(stream)
                    send_header(connection, {"status": "ok", "file_id": metadata["file_id"], "chunk_id": 0, "length": 100})
                    connection.sendall(b"x" * 100)
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=corrupt)
        thread.start()
        try:
            self.tracker.registry.announce({"file_id": metadata["file_id"], "peer_id": "a-corrupt",
                                            "port": listener.getsockname()[1], "chunks": [0]}, "127.0.0.1")
            job = c.download(metadata["file_id"])
            self.wait(job)
            self.assertEqual(job.snapshot()["retries"], 1)
            self.assertEqual(job.snapshot()["sources"], {"z-good": 1})
        finally:
            thread.join(6)
            listener.close()
        self.assertEqual(errors, [])

    def test_leecher_can_upload_before_complete(self):
        a, b = self.node("seed"), self.node("partial")
        metadata = a.seed(self.source())
        b.storage.add_metadata(metadata)
        block = a.storage.read(metadata["file_id"], 0)
        b.storage.put(metadata["file_id"], 0, block)
        b.announce(metadata["file_id"])
        peer = next(p for p in self.tracker.registry.find_peers(metadata["file_id"]) if p["peer_id"] == "partial")
        self.assertEqual(peer["chunks"], [0])
        self.assertEqual(fetch_chunk(peer, metadata, 0, "third-peer"), block)

    def test_disconnect_mid_payload_switches_to_another_source(self):
        a, b, c = self.node("a-slow"), self.node("b-good"), self.node("leecher")
        a.policy.base_rate = a.policy.slow_rate = CHUNK_SIZE
        source = self.source(CHUNK_SIZE * 8 + 9)
        metadata = a.seed(source)
        b.seed(source)
        job = c.download(metadata["file_id"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if a.policy.snapshot().get("leecher", {}).get("uploaded", 0) > 0:
                break
            time.sleep(0.01)
        self.assertGreater(a.policy.snapshot().get("leecher", {}).get("uploaded", 0), 0)
        # Close active upload sockets via stop signal while the payload is incomplete.
        a.server.close()
        self.wait(job, timeout=30)
        self.assertGreater(job.snapshot()["retries"], 0)
        self.assertEqual(job.output.read_bytes(), source.read_bytes())

    def test_cancel_resume_preserves_verified_chunks(self):
        a, b = self.node("seed"), self.node("leecher")
        metadata = a.seed(self.source())
        b.storage.add_metadata(metadata)
        b.storage.put(metadata["file_id"], 0, a.storage.read(metadata["file_id"], 0))
        # No sources: cancellation should stop the retry wait promptly.
        with patch.object(b, "tracker_request", side_effect=OSError("offline")):
            from backend.peer.downloader import DownloadJob
            job = DownloadJob(b, metadata)
            job.start()
            time.sleep(0.1)
            job.cancel()
            job.thread.join(3)
            self.assertEqual(job.snapshot()["status"], "cancelled")
        resumed = b.download(metadata["file_id"])
        self.wait(resumed)
        self.assertEqual(sum(resumed.snapshot()["sources"].values()), 6)

    def test_download_recovers_from_previously_cached_filename_conflict(self):
        source = self.source(CHUNK_SIZE + 1)
        metadata = self.node("seed").seed(source)
        file_id = metadata["file_id"]
        # Simulate a peer that saved a renamed file before its registration was rejected.
        cached = ChunkStorage(self.root / "leecher")
        cached.add_metadata(dict(metadata, file_name="renamed.bin"))
        cached.put(file_id, 0, source.read_bytes()[:CHUNK_SIZE])

        leecher = self.node("leecher")
        job = leecher.download(file_id)
        self.wait(job)
        self.assertEqual(job.output.read_bytes(), source.read_bytes())
        self.assertEqual(job.snapshot()["sources"], {"seed": 1})
        restored = ChunkStorage(self.root / "leecher")
        self.assertEqual(restored.metadata(file_id), metadata)
        self.assertEqual(restored.chunks(file_id), [0, 1])
        with self.assertRaisesRegex(ValueError, "conflicting local metadata"):
            restored.add_metadata(dict(metadata, chunk_hashes=["0" * 64, metadata["chunk_hashes"][1]]),
                                  from_tracker=True)

    def test_storage_restart_filters_corruption_and_assembler_checks_full_hash(self):
        metadata = generate_metadata(self.source(CHUNK_SIZE + 1))
        storage = ChunkStorage(self.root / "storage")
        storage.add_metadata(metadata)
        data = (self.root / "source.bin").read_bytes()
        storage.put(metadata["file_id"], 0, data[:CHUNK_SIZE])
        with self.assertRaises(ValueError):
            storage.put(metadata["file_id"], 1, b"wrong")
        restarted = ChunkStorage(self.root / "storage")
        self.assertEqual(restarted.chunks(metadata["file_id"]), [0])
        (restarted.directory(metadata["file_id"]) / "0.chunk").write_bytes(b"corrupt")
        self.assertEqual(ChunkStorage(self.root / "storage").chunks(metadata["file_id"]), [])
        # Per-chunk hashes alone are insufficient if the registered whole-file hash lies.
        wrong = dict(metadata, file_id="0" * 64)
        storage.add_metadata(wrong)
        storage.put(wrong["file_id"], 0, data[:CHUNK_SIZE])
        storage.put(wrong["file_id"], 1, data[CHUNK_SIZE:])
        with self.assertRaisesRegex(ValueError, "assembled file"):
            assemble(storage, wrong)

    def test_chunks_deleted_on_disk_stop_being_announced(self):
        a, b = self.node("seed-a"), self.node("seed-b")
        source = self.source()
        metadata = a.seed(source)
        b.seed(source)
        fid = metadata["file_id"]
        directory = b.storage.directory(fid)
        # One chunk removed: a failed read stops advertising it instead of raising FileNotFoundError forever.
        (directory / "0.chunk").unlink()
        with self.assertRaises(ValueError):
            b.storage.read(fid, 0)
        self.assertNotIn(0, b.storage.chunks(fid))
        (directory / "1.chunk").unlink()
        self.assertEqual(b.storage.prune_missing(), [])
        self.assertNotIn(1, b.storage.chunks(fid))
        # Whole file folder removed: the next heartbeat forgets it and leaves the tracker.
        for path in directory.iterdir():
            path.unlink()
        directory.rmdir()
        b.heartbeat_wakeup.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            peers = {p["peer_id"] for p in a.tracker_request("/peers?file_id=" + fid)["peers"]}
            if peers == {"seed-a"} and fid not in {m["file_id"] for m in b.storage.all_metadata()}:
                break
            time.sleep(0.05)
        self.assertEqual(peers, {"seed-a"})
        self.assertEqual(b.storage.all_metadata(), [])

    def test_empty_file_and_malformed_request_do_not_kill_workers(self):
        a, b = self.node("seed"), self.node("leecher")
        metadata = a.seed(self.source(0))
        for _ in range(6):
            with socket.create_connection(("127.0.0.1", a.server.port), timeout=2) as sock:
                send_header(sock, {"type": "get_chunk", "file_id": "../escape", "peer_id": "x", "chunk_id": 0})
                with sock.makefile("rb") as stream:
                    self.assertEqual(read_header(stream)["status"], "error")
        job = b.download(metadata["file_id"])
        self.wait(job)
        self.assertEqual(job.output.read_bytes(), b"")
        self.assertTrue(all(t.is_alive() for t in a.server.workers))


class ThrottlingTests(unittest.TestCase):
    def test_credit_changes_real_upload_rate_and_reservations_are_serialized(self):
        policy = TitForTat(base_rate=1000, slow_rate=100, allowance=100)
        self.assertEqual(policy.rate("peer"), 1000)
        policy.sent("peer", 101)
        self.assertEqual(policy.rate("peer"), 100)
        first = policy.reserve("peer", 100)
        second = policy.reserve("peer", 100)
        self.assertGreaterEqual(first, 0.9)
        self.assertGreater(second, first + 0.9)
        policy.credit("peer", 200)
        self.assertEqual(policy.rate("peer"), 1000)


if __name__ == "__main__":
    unittest.main()
