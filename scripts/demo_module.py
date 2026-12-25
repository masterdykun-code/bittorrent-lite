"""Small, isolated defense demonstrations for each student. No fixed ports/data."""
import argparse
import json
import socket
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from urllib.request import Request, urlopen

from backend.common.config import TrackerSettings, PeerSettings, configure_logging
from backend.peer.client import fetch_chunk
from backend.peer.node import PeerNode
from backend.peer.server import PeerServer
from backend.peer.storage import ChunkStorage
from backend.peer.throttling import TitForTat
from backend.tracker.metadata import generate_metadata
from backend.tracker.registry import Registry
from backend.tracker.server import TrackerServer


class Demo:
    def __init__(self):
        self.stack = ExitStack()
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(prefix="bittorrent-module-")))
        self.source = self.root / "sample.bin"
        self.source.write_bytes(b"BitTorrent-Lite\x00" * 40000)
        self.metadata = generate_metadata(self.source)

    def tracker(self, settings=None):
        self.directory = TrackerServer(("127.0.0.1", 0), Registry(settings=settings))
        self.base = f"http://127.0.0.1:{self.directory.server_port}"
        thread = threading.Thread(target=self.directory.serve_forever)
        thread.start()

        def close():
            self.directory.shutdown()
            self.directory.server_close()
            thread.join()

        self.stack.callback(close)

    def request(self, path, body=None):
        request = Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    def node(self, name):
        node = PeerNode(self.base, self.root / name, name, host="127.0.0.1")
        node.start()
        self.stack.callback(node.close)
        return node


def student1(demo):
    demo.tracker(TrackerSettings(heartbeat_interval=0.1, peer_timeout=0.8, cleanup_interval=0.05))
    metadata = demo.metadata
    fid = metadata["file_id"]
    demo.request("/files", metadata)

    def announce(peer, chunks):
        return demo.request("/announce", {"file_id": fid, "peer_id": peer, "port": 9001, "chunks": chunks})

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda item: announce(*item), [("A", [0, 1]), ("B", [1, 2]), ("C", [0, 2])]))
    sources = demo.request(f"/peers?file_id={fid}&chunk_id=1")["peers"]
    assert {peer["peer_id"] for peer in sources} == {"A", "B"}
    print("Chunk 1 sources: A, B; concurrent announces accepted", flush=True)
    stop = threading.Event()

    def heartbeat():
        while not stop.is_set():
            announce("A", [0, 1])
            stop.wait(0.1)

    thread = threading.Thread(target=heartbeat)
    thread.start()

    def close():
        stop.set()
        thread.join()

    demo.stack.callback(close)
    time.sleep(1.1)
    peers = demo.request(f"/peers?file_id={fid}")["peers"]
    assert [peer["peer_id"] for peer in peers] == ["A"]
    close()
    demo.request("/leave", {"file_id": fid, "peer_id": "A"})
    assert demo.request(f"/peers?file_id={fid}")["peers"] == []
    print("PASS Student 1: metadata, concurrent registry, chunk lookup, periodic TTL cleanup and leave", flush=True)


def student2(demo):
    storage = ChunkStorage(demo.root / "uploader")
    metadata = demo.metadata
    storage.add_metadata(metadata)
    with demo.source.open("rb") as source:
        for chunk in range(len(metadata["chunk_hashes"])):
            storage.put(metadata["file_id"], chunk, source.read(metadata["chunk_size"]))
    policy = TitForTat(allowance=262144)
    server = PeerServer(storage, policy, "127.0.0.1", workers=2, queue_capacity=4)
    server.start()
    demo.stack.callback(server.close)

    def probe(chunk):
        data = fetch_chunk({"host": "127.0.0.1", "port": server.port}, metadata, chunk, "probe-client")
        assert data == demo.source.read_bytes()[chunk * metadata["chunk_size"]:(chunk + 1) * metadata["chunk_size"]]

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(probe, [0, 1, 2, 0]))
    assert policy.rate("probe-client") == policy.slow_rate
    print("Uploader:", json.dumps(server.snapshot()), flush=True)
    print("Credit:", json.dumps(policy.snapshot()), flush=True)
    print("PASS Student 2: real TCP upload, dispatcher/workers, disk bytes, rate drops after allowance", flush=True)


def student3(demo):
    demo.tracker()
    a, b, c = demo.node("a-seed"), demo.node("b-seed"), demo.node("c-download")
    metadata = a.seed(demo.source)
    b.seed(demo.source)
    with socket.socket() as dead:
        dead.bind(("127.0.0.1", 0))
        demo.request("/announce", {"file_id": metadata["file_id"], "peer_id": "000-dead", "port": dead.getsockname()[1],
                                   "chunks": list(range(len(metadata["chunk_hashes"])))})
        job = c.download(metadata["file_id"])
        job.thread.join(15)
        assert not job.thread.is_alive() and job.snapshot()["verified"], job.snapshot()
        assert job.output.read_bytes() == demo.source.read_bytes()
        assert job.snapshot()["retries"] > 0
        print("Download:", json.dumps(job.snapshot()), flush=True)
    print("PASS Student 3: source discovery, parallel TCP, failover, chunk and final file verification", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", choices=("student1", "student2", "student3"))
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    args = parser.parse_args()
    configure_logging(args.log_level)
    demo = Demo()
    with demo.stack:
        {"student1": student1, "student2": student2, "student3": student3}[args.module](demo)


if __name__ == "__main__":
    main()
