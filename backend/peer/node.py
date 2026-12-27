"""One servent: uploader, downloader, verified storage and tracker heartbeats."""
import argparse
import json
import logging
import threading
import uuid
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

from backend.common.config import (HEARTBEAT_INTERVAL, PEER_TIMEOUT, CHUNK_SIZE, PeerSettings,
                                   add_peer_arguments, peer_settings_from_args, configure_logging,
                                   positive_seconds)
from backend.peer.storage import ChunkStorage
from backend.peer.server import PeerServer
from backend.peer.throttling import TitForTat
from backend.peer.downloader import DownloadJob
from backend.tracker.metadata import APIError, generate_metadata, require_id

LOG = logging.getLogger("peer.node")


class PeerNode:
    def __init__(self, tracker_url, root, peer_id=None, host="0.0.0.0", port=0, policy=None, settings=None):
        self.settings = settings or PeerSettings()
        self.heartbeat_interval = HEARTBEAT_INTERVAL
        self.peer_timeout = PEER_TIMEOUT
        self.storage = ChunkStorage(root)
        identity = self.storage.root / "peer_id.txt"
        if peer_id is None:
            peer_id = identity.read_text().strip() if identity.exists() else "peer-" + uuid.uuid4().hex[:12]
        require_id(peer_id, "peer_id")
        self.peer_id = peer_id
        identity.write_text(peer_id, encoding="utf-8")
        self.tracker_url = tracker_url.rstrip("/")
        self.policy = policy or TitForTat(self.settings.upload_rate, self.settings.slow_rate, self.settings.allowance)
        self.server = PeerServer(self.storage, self.policy, host, port, self.settings.upload_workers, self.settings.upload_queue)
        self.stop_event = threading.Event()
        self.heartbeat_wakeup = threading.Event()
        self.lock = threading.RLock()
        self.announce_lock = threading.Lock()
        self.jobs = {}
        self.heartbeat_thread = threading.Thread(target=self._heartbeat, name="peer-heartbeat")
        self.started = False
        self.closed = False
        self.last_tracker_error = None

    def tracker_request(self, path, body=None):
        request = Request(self.tracker_url + path,
                          data=None if body is None else json.dumps(body).encode("utf-8"),
                          headers={"Content-Type": "application/json"})
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
                return json.load(response)
        except HTTPError as exc:
            with exc:
                try:
                    message = json.load(exc).get("error", str(exc))
                except ValueError:
                    message = str(exc)
            raise APIError(exc.code, message) from exc
        except URLError as exc:
            raise OSError("Tracker unavailable: " + str(exc.reason)) from exc

    def start(self):
        if self.started:
            return
        self.started = True
        self.server.start()
        self.heartbeat_thread.start()

    def announce(self, file_id, *, metadata_registered=False):
        # Serialize announcements so a stale list cannot overwrite newly received chunks.
        with self.announce_lock:
            if self.stop_event.is_set():
                return False
            try:
                if not metadata_registered:
                    self.tracker_request("/files", self.storage.metadata(file_id))
                response = self.tracker_request("/announce", {"file_id": file_id, "peer_id": self.peer_id,
                                     "port": self.server.port, "chunks": self.storage.chunks(file_id)})
                interval = positive_seconds(response["heartbeat_interval"])
                timeout = positive_seconds(response["peer_timeout"])
                if interval >= timeout:
                    raise ValueError("tracker heartbeat interval must be below peer timeout")
                if self.heartbeat_interval != interval:
                    self.heartbeat_interval = interval
                    self.heartbeat_wakeup.set()
                self.peer_timeout = timeout
                self.last_tracker_error = None
                return True
            except (OSError, ValueError) as exc:
                self.last_tracker_error = str(exc)
                LOG.warning("Announce deferred: %s", exc)
                return False

    def _heartbeat(self):
        while not self.stop_event.is_set():
            self.heartbeat_wakeup.clear()
            for file_id in self.storage.prune_missing():
                LOG.info("action=file_removed file=%s reason=deleted_on_disk", file_id)
                try:
                    self.tracker_request("/leave", {"file_id": file_id, "peer_id": self.peer_id})
                except (OSError, ValueError) as exc:
                    LOG.warning("Leave deferred: %s", exc)
            for metadata in self.storage.all_metadata():
                self.announce(metadata["file_id"])
            self.heartbeat_wakeup.wait(self.heartbeat_interval)

    def seed(self, path, *, require_announcement=False):
        metadata = generate_metadata(path)
        # Reject conflicting metadata before it can block a later download of the original file.
        try:
            self.tracker_request("/files", metadata)
            registered = True
        except APIError as exc:
            if exc.status != 409:
                raise
            raise APIError(409, f"Không thể chia sẻ {metadata['file_name']}. "
                           "Tracker đã đăng ký tệp có cùng nội dung nhưng khác tên hoặc thông tin chunk. "
                           "Hãy chọn tệp đã đăng ký trong danh sách để tải.") from exc
        except OSError:
            # Keep offline seeds available for the next heartbeat.
            registered = False

        self.storage.add_metadata(metadata, from_tracker=registered)
        with Path(path).open("rb") as source:
            for chunk_id in range(len(metadata["chunk_hashes"])):
                self.storage.put(metadata["file_id"], chunk_id, source.read(CHUNK_SIZE))
        published = self.announce(metadata["file_id"], metadata_registered=registered)
        if require_announcement and not published:
            raise APIError(502, "Đã lưu tệp trên peer này nhưng chưa xác nhận được nguồn với tracker. "
                           "Peer sẽ thử lại khi gửi heartbeat.")
        return metadata

    def download(self, file_id, workers=None, retry_timeout=None):
        require_id(file_id)
        with self.lock:
            existing = self.jobs.get(file_id)
            if existing and existing.thread.is_alive():
                return existing
            metadata = self.tracker_request("/files?file_id=" + file_id)
            self.storage.add_metadata(metadata, from_tracker=True)
            job = DownloadJob(self, metadata, self.settings.download_workers if workers is None else workers,
                              self.settings.retry_timeout if retry_timeout is None else retry_timeout, self.settings.strategy)
            self.jobs[file_id] = job
            self.announce(file_id)
            job.start()
            return job

    def downloads(self):
        with self.lock:
            return [job.snapshot() for job in self.jobs.values()]

    def status(self):
        return {"peer_id": self.peer_id, "port": self.server.port, "tracker_url": self.tracker_url,
                "tracker_error": self.last_tracker_error, "accounts": self.policy.snapshot(),
                "settings": self.settings.snapshot(), "heartbeat_interval": self.heartbeat_interval,
                "peer_timeout": self.peer_timeout,
                "uploader": self.server.snapshot(),
                "files": [{"file_id": m["file_id"], "chunks": self.storage.chunks(m["file_id"])}
                          for m in self.storage.all_metadata()]}

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_event.set()
        self.heartbeat_wakeup.set()
        with self.lock:
            jobs = list(self.jobs.values())
        for job in jobs:
            job.cancel()
        for job in jobs:
            job.thread.join()
        if self.heartbeat_thread.ident is not None:
            self.heartbeat_thread.join()
        self.server.close()
        for metadata in self.storage.all_metadata():
            try:
                self.tracker_request("/leave", {"file_id": metadata["file_id"], "peer_id": self.peer_id})
            except (OSError, ValueError):
                pass


def main():
    parser = argparse.ArgumentParser(description="BitTorrent-Lite peer servent")
    parser.add_argument("--tracker-url", default="http://127.0.0.1:8000")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--peer-id")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9001)
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--download", help="file_id to download")
    add_peer_arguments(parser)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be in 0..65535")
    try:
        settings = peer_settings_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))
    configure_logging(args.log_level)
    try:
        node = PeerNode(args.tracker_url, args.data_dir, args.peer_id, args.host, args.port, settings=settings)
    except OSError as exc:
        parser.exit(1, f"Cannot start peer on TCP {args.host}:{args.port}: {exc}. Check port and data directory.\n")
    try:
        node.start()
        if args.seed:
            print(json.dumps(node.seed(args.seed), indent=2), flush=True)
        if args.download:
            node.download(args.download)
        print(f"Peer {node.peer_id} listening on {node.server.port}; Ctrl+C to stop", flush=True)
        while not node.stop_event.wait(1):
            pass
    except KeyboardInterrupt:
        pass
    except APIError as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        node.close()


if __name__ == "__main__":
    main()
