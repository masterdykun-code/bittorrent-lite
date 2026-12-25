"""Automated four-process demo: tracker + three real TCP/API peer nodes."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

from backend.common.hashing import sha256_bytes

ROOT = Path(__file__).resolve().parents[1]


def main():
    processes, handles = [], []
    with tempfile.TemporaryDirectory(prefix="bittorrent-system-") as directory:
        root = Path(directory)
        # Reserve distinct ephemeral ports before releasing them to the subprocesses.
        reservations = [socket.socket() for _ in range(7)]
        try:
            for reservation in reservations:
                reservation.bind(("127.0.0.1", 0))
            ports = [reservation.getsockname()[1] for reservation in reservations]
        finally:
            for reservation in reservations:
                reservation.close()
        tracker_url = f"http://127.0.0.1:{ports[0]}"

        def request(base, path, body=None):
            req = Request(base + path, data=None if body is None else json.dumps(body).encode(),
                          headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=8) as response:
                return json.load(response)

        def launch(name, arguments, base, health):
            log = (root / (name + ".log")).open("w", encoding="utf-8")
            handles.append(log)
            process = subprocess.Popen([sys.executable, "-u", "-m", *arguments], cwd=ROOT, stdout=log, stderr=log)
            processes.append(process)
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"{name} exited: " + (root / (name + ".log")).read_text(encoding="utf-8"))
                try:
                    request(base, health)
                    return process
                except OSError:
                    time.sleep(0.1)
            raise RuntimeError(f"{name} did not start")

        def wait_download(base):
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                state = request(base, "/api/downloads")["downloads"][0]
                if state["status"] == "failed":
                    raise RuntimeError(str(state))
                if state["status"] == "completed":
                    return state
                time.sleep(0.2)
            raise RuntimeError("Download timed out")

        try:
            launch("tracker", ["backend.tracker.server", "--host", "127.0.0.1", "--port", str(ports[0]),
                               "--database", str(root / "tracker.sqlite3")], tracker_url, "/health")
            bases = []
            for i, name in enumerate(("peer-a", "peer-b", "peer-c")):
                base = f"http://127.0.0.1:{ports[1 + i]}"
                bases.append(base)
                launch(name, ["backend.api.main", "--port", str(ports[1 + i]), "--tracker-url", tracker_url,
                              "--peer-port", str(ports[4 + i]), "--peer-id", name,
                              "--data-dir", str(root / name)], base, "/api/node")
            source = root / "sample.bin"
            data = os.urandom(8 * 262144 + 137)
            source.write_bytes(data)
            metadata = request(bases[0], "/api/seed", {"path": str(source)})
            fid = metadata["file_id"]
            assert fid == sha256_bytes(data)
            print(f"A registered {len(data)} bytes, {len(metadata['chunk_hashes'])} chunks, SHA-256={fid}", flush=True)
            request(bases[1], "/api/downloads", {"file_id": fid})
            first = wait_download(bases[1])
            print("B completed and now seeds:", json.dumps(first["sources"]), flush=True)
            # Abrupt process termination leaves A in the tracker until soft-state expiry.
            processes[1].terminate()
            processes[1].wait(timeout=5)
            print("A process terminated; C must use remaining source B", flush=True)
            request(bases[2], "/api/downloads", {"file_id": fid})
            second = wait_download(bases[2])
            with urlopen(bases[2] + "/api/downloads/file?file_id=" + fid, timeout=5) as response:
                result = response.read()
            assert result == data and sha256_bytes(result) == fid
            assert "peer-b" in second["sources"] and "peer-a" not in second["sources"]
            print("C completed from B:", json.dumps(second["sources"]), "retries:", second["retries"], flush=True)
            deadline = time.monotonic() + 18
            while time.monotonic() < deadline:
                peers = request(tracker_url, "/peers?file_id=" + fid)["peers"]
                if all(p["peer_id"] != "peer-a" for p in peers):
                    break
                time.sleep(0.3)
            assert all(p["peer_id"] != "peer-a" for p in peers)
            print("Tracker pruned A; active:", json.dumps([p["peer_id"] for p in peers]), flush=True)
            print("PASS: 4 independent processes, real TCP transfer, reseeding, source failover, TTL and final hash", flush=True)
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            for handle in handles:
                handle.close()


if __name__ == "__main__":
    main()
