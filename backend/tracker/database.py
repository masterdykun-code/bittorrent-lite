"""Durable metadata directory. Peer liveness is deliberately never persisted."""

import json
import sqlite3
import threading
from pathlib import Path

from backend.tracker.metadata import APIError
from backend.tracker.metadata import validate_metadata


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
                metadata = validate_metadata(json.loads(payload))
                if metadata["file_id"] != file_id:
                    raise ValueError("database file_id does not match metadata")
                result[file_id] = metadata
            return result

    def save(self, metadata):
        validate_metadata(metadata)
        with self.lock, self.connection:
            row = self.connection.execute("SELECT metadata FROM files WHERE file_id = ?",
                                          (metadata["file_id"],)).fetchone()
            if row is not None:
                if json.loads(row[0]) != metadata:
                    raise APIError(409, "file_id already registered with different metadata")
                return
            self.connection.execute("INSERT INTO files (file_id, metadata) VALUES (?, ?)",
                                    (metadata["file_id"], json.dumps(metadata, ensure_ascii=False)))

    def close(self):
        with self.lock:
            self.connection.close()
