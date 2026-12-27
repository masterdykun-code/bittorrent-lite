"""Generate project-specific JSON torrents without loading whole files into RAM."""

import argparse
import hashlib
import json
from pathlib import Path
from backend.common.config import CHUNK_SIZE

class APIError(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class SingleChunkHashMismatch(ValueError):
    """A single chunk contains the entire file and must have the same digest."""


def require_id(value, name="file_id"):
    if name == "file_id":
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise APIError(400, "file_id must be lowercase SHA-256 hex")
    elif not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise APIError(400, "peer_id must be a nonempty string of at most 128 characters")
    return value


def validate_metadata(value):
    if not isinstance(value, dict):
        raise ValueError("metadata must be a JSON object")
    fields = {"file_id", "file_name", "file_size", "chunk_size", "chunk_hashes"}
    if set(value) != fields:
        raise ValueError("metadata fields must be: " + ", ".join(sorted(fields)))
    name = value["file_name"]
    if not isinstance(name, str) or not name or name in (".", "..") or any(c in name for c in "/\\\x00"):
        raise ValueError("file_name must be a basename")
    size = value["file_size"]
    if type(size) is not int or size < 0:
        raise ValueError("file_size must be a nonnegative integer")
    if type(value["chunk_size"]) is not int or value["chunk_size"] != CHUNK_SIZE:
        raise ValueError("chunk_size must be 262144")
    hashes = value["chunk_hashes"]
    if not isinstance(hashes, list) or len(hashes) != (size + CHUNK_SIZE - 1) // CHUNK_SIZE:
        raise ValueError("chunk_hashes count does not match file_size")
    for digest in [value["file_id"], *hashes]:
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("hashes must be lowercase SHA-256 hex strings")
    if size == 0 and value["file_id"] != hashlib.sha256(b"").hexdigest():
        raise ValueError("empty file must have the SHA-256 of empty bytes")
    if len(hashes) == 1 and hashes[0] != value["file_id"]:
        raise SingleChunkHashMismatch("Tệp chỉ có một chunk nên file_id phải trùng với chunk_hashes[0].")
    return value


def validate_stored_metadata(value, file_id):
    """Allow a valid registration to replace a single-chunk mismatch saved by older versions."""
    if not isinstance(value, dict) or value.get("file_id") != file_id:
        raise ValueError("stored file_id does not match metadata")
    try:
        return validate_metadata(value)
    except SingleChunkHashMismatch:
        return None


def generate_metadata(path):
    path = Path(path)
    digest = hashlib.sha256()
    hashes = []
    size = 0
    with path.open("rb") as source:
        while chunk := source.read(CHUNK_SIZE):
            size += len(chunk)
            digest.update(chunk)
            hashes.append(hashlib.sha256(chunk).hexdigest())
    return validate_metadata({"file_id": digest.hexdigest(), "file_name": path.name,
                              "file_size": size, "chunk_size": CHUNK_SIZE,
                              "chunk_hashes": hashes})


def main():
    parser = argparse.ArgumentParser(description="Create a BitTorrent-Lite JSON .torrent")
    parser.add_argument("file", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    output = args.output or Path(str(args.file) + ".torrent")
    if output.resolve() == args.file.resolve():
        parser.error("output must differ from input")
    try:
        metadata = generate_metadata(args.file)
        # Exclusive creation prevents accidentally overwriting existing data.
        with output.open("x", encoding="utf-8") as target:
            json.dump(metadata, target, ensure_ascii=False, indent=2)
            target.write("\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(f"Created {output}: {metadata['file_id']} ({len(metadata['chunk_hashes'])} chunks)")


if __name__ == "__main__":
    main()
