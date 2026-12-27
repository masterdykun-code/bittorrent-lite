"""Verified, atomic on-disk chunks. File IDs isolate all peer storage paths."""
import copy
import json
import os
import threading
import uuid
from pathlib import Path

from backend.common.hashing import sha256_bytes
from backend.common.models import chunk_length
from backend.tracker.metadata import require_id, validate_metadata, validate_stored_metadata


class ChunkStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.files = {}
        self.available = {}
        for path in self.root.glob("*/metadata.json"):
            try:
                self.add_metadata(json.loads(path.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                continue

    def directory(self, file_id):
        require_id(file_id)
        return self.root / file_id

    def add_metadata(self, metadata, *, from_tracker=False):
        validate_metadata(metadata)
        fid = metadata["file_id"]
        with self.lock:
            current = self.files.get(fid)
            if current == metadata:
                return
            if current is not None:
                # An older peer may have cached a rejected filename. Keep verified chunks
                # only if the tracker agrees on the entire content and chunk layout.
                if not from_tracker or dict(current, file_name=metadata["file_name"]) != metadata:
                    raise ValueError("conflicting local metadata")
            directory = self.directory(fid)
            directory.mkdir(exist_ok=True)
            path = directory / "metadata.json"
            if path.exists():
                stored = json.loads(path.read_text(encoding="utf-8"))
                if stored != (current or metadata) and validate_stored_metadata(stored, fid) is not None:
                    raise ValueError("conflicting persisted metadata")
            self._atomic(path, json.dumps(metadata, ensure_ascii=False).encode("utf-8"))
            self.files[fid] = copy.deepcopy(metadata)
            if current is not None:
                return
            self.available[fid] = set()
            for i, digest in enumerate(metadata["chunk_hashes"]):
                part = directory / f"{i}.chunk"
                if part.exists():
                    with part.open("rb") as stream:
                        data = stream.read(metadata["chunk_size"] + 1)
                    if len(data) == chunk_length(metadata, i) and sha256_bytes(data) == digest:
                        self.available[fid].add(i)

    def _atomic(self, path, data):
        temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            with temporary.open("xb") as target:
                target.write(data)
                target.flush()
                os.fsync(target.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def metadata(self, file_id):
        with self.lock:
            return copy.deepcopy(self.files[file_id])

    def chunks(self, file_id):
        with self.lock:
            return sorted(self.available.get(file_id, ()))

    def all_metadata(self):
        with self.lock:
            return copy.deepcopy(list(self.files.values()))

    def put(self, file_id, chunk_id, data):
        metadata = self.metadata(file_id)
        if len(data) != chunk_length(metadata, chunk_id) or sha256_bytes(data) != metadata["chunk_hashes"][chunk_id]:
            raise ValueError("chunk integrity verification failed")
        with self.lock:
            self._atomic(self.directory(file_id) / f"{chunk_id}.chunk", data)
            self.available[file_id].add(chunk_id)

    def prune_missing(self):
        """Forget chunks/files deleted from disk outside the peer; returns file IDs removed entirely."""
        removed = []
        with self.lock:
            for fid in list(self.files):
                directory = self.root / fid
                if not (directory / "metadata.json").is_file():
                    del self.files[fid]
                    self.available.pop(fid, None)
                    removed.append(fid)
                    continue
                self.available[fid] = {i for i in self.available[fid] if (directory / f"{i}.chunk").is_file()}
        return removed

    def read(self, file_id, chunk_id):
        with self.lock:
            if chunk_id not in self.available.get(file_id, ()):
                raise ValueError("chunk not available")
            metadata = self.metadata(file_id)
            try:
                with (self.directory(file_id) / f"{chunk_id}.chunk").open("rb") as stream:
                    data = stream.read(metadata["chunk_size"] + 1)
            except OSError as exc:
                # Deleted or unreadable on disk: stop advertising it at the next announce.
                self.available[file_id].discard(chunk_id)
                raise ValueError("local chunk is missing") from exc
            if len(data) != chunk_length(metadata, chunk_id) or sha256_bytes(data) != metadata["chunk_hashes"][chunk_id]:
                self.available[file_id].discard(chunk_id)
                raise ValueError("local chunk is corrupt")
            return data
