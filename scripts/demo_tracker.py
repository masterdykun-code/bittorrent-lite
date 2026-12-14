"""Run a local HTTP integration demo using simulated peers (no TCP transfer)."""

import json
import tempfile
import threading
from pathlib import Path
from urllib.request import Request, urlopen

from backend.tracker.metadata import CHUNK_SIZE, generate_metadata
from backend.tracker.server import TrackerServer


def main():
    with tempfile.TemporaryDirectory() as directory, TrackerServer(("127.0.0.1", 0)) as server:
        path = Path(directory) / "demo.bin"
        path.write_bytes(b"A" * CHUNK_SIZE + b"last chunk")
        metadata = generate_metadata(path)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        def call(endpoint, body=None):
            request = Request(f"http://127.0.0.1:{server.server_port}{endpoint}",
                              data=None if body is None else json.dumps(body).encode(),
                              headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=5) as response:
                return json.load(response)

        try:
            fid = metadata["file_id"]
            call("/files", metadata)
            print(f"Registered {metadata['file_name']}: 2 chunks, file_id={fid}")
            for peer_id, chunks in (("seeder", [0, 1]), ("leecher", [0])):
                call("/announce", {"file_id": fid, "peer_id": peer_id, "port": 9001 if peer_id == "seeder" else 9002,
                                   "chunks": chunks})
            for chunk_id in (0, 1):
                peers = call(f"/peers?file_id={fid}&chunk_id={chunk_id}")["peers"]
                print(f"Chunk {chunk_id} sources: {[p['peer_id'] for p in peers]}")
            call("/leave", {"file_id": fid, "peer_id": "seeder"})
            print("Seeder left; chunk 1 sources:", call(f"/peers?file_id={fid}&chunk_id=1")["peers"])
            print("Health:", call("/health"))
            print("PASS: tracker HTTP integration with simulated peers")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
