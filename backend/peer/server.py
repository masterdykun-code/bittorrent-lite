"""Student 2: dispatcher + fixed worker pool with a bounded connection queue."""
import queue
import socket
import threading
import logging

from backend.common.config import UPLOAD_WORKERS
from backend.peer.upload_worker import serve_connection

LOG = logging.getLogger("peer.upload")


class PeerServer:
    def __init__(self, storage, policy, host="0.0.0.0", port=0, workers=UPLOAD_WORKERS, queue_capacity=None):
        from backend.common.config import bounded_int
        bounded_int(workers)
        queue_capacity = workers * 4 if queue_capacity is None else queue_capacity
        bounded_int(queue_capacity, 1, 1024)
        self.storage, self.policy = storage, policy
        self.stop_event = threading.Event()
        self.queue = queue.Queue(maxsize=queue_capacity)
        self.lock = threading.Lock()
        self.active = set()
        self.accepted = self.rejected = self.peak_active = 0
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.socket.bind((host, port))
            self.socket.listen(queue_capacity)
            self.socket.settimeout(0.25)
        except Exception:
            self.socket.close()
            raise
        self.port = self.socket.getsockname()[1]
        self.workers = [threading.Thread(target=self._worker, name=f"upload-worker-{i}") for i in range(workers)]
        self.dispatcher = threading.Thread(target=self._dispatch, name="upload-dispatcher")

    def start(self):
        for thread in self.workers:
            thread.start()
        self.dispatcher.start()
        LOG.info("action=listening port=%d workers=%d queue_capacity=%d", self.port, len(self.workers), self.queue.maxsize)

    def _dispatch(self):
        while not self.stop_event.is_set():
            try:
                connection, _ = self.socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self.queue.put_nowait(connection)
                with self.lock:
                    self.accepted += 1
            except queue.Full:
                connection.close()
                with self.lock:
                    self.rejected += 1
                LOG.warning("action=rejected reason=queue_full port=%d capacity=%d", self.port, self.queue.maxsize)

    def _worker(self):
        while not self.stop_event.is_set():
            try:
                connection = self.queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                with self.lock:
                    self.active.add(connection)
                    self.peak_active = max(self.peak_active, len(self.active))
                if self.stop_event.is_set():
                    connection.close()
                    continue
                serve_connection(connection, self.storage, self.policy, self.stop_event)
            except Exception:
                connection.close()
                LOG.exception("action=worker_error reason=unexpected_exception")
            finally:
                with self.lock:
                    self.active.discard(connection)
                self.queue.task_done()

    def snapshot(self):
        with self.lock:
            return {"workers": len(self.workers), "active": len(self.active), "peak_active": self.peak_active,
                    "queued": self.queue.qsize(), "queue_capacity": self.queue.maxsize,
                    "accepted": self.accepted, "rejected": self.rejected}

    def close(self):
        self.stop_event.set()
        self.socket.close()
        with self.lock:
            for connection in self.active:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        if self.dispatcher.ident is not None:
            self.dispatcher.join()
        for thread in self.workers:
            if thread.ident is not None:
                thread.join()
        while True:
            try:
                self.queue.get_nowait().close()
                self.queue.task_done()
            except queue.Empty:
                break
