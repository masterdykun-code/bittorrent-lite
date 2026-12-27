import hashlib
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from backend.tracker.metadata import CHUNK_SIZE, generate_metadata
from backend.tracker.server import Registry, TrackerServer
from backend.tracker.registry import open_registry
from backend.tracker.metadata import APIError


class MetadataTests(unittest.TestCase):
    def test_boundary_and_partial_chunks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.bin"
            for size in (0, 1, CHUNK_SIZE, CHUNK_SIZE + 17):
                with self.subTest(size=size):
                    data = b"a" * size
                    path.write_bytes(data)
                    metadata = generate_metadata(path)
                    self.assertEqual(metadata["file_size"], size)
                    self.assertEqual(metadata["file_id"], hashlib.sha256(data).hexdigest())
                    self.assertEqual(metadata["chunk_hashes"], [
                        hashlib.sha256(data[i:i + CHUNK_SIZE]).hexdigest()
                        for i in range(0, size, CHUNK_SIZE)])


class PersistenceTests(unittest.TestCase):
    def test_legacy_single_chunk_mismatch_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sample.bin"
            source.write_bytes(b"a")
            valid = generate_metadata(source)
            invalid = dict(valid, chunk_hashes=[hashlib.sha256(b"b").hexdigest()])
            db_path = Path(directory) / "tracker.sqlite3"
            _, database = open_registry(db_path)
            try:
                with database.connection:
                    database.connection.execute("INSERT INTO files (file_id, metadata) VALUES (?, ?)",
                                                (valid["file_id"], json.dumps(invalid)))
            finally:
                database.close()

            registry, database = open_registry(db_path)
            try:
                self.assertNotIn(valid["file_id"], registry.files)
                self.assertTrue(registry.register(valid))
                self.assertEqual(database.load()[valid["file_id"]], valid)
            finally:
                database.close()

    def test_restart_restores_metadata_but_not_peers(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.bin"
            source.write_bytes(b"persistent metadata")
            metadata = generate_metadata(source)
            db_path = Path(directory) / "nested" / "tracker.sqlite3"
            registry, database = open_registry(db_path)
            try:
                registry.register(metadata)
                registry.announce({"file_id": metadata["file_id"], "peer_id": "p1",
                                   "port": 9001, "chunks": [0]}, "127.0.0.1")
            finally:
                database.close()
            registry, database = open_registry(db_path)
            try:
                self.assertEqual(registry.get_file(metadata["file_id"]), metadata)
                self.assertEqual(registry.find_peers(metadata["file_id"]), [])
                self.assertFalse(registry.register(metadata))
                with self.assertRaises(APIError) as caught:
                    registry.register(dict(metadata, file_name="conflict.bin"))
                self.assertEqual(caught.exception.status, 409)
                # Copies returned by the registry cannot mutate its directory.
                registry.get_file(metadata["file_id"])["chunk_hashes"].clear()
                self.assertEqual(registry.get_file(metadata["file_id"]), metadata)
            finally:
                database.close()

    def test_concurrent_durable_registrations(self):
        with tempfile.TemporaryDirectory() as directory:
            registry, database = open_registry(Path(directory) / "tracker.sqlite3")
            metadata = []
            for index in range(16):
                source = Path(directory) / f"{index}.bin"
                source.write_bytes(str(index).encode())
                metadata.append(generate_metadata(source))
            try:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    self.assertTrue(all(pool.map(registry.register, metadata)))
            finally:
                database.close()
            restored, database = open_registry(Path(directory) / "tracker.sqlite3")
            try:
                self.assertEqual(len(restored.files), 16)
                for item in metadata:
                    self.assertEqual(restored.get_file(item["file_id"]), item)
            finally:
                database.close()


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.registry = Registry(clock=lambda: self.now)
        self.server = TrackerServer(("127.0.0.1", 0), self.registry)
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.metadata = {"file_id": hashlib.sha256(b"a").hexdigest(), "file_name": "a.txt",
                         "file_size": 1, "chunk_size": CHUNK_SIZE,
                         "chunk_hashes": [hashlib.sha256(b"a").hexdigest()]}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, path, data=None):
        body = json.dumps(data).encode() if data is not None else None
        request = Request(self.base + path, data=body, headers={"Content-Type": "application/json"})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.code, json.load(response)

    def register(self):
        self.assertEqual(self.request("/files", self.metadata)[0], 201)

    def announce(self, peer="peer1", chunks=None):
        return self.request("/announce", {"file_id": self.metadata["file_id"], "peer_id": peer,
                                          "port": 9001, "chunks": [0] if chunks is None else chunks})

    def peers(self):
        return self.request("/peers?file_id=" + self.metadata["file_id"])[1]["peers"]

    def test_full_lifecycle_and_heartbeat_refresh(self):
        self.register()
        self.assertEqual(self.request("/files", self.metadata)[0], 200)
        self.assertEqual(self.request("/files?file_id=" + self.metadata["file_id"])[1], self.metadata)
        self.assertEqual(self.announce()[0], 200)
        self.now += 14
        self.assertEqual(len(self.peers()), 1)
        self.announce(chunks=[])
        self.now += 14
        self.assertEqual(self.peers()[0]["chunks"], [])
        self.assertEqual(self.request("/peers?file_id=" + self.metadata["file_id"] + "&chunk_id=0")[1]["peers"], [])
        self.now += 1
        self.assertEqual(self.peers(), [])
        self.announce()
        leave = {"file_id": self.metadata["file_id"], "peer_id": "peer1"}
        self.assertEqual(self.request("/leave", leave)[0], 200)
        self.assertEqual(self.request("/leave", leave)[0], 200)
        self.assertEqual(self.peers(), [])

    def test_concurrent_announces(self):
        self.register()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda n: self.announce(f"peer{n}"), range(32)))
        self.assertTrue(all(status == 200 for status, _ in results))
        self.assertEqual(len(self.peers()), 32)

    def test_bind_failure_preserves_socket_error(self):
        with patch.object(TrackerServer, "server_bind", side_effect=OSError("bind failed")):
            with self.assertRaisesRegex(OSError, "bind failed"):
                TrackerServer(("127.0.0.1", 0))

    def test_single_chunk_hash_mismatch_rejected_before_registration(self):
        for size in (1, CHUNK_SIZE):
            with self.subTest(size=size):
                digest = hashlib.sha256(b"a" * size).hexdigest()
                metadata = dict(self.metadata, file_size=size, file_id=digest, chunk_hashes=[digest])
                invalid = dict(metadata, chunk_hashes=[hashlib.sha256(b"b" * size).hexdigest()])
                status, body = self.request("/files", invalid)
                self.assertEqual(status, 400)
                self.assertIn("chunk_hashes[0]", body["error"])
                self.assertEqual(self.request("/files?file_id=" + digest)[0], 404)
                self.assertEqual(self.request("/files", metadata)[0], 201)

    def test_validation_and_conflict(self):
        self.assertEqual(self.announce()[0], 404)
        self.register()
        for chunks in ([1], [-1], [True], "all"):
            self.assertEqual(self.announce(chunks=chunks)[0], 400)
        bad = dict(self.metadata, file_name="../escape")
        self.assertEqual(self.request("/files", bad)[0], 400)
        self.assertEqual(self.request("/files", dict(self.metadata, file_name="other.txt"))[0], 409)
        self.assertEqual(self.request("/peers")[0], 400)
        self.assertEqual(self.request("/peers?file_id=" + self.metadata["file_id"] + "&chunk_id=x")[0], 400)
        self.assertEqual(self.request("/missing")[0], 404)
        self.assertEqual(self.request("/announce")[0], 405)
        req = Request(self.base + "/announce", data=b"{", headers={"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as caught:
            urlopen(req, timeout=5)
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

    def test_background_cleanup(self):
        self.register()
        self.announce()
        self.now += 15
        # A health/peers query must not be necessary for periodic cleanup.
        import time
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.registry.lock:
                if not self.registry.peers:
                    break
            time.sleep(0.05)
        with self.registry.lock:
            self.assertEqual(self.registry.peers, {})


if __name__ == "__main__":
    unittest.main()
