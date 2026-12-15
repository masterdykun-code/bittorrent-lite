"""Validation shared by TCP upload and download endpoints."""
from backend.tracker.metadata import require_id


def chunk_length(metadata, chunk_id):
    if type(chunk_id) is not int or not 0 <= chunk_id < len(metadata["chunk_hashes"]):
        raise ValueError("invalid chunk_id")
    return min(metadata["chunk_size"], metadata["file_size"] - chunk_id * metadata["chunk_size"])


def validate_request(value):
    if value.get("type") != "get_chunk":
        raise ValueError("unknown request type")
    require_id(value.get("file_id"))
    require_id(value.get("peer_id"), "peer_id")
    if type(value.get("chunk_id")) is not int or value["chunk_id"] < 0:
        raise ValueError("invalid chunk_id")
    return value
