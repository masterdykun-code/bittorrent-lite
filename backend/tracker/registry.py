"""Thread-safe directory of file metadata and per-file peer availability."""

import copy
import logging
import threading
import time

from backend.tracker.database import MetadataDatabase
from backend.tracker.metadata import APIError, require_id
from backend.tracker.metadata import validate_metadata
from backend.common.config import TrackerSettings

LOG = logging.getLogger("tracker")


class Registry:
    def __init__(self, clock=time.monotonic, database=None, settings=None):
        self.settings = settings or TrackerSettings()
        self.database = database
        self.files = database.load() if database is not None else {}
        self.peers = {}
        self.lock = threading.RLock()
        self.clock = clock

    def prune(self):
        with self.lock:
            now = self.clock()
            expired = [key for key, peer in self.peers.items() if now - peer["seen"] >= self.settings.peer_timeout]
            for key in expired:
                elapsed = now - self.peers.pop(key)["seen"]
                LOG.info("action=expired peer=%s file=%s elapsed=%.3fs timeout=%.3fs reason=heartbeat_timeout",
                         key[1], key[0], elapsed, self.settings.peer_timeout)
            return len(expired)

    def register(self, metadata):
        try:
            validate_metadata(metadata)
        except ValueError as exc:
            raise APIError(400, str(exc)) from exc
        with self.lock:
            old = self.files.get(metadata["file_id"])
            if old is not None and old != metadata:
                raise APIError(409, "file_id already registered with different metadata")
            if self.database is not None:
                self.database.save(metadata)
            self.files[metadata["file_id"]] = copy.deepcopy(metadata)
            if old is None:
                LOG.info("action=file_registered file=%s chunks=%d bytes=%d", metadata["file_id"],
                         len(metadata["chunk_hashes"]), metadata["file_size"])
            return old is None

    def get_file(self, file_id):
        require_id(file_id)
        with self.lock:
            if file_id not in self.files:
                raise APIError(404, "unknown file_id")
            return copy.deepcopy(self.files[file_id])

    def announce(self, data, host):
        file_id = require_id(data.get("file_id"))
        peer_id = require_id(data.get("peer_id"), "peer_id")
        port, chunks = data.get("port"), data.get("chunks")
        if type(port) is not int or not 1 <= port <= 65535:
            raise APIError(400, "port must be an integer between 1 and 65535")
        with self.lock:
            metadata = self.get_file(file_id)
            count = len(metadata["chunk_hashes"])
            if not isinstance(chunks, list) or any(type(i) is not int or not 0 <= i < count for i in chunks):
                raise APIError(400, "chunks must be an array of valid zero-based chunk IDs")
            key = (file_id, peer_id)
            chunks = sorted(set(chunks))
            old = self.peers.get(key)
            changed = old is None or any(old[k] != v for k, v in {"host": host, "port": port, "chunks": chunks}.items())
            self.peers[key] = {"peer_id": peer_id, "host": host, "port": port,
                                                   "chunks": sorted(set(chunks)), "seen": self.clock()}
        log = LOG.info if changed else LOG.debug
        log("action=%s peer=%s file=%s chunks=%d", "availability_changed" if changed else "heartbeat", peer_id, file_id, len(chunks))
        return {"heartbeat_interval": self.settings.heartbeat_interval, "peer_timeout": self.settings.peer_timeout}

    def leave(self, file_id, peer_id):
        require_id(file_id)
        require_id(peer_id, "peer_id")
        with self.lock:
            removed = self.peers.pop((file_id, peer_id), None) is not None
        LOG.info("action=leave peer=%s file=%s removed=%s reason=explicit_leave", peer_id, file_id, removed)

    def find_peers(self, file_id, chunk_id=None):
        with self.lock:
            metadata = self.get_file(file_id)
            if chunk_id is not None and not 0 <= chunk_id < len(metadata["chunk_hashes"]):
                raise APIError(400, "chunk_id out of range")
            self.prune()
            return [{k: copy.deepcopy(v) for k, v in peer.items() if k != "seen"}
                    for (fid, _), peer in sorted(self.peers.items())
                    if fid == file_id and (chunk_id is None or chunk_id in peer["chunks"])]


def open_registry(database_path, clock=time.monotonic, settings=None):
    """Caller owns and closes the returned database after server shutdown."""
    database = MetadataDatabase(database_path)
    try:
        return Registry(clock=clock, database=database, settings=settings), database
    except Exception:
        database.close()
        raise
