"""Frontend-facing API with two live TCP peers, upload and verified output."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from backend.api.main import BackendServer
from backend.tracker.server import TrackerServer
from backend.common.hashing import sha256_bytes
from backend.common.config import PeerSettings


class FullAPITests(unittest.TestCase):
    def test_browser_upload_tcp_download_and_export(self):
        with tempfile.TemporaryDirectory() as directory:
            tracker = TrackerServer(("127.0.0.1", 0))
            servers = [tracker]
            threads = []
            try:
                tracker_url = f"http://127.0.0.1:{tracker.server_port}"
                for index in range(2):
                    backend = BackendServer(("127.0.0.1", 0), tracker_url)
                    backend.controller.start_node(Path(directory) / str(index), f"api-peer-{index}", host="127.0.0.1",
                                                  settings=PeerSettings(upload_workers=2, upload_queue=3, download_workers=2))
                    servers.append(backend)
                for server in servers:
                    thread = threading.Thread(target=server.serve_forever)
                    thread.start()
                    threads.append(thread)

                def call(index, path, body=None, raw=False):
                    base = f"http://127.0.0.1:{servers[index].server_port}"
                    request = Request(base + path, data=body if raw else None if body is None else json.dumps(body).encode(),
                                      headers={"Content-Type": "application/octet-stream" if raw else "application/json"})
                    with urlopen(request, timeout=10) as response:
                        return response.status, json.load(response)

                data = b"browser seed payload\x00" * 40000
                node_status = call(2, "/api/node")[1]
                self.assertEqual(node_status["settings"]["download_workers"], 2)
                self.assertEqual(node_status["uploader"]["workers"], 2)
                self.assertEqual(node_status["uploader"]["queue_capacity"], 3)
                status, metadata = call(1, "/api/upload?name=example.bin", data, raw=True)
                self.assertEqual(status, 201)
                self.assertEqual(metadata["file_id"], sha256_bytes(data))

                # A rejected alias must not leave metadata that blocks the original download.
                alias = Path(directory) / "renamed.bin"
                alias.write_bytes(data)
                with self.assertRaises(HTTPError) as caught:
                    call(2, "/api/upload?name=renamed.bin", data, raw=True)
                with caught.exception as response:
                    self.assertEqual(response.code, 409)
                    self.assertIn("renamed.bin", json.load(response)["error"])
                with self.assertRaises(HTTPError) as caught:
                    call(2, "/api/seed", {"path": str(alias)})
                with caught.exception as response:
                    self.assertEqual(response.code, 409)
                self.assertEqual(call(2, "/api/node")[1]["files"], [])
                sources = call(2, "/api/peers?file_id=" + metadata["file_id"])[1]["peers"]
                self.assertEqual([peer["peer_id"] for peer in sources], ["api-peer-0"])

                self.assertEqual(call(2, "/api/downloads", {"file_id": metadata["file_id"]})[0], 202)
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    state = call(2, "/api/downloads")[1]["downloads"][0]
                    if state["status"] in ("completed", "failed"):
                        break
                    time.sleep(0.1)
                self.assertEqual(state["status"], "completed", state)
                self.assertEqual(state["workers"], 2)
                self.assertEqual(state["sources"], {"api-peer-0": len(metadata["chunk_hashes"])})
                url = f"http://127.0.0.1:{servers[2].server_port}/api/downloads/file?file_id={metadata['file_id']}"
                with urlopen(url, timeout=5) as response:
                    self.assertEqual(response.read(), data)
                    self.assertIn("example.bin", response.headers["Content-Disposition"])
                with self.assertRaises(HTTPError) as caught:
                    request = Request(f"http://127.0.0.1:{servers[1].server_port}/api/upload?name=bad", data=b"x",
                                      headers={"Origin": "http://unrelated.invalid", "Content-Type": "application/octet-stream"})
                    urlopen(request, timeout=5)
                self.assertEqual(caught.exception.code, 403)
                caught.exception.close()
            finally:
                # Close peers while the tracker can still process leave requests.
                for server, thread in reversed(list(zip(servers, threads))):
                    server.shutdown()
                    server.server_close()
                    thread.join()


if __name__ == "__main__":
    unittest.main()
