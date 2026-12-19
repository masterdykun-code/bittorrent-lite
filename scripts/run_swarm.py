"""Run one tracker and three independent peer/API processes for a local demo."""
import subprocess
import socket
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        raise SystemExit("Build frontend first: cd frontend; npm.cmd install; npm.cmd run build")
    for port in (8000, 8080, 8081, 8082, 9001, 9002, 9003):
        with socket.socket() as probe:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError as exc:
                raise SystemExit(f"Port {port} is occupied; stop the existing service first") from exc
    processes = []
    log_handles = []
    logs = ROOT / "data" / "peers" / "swarm-logs"
    logs.mkdir(parents=True, exist_ok=True)

    def launch(name, arguments, health):
        log = (logs / f"{name}.log").open("w", encoding="utf-8")
        log_handles.append(log)
        process = subprocess.Popen([sys.executable, "-u", "-m", *arguments], cwd=ROOT, stdout=log, stderr=log)
        processes.append(process)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"{name} stopped; see {logs / (name + '.log')}")
            try:
                with urlopen(health, timeout=1) as response:
                    if response.status == 200:
                        return
            except OSError:
                time.sleep(0.15)
        raise RuntimeError(f"{name} did not become ready")

    try:
        launch("tracker", ["backend.tracker.server", "--host", "127.0.0.1", "--database",
                           str(ROOT / "data/tracker/swarm.sqlite3")], "http://127.0.0.1:8000/health")
        for i, name in enumerate(("peer-a", "peer-b", "peer-c")):
            port = 8080 + i
            launch(name, ["backend.api.main", "--port", str(port), "--peer-port", str(9001 + i),
                          "--peer-id", name, "--data-dir", str(ROOT / "data/peers" / name)],
                   f"http://127.0.0.1:{port}/api/node")
            print(f"{name}: http://127.0.0.1:{port}", flush=True)
        print(f"Logs: {logs}\nCtrl+C to stop all four processes.", flush=True)
        while True:
            if any(process.poll() is not None for process in processes):
                raise RuntimeError("A process stopped; inspect swarm logs")
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for handle in log_handles:
            handle.close()


if __name__ == "__main__":
    main()
