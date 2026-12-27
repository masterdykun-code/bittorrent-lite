"""Durable metadata directory. Peer liveness is deliberately never persisted."""

import json
import sqlite3
import threading
from pathlib import Path

from backend.tracker.metadata import APIError, validate_metadata, validate_stored_metadata


class MetadataDatabase:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.connection = sqlite3.connect(str(path), check_same_thread=False)
        with self.connection:
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS files (file_id TEXT PRIMARY KEY, metadata TEXT NOT NULL)"
            )

    def load(self):
        with self.lock:
            rows = self.connection.execute("SELECT file_id, metadata FROM files").fetchall()
            result = {}
            for file_id, payload in rows:
                metadata = validate_stored_metadata(json.loads(payload), file_id)
                if metadata is not None:
                    result[file_id] = metadata
            return result

    def save(self, metadata):
        validate_metadata(metadata)
        with self.lock, self.connection:
            file_id = metadata["file_id"]
            row = self.connection.execute("SELECT metadata FROM files WHERE file_id = ?", (file_id,)).fetchone()
            if row is None:
                self.connection.execute("INSERT INTO files (file_id, metadata) VALUES (?, ?)",
                                        (file_id, json.dumps(metadata, ensure_ascii=False)))
                return
            stored = json.loads(row[0])
            if stored == metadata:
                return
            if validate_stored_metadata(stored, file_id) is not None:
                raise APIError(409, "file_id already registered with different metadata")
            # Only replace the exact legacy record we inspected.
            updated = self.connection.execute(
                "UPDATE files SET metadata = ? WHERE file_id = ? AND metadata = ?",
                (json.dumps(metadata, ensure_ascii=False), file_id, row[0]),
            )
            if updated.rowcount != 1:
                raise APIError(409, "file_id already registered with different metadata")

    def close(self):
        with self.lock:
            self.connection.close()
