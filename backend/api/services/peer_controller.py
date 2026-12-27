"""Tracker gateway and local peer lifecycle; file bytes never go to tracker."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler
import threading
from backend.peer.node import PeerNode


class PeerController:
    def __init__(self, tracker_url="http://127.0.0.1:8000"):
        self.tracker_url = tracker_url.rstrip("/")
        # Local tracker traffic must not depend on machine HTTP proxy settings.
        self.opener = build_opener(ProxyHandler({}))
        self.node = None
        self.lock = threading.RLock()

    def start_node(self, root, peer_id=None, host="0.0.0.0", port=0, settings=None):
        with self.lock:
            if self.node is None:
                node = PeerNode(self.tracker_url, root, peer_id, host, port, settings=settings)
                node.start()
                self.node = node
            return self.node

    def close(self):
        if self.node is not None:
            self.node.close()

    def seed(self, path):
        if self.node is None:
            raise ValueError("Local peer is not enabled")
        return self.node.seed(path, require_announcement=True)

    def start_download(self, file_id):
        if self.node is None:
            raise ValueError("Local peer is not enabled")
        return self.node.download(file_id).snapshot()

    def cancel_download(self, file_id):
        if self.node is None:
            raise ValueError("Local peer is not enabled")
        with self.node.lock:
            job = self.node.jobs.get(file_id)
            if job is None:
                raise ValueError("Unknown download")
            job.cancel()
            return job.snapshot()

    def tracker(self, path, body=None):
        request = Request(self.tracker_url + path,
                          data=None if body is None else json.dumps(body).encode("utf-8"),
                          headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as exc:
            with exc:
                return exc.code, json.load(exc)
        except (URLError, TimeoutError, ConnectionError, ValueError):
            return 502, {"error": "Không kết nối được tracker. Hãy kiểm tra tracker đang chạy và URL cấu hình."}

    def downloads(self):
        return {"downloads": self.node.downloads() if self.node else [], "available": self.node is not None}
