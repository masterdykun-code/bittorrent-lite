"""Student 3: parallel fetch, source failover, cancellation and reassembly."""
import concurrent.futures
import logging
import threading
import time

from backend.common.config import DOWNLOAD_WORKERS, positive_seconds
from backend.peer.client import fetch_chunk
from backend.peer.scheduler import order_chunks, sources_for
from backend.peer.assembler import assemble

LOG = logging.getLogger("peer.download")


class DownloadJob:
    def __init__(self, node, metadata, workers=DOWNLOAD_WORKERS, retry_timeout=45, strategy="rarest-first"):
        if type(workers) is not int or not 1 <= workers <= 32:
            raise ValueError("workers must be 1..32 and retry_timeout positive")
        positive_seconds(retry_timeout)
        if strategy not in ("rarest-first", "sequential"):
            raise ValueError("invalid strategy")
        self.node, self.metadata = node, metadata
        self.workers, self.retry_timeout = workers, retry_timeout
        self.strategy = strategy
        self.stop_event = threading.Event()
        self.lock = threading.RLock()
        self.state = "queued"
        self.error = None
        self.sources = {}
        self.retries = 0
        self.output = None
        self.started = None
        self.thread = threading.Thread(target=self._run, name="download-" + metadata["file_id"][:8])

    def start(self):
        self.thread.start()

    def cancel(self):
        self.stop_event.set()

    def _set_state(self, state, error=None):
        with self.lock:
            self.state, self.error = state, error
        LOG.info("action=state_changed file=%s status=%s reason=%s", self.metadata["file_id"], state, error or "normal")

    def _query_sources(self):
        """Refresh directory; exclude this node so it never schedules its own chunks."""
        try:
            peers = self.node.tracker_request("/peers?file_id=" + self.metadata["file_id"])["peers"]
            return [peer for peer in peers if peer["peer_id"] != self.node.peer_id]
        except (OSError, ValueError) as exc:
            LOG.warning("action=waiting reason=tracker_unavailable error=%s", exc)
            return []

    def _download_batch(self, pool, missing):
        """Bound queued work, letting the next batch discover new or recovered sources."""
        peers = self._query_sources()
        batch = order_chunks(missing, peers, self.strategy)[:self.workers * 2]
        futures = [pool.submit(self._fetch, chunk_id, peers) for chunk_id in batch]
        # Evaluate every future; short-circuiting any() would leave exceptions unobserved.
        results = [future.result() for future in futures]
        return any(results)

    def snapshot(self):
        with self.lock:
            chunks = self.node.storage.chunks(self.metadata["file_id"])
            total = len(self.metadata["chunk_hashes"])
            return {"file_id": self.metadata["file_id"], "file_name": self.metadata["file_name"],
                    "file_size": self.metadata["file_size"], "total_chunks": total,
                    "completed_chunks": len(chunks), "status": self.state, "error": self.error,
                    "sources": dict(self.sources), "retries": self.retries,
                    "verified": self.state == "completed", "output": str(self.output) if self.output else None,
                    "workers": self.workers, "strategy": self.strategy, "retry_timeout": self.retry_timeout}

    def _fetch(self, chunk_id, peers):
        for peer in sources_for(chunk_id, peers, self.node.peer_id):
            if self.stop_event.is_set():
                return False
            try:
                data = fetch_chunk(peer, self.metadata, chunk_id, self.node.peer_id)
                self.node.storage.put(self.metadata["file_id"], chunk_id, data)
                self.node.policy.credit(peer["peer_id"], len(data))
                with self.lock:
                    self.sources[peer["peer_id"]] = self.sources.get(peer["peer_id"], 0) + 1
                self.node.announce(self.metadata["file_id"])
                LOG.info("action=verified chunk=%d source=%s file=%s", chunk_id, peer["peer_id"], self.metadata["file_id"])
                return True
            except (OSError, ValueError, KeyError, ConnectionError) as exc:
                with self.lock:
                    self.retries += 1
                LOG.warning("action=retry chunk=%d source=%s file=%s reason=%s",
                            chunk_id, peer["peer_id"], self.metadata["file_id"], exc)
        return False

    def _run(self):
        try:
            self._set_state("downloading")
            with self.lock:
                self.started = time.monotonic()
            last_progress = time.monotonic()
            fid = self.metadata["file_id"]
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="chunk") as pool:
                while not self.stop_event.is_set():
                    missing = set(range(len(self.metadata["chunk_hashes"]))) - set(self.node.storage.chunks(fid))
                    if not missing:
                        break
                    progressed = self._download_batch(pool, missing)
                    if progressed:
                        last_progress = time.monotonic()
                    elif time.monotonic() - last_progress >= self.retry_timeout:
                        raise ValueError("No valid source made progress within retry timeout; retry to resume verified chunks")
                    else:
                        self.stop_event.wait(0.5)
            if self.stop_event.is_set():
                self._set_state("cancelled")
                return
            self._set_state("verifying")
            output = assemble(self.node.storage, self.metadata)
            with self.lock:
                self.output = output
            self._set_state("completed")
            self.node.announce(fid)
            LOG.info("action=completed file=%s output=%s reason=whole_file_sha256_match", fid, output)
        except Exception as exc:
            LOG.exception("Download failed")
            self._set_state("cancelled" if self.stop_event.is_set() else "failed", str(exc))
