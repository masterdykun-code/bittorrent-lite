"""Streaming reassembly into an atomically replaced, content-addressed output."""
import hashlib
import os
import uuid
from pathlib import Path


def assemble(storage, metadata):
    directory = storage.directory(metadata["file_id"])
    output = directory / "complete.bin"
    temporary = directory / (uuid.uuid4().hex + ".assembling")
    digest = hashlib.sha256()
    size = 0
    try:
        with temporary.open("xb") as target:
            for chunk_id in range(len(metadata["chunk_hashes"])):
                block = storage.read(metadata["file_id"], chunk_id)
                digest.update(block)
                size += len(block)
                target.write(block)
            target.flush()
            os.fsync(target.fileno())
        if size != metadata["file_size"] or digest.hexdigest() != metadata["file_id"]:
            raise ValueError("assembled file SHA-256 mismatch")
        os.replace(temporary, output)
        return Path(output)
    finally:
        temporary.unlink(missing_ok=True)
